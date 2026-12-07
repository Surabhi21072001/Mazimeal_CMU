"""AI-rewritten recipes: uploaded as a file, verified here, then reviewed.

The rewrite is produced by the offline pipeline (`pipeline/`, approach B),
which runs against a paid model in its own Python environment - dspy needs
pydantic >= 2.11 and this API pins 2.10.4, so the two cannot share a process.
Nothing here calls it. One JSON file per recipe crosses the gap, uploaded by a
signed-in reviewer, and that is the whole integration: no model key in this
service, nothing to run for a deployment to be complete, and a system handed
on without a model account still serves every rewrite already stored.

A file from outside is not evidence of itself, so everything below is about
deciding whether to believe one. The pipeline has its own governance (S1-S4 on
the selectors, C1-C5 on the Chef) but that constrains a model inside one
process; it says nothing about a file that reached us later. These checks ask
a different question: is this file about OUR recipe, and is it internally
consistent? Both are answered from the database, never from the file.

What is deliberately NOT checked: the nutrition. A rewrite that adds an
ingredient changes the figures and nothing recomputes recipe_nutrition, so the
screen says the numbers beside a rewrite belong to the original.
"""
from __future__ import annotations

import json
import re
from collections import Counter

from fastapi import HTTPException

from .supabase_repo import _connect, _resolve

APPLIED = "applied"
REJECTED = "rejected"
OUTCOMES = (APPLIED, REJECTED)

# How many of our own lines may go missing without being named as a change
# before we refuse the file outright. Zero: the pipeline's C5 already promises
# every original line survives or is recorded, so a single unexplained loss
# means the file is not what it claims to be.
ALLOWED_UNEXPLAINED_LOSSES = 0


# ---------------------------------------------------------------------------
# Text matching
#
# Both sides of every comparison are normalised the same way, because the two
# systems write the same line differently: the pipeline hands the model
# "- 2 unit garlic" and "1. Chop it", and a model copying a line back often
# keeps the marker. Comparing raw strings would report edits nobody made.
# ---------------------------------------------------------------------------

_MARKERS = re.compile(r"(?m)^\s*(?:\d+[a-z]?\.|-)\s+")
_DASHES = re.compile("[‐‑‒–—−]")


def normalize(text: str) -> str:
    plain = _DASHES.sub("-", str(text).replace(" ", " ").replace(" ", " "))
    return " ".join(_MARKERS.sub("", plain).lower().split())


# ---------------------------------------------------------------------------
# The recipe as the pipeline saw it
# ---------------------------------------------------------------------------

def _original(conn, db_id: str) -> tuple[list[str], list[str]]:
    """The ingredient and step lines in the pipeline's own wording.

    This mirrors pipeline/nutrition_fact_repository.fetch_recipe deliberately:
    the file we are checking was written against lines built by that function,
    so ours have to be built the same way or every line would read as missing.
    The ORDER is not mirrored and must not be relied on - that function orders
    by (sequence_order, line_id) and this API's own reader orders by
    (sequence_order, ingredient_name), which for recipes whose sequence_order
    is NULL is a different order entirely. Every comparison below is by set.
    """
    ingredients = [
        f"{float(quantity):g} {unit} {name}" + (f", {note}" if note else "")
        for quantity, unit, name, note in conn.execute(
            """SELECT ri.quantity, ri.unit, i.ingredient_name, ri.preparation_note
                 FROM recipe_ingredients ri
                 JOIN ingredients i ON i.ingredient_id = ri.ingredient_id
                WHERE ri.recipe_id = %s
                ORDER BY ri.sequence_order, ri.line_id""",
            (db_id,),
        )
    ]
    steps = [
        instruction
        for (instruction,) in conn.execute(
            "SELECT instruction FROM recipe_steps WHERE recipe_id = %s ORDER BY step_number",
            (db_id,),
        )
    ]
    return ingredients, steps


def _known_rule_ids(conn, rule_ids: list[str]) -> set[str]:
    if not rule_ids:
        return set()
    rows = conn.execute(
        "SELECT rule_id FROM business_rules WHERE rule_id = ANY(%s)", (list(rule_ids),)
    ).fetchall()
    return {row[0] for row in rows}


# ---------------------------------------------------------------------------
# Shape
# ---------------------------------------------------------------------------

def _strings(value) -> list[str] | None:
    if not isinstance(value, list) or not value:
        return None
    if any(not isinstance(item, str) or not item.strip() for item in value):
        return None
    return [item for item in value]


# A rewrite with no changes in it is not a malformed file - it is the pipeline
# saying this recipe needs nothing, or that its own governance refused every
# attempt. It still cannot be stored, but a run that ends this way is an answer
# and the screen should not show it as a breakage. Named here so the run module
# can recognise it without matching prose of its own.
NO_CHANGES = (
    "change_log: empty. The pipeline returns the original recipe with no changes "
    "when its governance refused every attempt, so there is nothing to review."
)


def read_shape(payload: dict) -> tuple[dict, list[str], list[str], str]:
    """The parts of a pipeline result this API stores, or a 400 naming what is wrong.

    Checked by hand rather than with a pydantic model so the message can name
    the field: whoever uploads a file did not write it and cannot fix it, so
    the only useful error is one they can forward verbatim.
    """
    problems: list[str] = []
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail={"error": "not_an_object"})

    recipe = payload.get("recipe")
    if not isinstance(recipe, dict):
        problems.append("recipe: missing, or not an object")
        recipe = {}
    title = recipe.get("title")
    if not isinstance(title, str) or not title.strip():
        problems.append("recipe.title: missing or empty")
    ingredients = _strings(recipe.get("ingredients"))
    if ingredients is None:
        problems.append("recipe.ingredients: must be a non-empty list of non-empty strings")
    steps = _strings(recipe.get("steps"))
    if steps is None:
        problems.append("recipe.steps: must be a non-empty list of non-empty strings")

    change_log = payload.get("change_log")
    if not isinstance(change_log, list):
        problems.append("change_log: missing, or not a list")
        change_log = []
    elif not change_log:
        # The pipeline returns the ORIGINAL recipe with an empty change log
        # when its governance rejected every Chef attempt. Storing that would
        # put a "rewrite" on screen identical to the recipe it rewrote.
        problems.append(NO_CHANGES)
    for position, change in enumerate(change_log):
        where = f"change_log[{position}]"
        if not isinstance(change, dict):
            problems.append(f"{where}: not an object")
            continue
        if not _strings(change.get("rule_ids")):
            problems.append(f"{where}.rule_ids: must be a non-empty list of rule ids")
        before = change.get("text_before", "")
        after = change.get("text_after", "")
        if not isinstance(before, str) or not isinstance(after, str):
            problems.append(f"{where}: text_before and text_after must be strings")
        elif not before.strip() and not after.strip():
            problems.append(f"{where}: records neither text_before nor text_after")

    if problems:
        raise HTTPException(status_code=400, detail={"error": "bad_shape", "problems": problems})

    return recipe, ingredients, steps, payload.get("model")


# ---------------------------------------------------------------------------
# Verification against our own database
# ---------------------------------------------------------------------------

# A quantity or a timing, as the recipe writes it: "4", "1/2", "0.25". A range
# ("30-45 seconds") reads as two numbers, which is what we want - losing either
# end of it is a changed timing.
_NUMBER = re.compile(r"\d+(?:[./]\d+)?")


def _numbers_lost(before: str, after: str) -> list[str]:
    """Amounts and timings in the original line that the rewrite does not carry.

    The pipeline forbids the Chef from changing an amount or a timing - its own
    ideas belong in adaptation_notes, which are never applied - but nothing in
    the pipeline enforces that, and a dropped number is invisible in a diff of
    two long steps.

    Counted as a multiset, so a line that said "4 minutes on each side" and now
    says it once is seen. normalize() strips the leading step marker first,
    because a step number is not an amount. A number the rewrite ADDS is not a
    loss: BIO-002 puts "about 10 minutes" into a step that had no timing, and
    that is the rule doing its job.
    """
    if not before.strip() or not after.strip():
        return []  # an Add has no before and a Remove has no after; neither changed an amount
    kept = Counter(_NUMBER.findall(normalize(after)))
    lost: list[str] = []
    for number in _NUMBER.findall(normalize(before)):
        if kept[number]:
            kept[number] -= 1
        else:
            lost.append(number)
    return lost


def verify(original_ingredients, original_steps, ingredients, steps, change_log, known_rule_ids):
    """What we were able to prove about this file. Returns (checks, problems)."""
    problems: list[str] = []

    original_lines = {normalize(line) for line in original_ingredients + original_steps}
    uploaded_lines = {normalize(line) for line in ingredients + steps}
    uploaded_text = "\n".join(sorted(uploaded_lines))
    original_text = "\n".join(sorted(original_lines))

    cited = sorted({rule_id for change in change_log for rule_id in change["rule_ids"]})
    unknown = [rule_id for rule_id in cited if rule_id not in known_rule_ids]
    for rule_id in unknown:
        problems.append(f"change_log cites {rule_id}, which is not a rule in business_rules.")

    # Each recorded change has to be visible in the two recipes it talks about:
    # the new text in the uploaded one, the old text in ours.
    for change in change_log:
        after = normalize(change.get("text_after", ""))
        before = normalize(change.get("text_before", ""))
        if after and after not in uploaded_text:
            problems.append(
                f'A change claims the rewritten recipe contains "{change["text_after"]}", '
                "but it does not."
            )
        if before and before not in original_text:
            problems.append(
                f'A change claims the original recipe contained "{change["text_before"]}", '
                "but this recipe never had that text. The file may be about a different recipe."
            )

    # Every line of our recipe either survives the rewrite or is named as the
    # text a recorded change replaced. Anything else has gone missing silently,
    # which is what a truncated or hand-edited file looks like.
    replaced = [normalize(c.get("text_before", "")) for c in change_log if c.get("text_before", "").strip()]
    lost = [
        line for line in original_lines
        if line not in uploaded_lines
        and not any(before in line or line in before for before in replaced)
    ]
    for line in lost[:10]:
        problems.append(f'The original line "{line}" is missing and no change accounts for it.')
    if len(lost) > 10:
        problems.append(f"...and {len(lost) - 10} more original lines missing.")

    if uploaded_lines == original_lines:
        problems.append(
            "The rewritten recipe is identical to the original, so there is nothing to review."
        )

    # Reported, never refused. A rewrite that moved a timing is still worth a
    # reviewer's eyes, and refusing the file would throw away its other changes
    # with it. The screen names the number, so the reviewer compares two lines
    # rather than re-reading the whole recipe.
    numbers_changed = []
    for change in change_log:
        lost_numbers = _numbers_lost(change.get("text_before", ""), change.get("text_after", ""))
        if lost_numbers:
            numbers_changed.append({
                "rule_ids": change["rule_ids"],
                "text_before": change["text_before"],
                "text_after": change["text_after"],
                "numbers_lost": lost_numbers,
            })

    checks = {
        "original_lines": len(original_lines),
        "lines_kept": len(original_lines & uploaded_lines),
        "lines_replaced": len(replaced),
        "lines_unexplained": len(lost),
        "lines_added": len(uploaded_lines - original_lines),
        "changes": len(change_log),
        "rules_cited": cited,
        "rules_unknown": unknown,
        "numbers_changed": numbers_changed,
        # Said plainly because it is the one thing a reviewer must not assume:
        # the figures shown beside a rewrite are the original recipe's.
        "nutrition_recomputed": False,
    }
    return checks, problems


# ---------------------------------------------------------------------------
# Approving some of a rewrite
#
# The applied recipe is rebuilt here from the original and the changes a person
# chose - never taken from the request. A browser that could post the approved
# text could post any text and call it approved.
#
# A line the model added that no change cites is not applied, because nothing
# asked for it. The screen marks those lines, so the omission is a visible
# choice rather than a silent one.
# ---------------------------------------------------------------------------

def _place(lines: list[str], text: str) -> int | None:
    """The index of the line this text names: the whole line, else the line containing it."""
    target = normalize(text)
    for index, line in enumerate(lines):
        if normalize(line) == target:
            return index
    for index, line in enumerate(lines):
        if target and target in normalize(line):
            return index
    return None


def _substitute(line: str, before: str, after: str) -> str:
    """Replace before with after inside one line, matching however it is spaced."""
    if normalize(line) == normalize(before):
        return after
    # A lambda replacement, because a recipe line can contain a backslash and
    # re's \g and \1 escapes would read it as a group reference.
    pattern = re.compile(r"\s+".join(re.escape(word) for word in before.split()), re.IGNORECASE)
    replaced, count = pattern.subn(lambda _match: after, line, count=1)
    return replaced if count else line


def unattached_additions(source: dict, uploaded: dict, change_log: list[dict]) -> list[dict]:
    """Lines the rewrite added that no change cites, as their own reviewable items.

    The Chef's C-rules check that every recorded change is real, not that every
    new line was recorded, so a line can arrive with no rule behind it. The
    first real run added a bare "breadcrumbs" ingredient - and that was right:
    the source recipe's step 3 uses breadcrumbs its ingredient list never had.
    So these are not dropped and not applied silently either. They are offered
    to the reviewer the same way a change is, and the screen marks them.

    Accounted for means a change's text_after IS the line. Containment is not
    enough: "breadcrumbs" also appears inside a rewritten step, and reading
    that as an explanation would hide the one case worth seeing.
    """
    original = {normalize(line) for line in (source.get("ingredients") or []) + (source.get("steps") or [])}
    written = {normalize(c["text_after"]) for c in change_log if c.get("text_after", "").strip()}
    extras = []
    for field in ("ingredients", "steps"):
        for line in uploaded.get(field) or []:
            key = normalize(line)
            if key and key not in original and key not in written:
                extras.append({"text": line, "field": field})
    return extras


def build_applied(source: dict, uploaded: dict, change_log: list[dict], accepted: list[int],
                  extras: list[int] | None = None):
    """The original recipe plus the accepted changes. Returns (content, problems).

    Changes are applied in the order they were recorded, each against the result
    of the ones before it, so two edits to one line compose instead of racing.
    A change whose text cannot be found is refused rather than skipped: a
    partial approval that quietly dropped one of the chosen changes would say
    the reviewer approved something they did not see.
    """
    problems: list[str] = []
    ingredients = list(source.get("ingredients") or [])
    steps = list(source.get("steps") or [])
    uploaded_ingredients = {normalize(line) for line in uploaded.get("ingredients") or []}

    for position in accepted:
        change = change_log[position]
        before, after = change.get("text_before", ""), change.get("text_after", "")
        label = f'change {position + 1} ({", ".join(change.get("rule_ids") or [])})'

        if not before.strip():                                  # an addition
            # Which list it joins is decided by where the model put it, not guessed.
            target = ingredients if normalize(after) in uploaded_ingredients else steps
            target.append(after)
            continue

        for lines in (ingredients, steps):
            index = _place(lines, before)
            if index is None:
                continue
            if not after.strip():                               # a removal
                lines.pop(index)
            else:
                lines[index] = _substitute(lines[index], before, after)
            break
        else:
            problems.append(
                f'{label} edits "{before[:60]}", which is no longer in the recipe. '
                "Another accepted change may have replaced the same line."
            )

    # Added lines no change cites, where the reviewer chose to keep them. They
    # go in last so an edit above cannot move the line they were matched against.
    available = unattached_additions(source, uploaded, change_log)
    for position in extras or []:
        extra = available[position]
        (ingredients if extra["field"] == "ingredients" else steps).append(extra["text"])

    if not ingredients or not steps:
        problems.append("The accepted changes would leave the recipe with no ingredients or no steps.")
    return {"title": uploaded.get("title"), "ingredients": ingredients, "steps": steps}, problems


def read_positions(count: int, chosen, what: str, allow_empty: bool) -> list[int]:
    """The positions a reviewer chose out of `count` items. None means all of them."""
    if chosen is None:
        return list(range(count))
    if not isinstance(chosen, list):
        raise HTTPException(status_code=400, detail={"error": f"bad_{what}"})
    if not chosen and not allow_empty:
        raise HTTPException(
            status_code=400,
            detail={"error": "nothing_accepted",
                    "hint": "Approving none of the changes is a rejection; send outcome=rejected instead."},
        )
    bad = [item for item in chosen if not isinstance(item, int) or not 0 <= item < count]
    if bad:
        raise HTTPException(
            status_code=400,
            detail={"error": f"unknown_{what}", "unknown": bad, "available": count},
        )
    return sorted(set(chosen))


def read_accepted(change_log: list[dict], accepted) -> list[int]:
    """The change positions a reviewer chose. None means all of them."""
    return read_positions(len(change_log), accepted, "change", allow_empty=False)

# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

_COLUMNS = """
    enhancement_id, recipe_id, author, content, source_content, change_log,
    adaptation_notes, evidence_sources, stage_reports, rule_ids, checks,
    uploaded_by, created_at, outcome, reviewer, note, decided_at,
    applied_content, applied_changes, applied_rule_ids,
    superseded_at, superseded_by, withdrawn_at, withdrawn_by
"""


def _row(row, recipe_id: str | None = None) -> dict:
    (
        enhancement_id, db_recipe_id, author, content, source_content, change_log,
        adaptation_notes, evidence_sources, stage_reports, rule_ids, checks,
        uploaded_by, created_at, outcome, reviewer, note, decided_at,
        applied_content, applied_changes, applied_rule_ids,
        superseded_at, superseded_by, withdrawn_at, withdrawn_by,
    ) = row
    return {
        "enhancement_id": str(enhancement_id),
        "recipe_id": recipe_id or str(db_recipe_id),
        "db_recipe_id": str(db_recipe_id),
        "author": author,
        "recipe": content,
        # The recipe the rewrite was made from, so a screen can diff the two
        # without re-reading a recipe that may have changed since.
        "original": source_content,
        "change_log": change_log or [],
        "adaptation_notes": adaptation_notes or [],
        "evidence_sources": evidence_sources or {},
        "stage_reports": stage_reports or [],
        "rule_ids": list(rule_ids or []),
        "checks": checks or {},
        "uploaded_by": uploaded_by,
        "created_at": created_at.isoformat(),
        # Lines the rewrite added that no change cites. Offered to the reviewer
        # as their own items rather than dropped: the first real run added a
        # bare "breadcrumbs" ingredient the source recipe's steps already used.
        "unattached": unattached_additions(source_content, content, change_log or []),
        # What the model proposed is `recipe`; what a person approved is `applied`.
        # A rule in rule_ids but not in applied_rule_ids was proposed and refused.
        # Which unattached additions were kept is readable off applied_content
        # itself, so it gets no column of its own.
        "applied": applied_content,
        "applied_changes": applied_changes or [],
        "applied_rule_ids": list(applied_rule_ids or []),
        "review": {
            "outcome": outcome,
            "reviewer": reviewer,
            "note": note,
            "decided_at": decided_at.isoformat() if decided_at else None,
        },
        # A replaced rewrite keeps its own decision: somebody did approve it,
        # on that day, and a later approval does not make that untrue. What it
        # loses is being the one a cook reads.
        "superseded": None if superseded_at is None else {
            "at": superseded_at.isoformat(),
            "by": str(superseded_by),
        },
        # Withdrawn for the same reason and on the same terms: the decision
        # above stays, and this says it no longer reaches a cook.
        "withdrawn": None if withdrawn_at is None else {
            "at": withdrawn_at.isoformat(),
            "by": withdrawn_by,
        },
    }


def _db_id(recipe_id: str) -> str:
    db_id = _resolve(recipe_id)
    if not db_id:
        raise HTTPException(status_code=404, detail={"error": "unknown_recipe", "recipe_id": recipe_id})
    return db_id


def upload(recipe_id: str, payload: dict, uploaded_by: str, model: str | None = None) -> dict:
    """Store one pipeline result for review. Raises 400 with every problem found.

    uploaded_by comes from the verified token, never from the file: custody is
    the one fact about an uploaded artifact that the artifact cannot assert.
    """
    if not uploaded_by:
        raise HTTPException(status_code=400, detail={"error": "no_uploader_on_token"})
    _recipe, ingredients, steps, file_model = read_shape(payload)
    change_log = payload["change_log"]
    db_id = _db_id(recipe_id)

    with _connect() as conn:
        original_ingredients, original_steps = _original(conn, db_id)
        if not original_ingredients and not original_steps:
            raise HTTPException(
                status_code=404,
                detail={"error": "recipe_has_no_text", "recipe_id": recipe_id},
            )
        cited = sorted({r for change in change_log for r in change["rule_ids"]})
        checks, problems = verify(
            original_ingredients, original_steps, ingredients, steps,
            change_log, _known_rule_ids(conn, cited),
        )
        if problems:
            raise HTTPException(
                status_code=400,
                detail={"error": "does_not_match_this_recipe", "recipe_id": recipe_id,
                        "problems": problems, "checks": checks},
            )

        # The model name travels with the file when the pipeline records one.
        # Nothing infers it: "model:unknown" is a worse answer than a wrong one
        # only if you believe a guess, so no guess is made.
        author = f"model:{str(file_model or model or 'unknown').split('/')[-1]}"

        # One waiting rewrite per recipe. Two undecided rewrites of one recipe
        # leave nothing to say which the reviewer meant, and the second is
        # usually somebody pressing the button again rather than a second
        # opinion anybody asked for.
        waiting = conn.execute(
            "SELECT enhancement_id, author, created_at FROM recipe_enhancements"
            " WHERE recipe_id = %s AND outcome IS NULL",
            (db_id,),
        ).fetchone()
        if waiting:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "already_waiting_for_review",
                    "recipe_id": recipe_id,
                    "enhancement_id": str(waiting[0]),
                    "author": waiting[1],
                    "created_at": waiting[2].isoformat(),
                    "hint": "Decide the rewrite already in the queue, then this one can be made. "
                            "Approving or rejecting it both clear the way.",
                },
            )

        row = conn.execute(
            f"""INSERT INTO recipe_enhancements
                    (recipe_id, author, content, source_content, change_log,
                     adaptation_notes, evidence_sources, stage_reports, rule_ids,
                     checks, uploaded_by)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING {_COLUMNS}""",
            (
                db_id, author,
                json.dumps({"title": payload["recipe"]["title"], "ingredients": ingredients, "steps": steps}),
                json.dumps({"ingredients": original_ingredients, "steps": original_steps}),
                json.dumps(change_log),
                json.dumps(payload.get("adaptation_notes") or []),
                json.dumps(payload.get("evidence_sources") or {}),
                json.dumps(payload.get("stage_reports") or []),
                cited,
                json.dumps(checks),
                uploaded_by,
            ),
        ).fetchone()
        conn.commit()
        return _row(row, recipe_id)


def for_recipe(recipe_id: str) -> list[dict]:
    """Every rewrite of one recipe, newest first."""
    db_id = _db_id(recipe_id)
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT {_COLUMNS} FROM recipe_enhancements WHERE recipe_id = %s ORDER BY created_at DESC",
            (db_id,),
        ).fetchall()
    return [_row(row, recipe_id) for row in rows]


def withdraw(enhancement_id: str, reviewer: str, note: str | None = None) -> dict:
    """Take an approved rewrite back off the cook screen.

    The counterpart to being superseded, for when there is no better rewrite to
    put in its place - a reviewer approved something they should not have, and
    the recipe should go back to having no rewrite at all. Before this the only
    way out was to run the pipeline again and approve something over the top,
    or to open a SQL console.

    The decision is not unwritten. outcome stays `applied`, with the reviewer
    and the date somebody decided it: they did approve this, and that remains
    true. What changes is that a cook no longer reads it, and the row now says
    who took it down and when.

    `note` is appended rather than replacing the reviewer's own note, because
    the reason for approving and the reason for withdrawing are two different
    sentences and the second must not erase the first.
    """
    if not reviewer:
        raise HTTPException(status_code=400, detail={"error": "no_reviewer_on_token"})

    with _connect() as conn:
        row = conn.execute(
            f"""UPDATE recipe_enhancements
                   SET withdrawn_at = now(), withdrawn_by = %s,
                       note = CASE
                           WHEN nullif(btrim(%s), '') IS NULL THEN note
                           WHEN note IS NULL THEN %s
                           ELSE note || E'\n\nWithdrawn: ' || %s
                       END
                 WHERE enhancement_id = %s
                   AND outcome = %s
                   AND superseded_at IS NULL AND withdrawn_at IS NULL
             RETURNING {_COLUMNS}""",
            (reviewer, note, note, note, enhancement_id, APPLIED),
        ).fetchone()
        if row is None:
            # One message for every miss, because the reviewer's next move is
            # the same in all of them: look at what this recipe actually has.
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "not_a_live_approved_rewrite",
                    "enhancement_id": enhancement_id,
                    "hint": "Only an approved rewrite that a cook can currently read may be "
                            "withdrawn. This one was rejected, never decided, already withdrawn, "
                            "or already replaced by a later approval.",
                },
            )
        conn.commit()
        return _row(row)


def applied_for(recipe_id: str) -> dict | None:
    """The one approved rewrite, or None. This is the only one a cook may see.

    Trimmed on purpose. The full record carries two people's email addresses -
    who uploaded the file and who approved it - and this endpoint needs no
    account, so it must not hand them out. It also drops the model's unapproved
    proposal and the governance reports: a cook reads the recipe that was
    agreed, and the rest belongs to the review screen.
    """
    db_id = _db_id(recipe_id)
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT {_COLUMNS} FROM recipe_enhancements"
            f" WHERE recipe_id = %s AND outcome = %s"
            f"   AND superseded_at IS NULL AND withdrawn_at IS NULL",
            (db_id, APPLIED),
        ).fetchall()
    if not rows:
        return None
    full = _row(rows[0], recipe_id)
    return {
        "enhancement_id": full["enhancement_id"],
        "recipe_id": full["recipe_id"],
        "author": full["author"],
        "recipe": full["applied"],
        "original": full["original"],
        "change_log": full["applied_changes"],
        "rule_ids": full["applied_rule_ids"],
        "evidence_sources": full["evidence_sources"],
        "decided_at": full["review"]["decided_at"],
        # Said here too, because this is the response a cook screen renders and
        # the figures beside it are the original recipe's.
        "nutrition_recomputed": False,
    }


def queue(limit: int = 50) -> list[dict]:
    """Everything still undecided, oldest first: the review queue."""
    with _connect() as conn:
        rows = conn.execute(
            f"""SELECT {_COLUMNS} FROM recipe_enhancements
                 WHERE outcome IS NULL ORDER BY created_at LIMIT %s""",
            (limit,),
        ).fetchall()
    return [_row(row) for row in rows]


def decide(
    enhancement_id: str,
    outcome: str,
    reviewer: str,
    note: str | None = None,
    accepted: list[int] | None = None,
    extras: list[int] | None = None,
) -> dict:
    """Approve or reject one rewrite. A decision is written once and not revised.

    accepted names the change positions to apply and extras the unattached
    additions to keep; None means all of them in both cases. The
    recipe a cook will read is rebuilt here from the original and those changes,
    never taken from the request - a browser that could post the approved text
    could post any text and call it approved.

    Re-deciding is refused rather than overwritten: the row is the record of
    what somebody decided, and a second reviewer who disagrees needs that to
    still be readable. Changing a mind means rejecting and uploading again.
    """
    if outcome not in OUTCOMES:
        raise HTTPException(status_code=400, detail={"error": "bad_outcome", "allowed": list(OUTCOMES)})
    if not reviewer:
        raise HTTPException(status_code=400, detail={"error": "no_reviewer_on_token"})

    with _connect() as conn:
        from psycopg.errors import UniqueViolation

        applied_content = applied_changes = applied_rules = None
        if outcome == APPLIED:
            pending = conn.execute(
                "SELECT source_content, content, change_log FROM recipe_enhancements"
                " WHERE enhancement_id = %s AND outcome IS NULL",
                (enhancement_id,),
            ).fetchone()
            if pending is None:
                raise HTTPException(
                    status_code=409,
                    detail={"error": "already_decided_or_unknown", "enhancement_id": enhancement_id},
                )
            source, uploaded, change_log = pending
            chosen = read_accepted(change_log, accepted)
            available = unattached_additions(source, uploaded, change_log)
            kept = read_positions(len(available), extras, "addition", allow_empty=True)
            applied, problems = build_applied(source, uploaded, change_log, chosen, kept)
            if problems:
                raise HTTPException(
                    status_code=400,
                    detail={"error": "changes_do_not_combine", "problems": problems},
                )
            applied_content = json.dumps(applied)
            applied_changes = json.dumps([change_log[position] for position in chosen])
            applied_rules = sorted(
                {rule for position in chosen for rule in change_log[position].get("rule_ids") or []}
            )

        # The rewrite a cook currently reads steps down before the new one
        # takes over, in this transaction and in this order: the unique index
        # allows one live approved rewrite per recipe, so approving first would
        # be refused.
        replaced = []
        if outcome == APPLIED:
            replaced = [
                str(found[0])
                for found in conn.execute(
                    """UPDATE recipe_enhancements SET superseded_at = now(), superseded_by = %s
                         WHERE recipe_id = (SELECT recipe_id FROM recipe_enhancements
                                             WHERE enhancement_id = %s)
                           AND enhancement_id <> %s
                           AND outcome = %s
                           AND superseded_at IS NULL AND withdrawn_at IS NULL
                       RETURNING enhancement_id""",
                    (enhancement_id, enhancement_id, enhancement_id, APPLIED),
                ).fetchall()
            ]

        try:
            row = conn.execute(
                f"""UPDATE recipe_enhancements
                       SET outcome = %s, reviewer = %s, note = %s, decided_at = now(),
                           applied_content = %s, applied_changes = %s, applied_rule_ids = %s
                     WHERE enhancement_id = %s AND outcome IS NULL
                 RETURNING {_COLUMNS}""",
                (outcome, reviewer, (note or "").strip() or None,
                 applied_content, applied_changes, applied_rules, enhancement_id),
            ).fetchone()
        except UniqueViolation:
            # A backstop now rather than the rule. The statement above stands
            # the live approved rewrite down, so reaching here means two rows
            # claim one recipe for a reason this code does not model - which is
            # exactly when nothing should be written.
            conn.rollback()
            raise HTTPException(
                status_code=409,
                detail={"error": "already_applied",
                        "hint": "This recipe already has an approved rewrite that could not be "
                                "stood down. Nothing was changed."},
            ) from None
        if row is None:
            conn.rollback()
            raise HTTPException(
                status_code=409,
                detail={"error": "already_decided_or_unknown", "enhancement_id": enhancement_id},
            )
        conn.commit()
        # Which rewrites this decision replaced, so a screen can say so rather
        # than leave a reviewer wondering where the old one went.
        return {**_row(row), "replaced": replaced}
