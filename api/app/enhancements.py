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
        problems.append(
            "change_log: empty. The pipeline returns the original recipe with no changes "
            "when its governance refused every attempt, so there is nothing to review."
        )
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

    checks = {
        "original_lines": len(original_lines),
        "lines_kept": len(original_lines & uploaded_lines),
        "lines_replaced": len(replaced),
        "lines_unexplained": len(lost),
        "lines_added": len(uploaded_lines - original_lines),
        "changes": len(change_log),
        "rules_cited": cited,
        "rules_unknown": unknown,
        # Said plainly because it is the one thing a reviewer must not assume:
        # the figures shown beside a rewrite are the original recipe's.
        "nutrition_recomputed": False,
    }
    return checks, problems


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

_COLUMNS = """
    enhancement_id, recipe_id, author, content, source_content, change_log,
    adaptation_notes, evidence_sources, stage_reports, rule_ids, checks,
    uploaded_by, created_at, outcome, reviewer, note, decided_at
"""


def _row(row, recipe_id: str | None = None) -> dict:
    (
        enhancement_id, db_recipe_id, author, content, source_content, change_log,
        adaptation_notes, evidence_sources, stage_reports, rule_ids, checks,
        uploaded_by, created_at, outcome, reviewer, note, decided_at,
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
        "review": {
            "outcome": outcome,
            "reviewer": reviewer,
            "note": note,
            "decided_at": decided_at.isoformat() if decided_at else None,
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


def applied_for(recipe_id: str) -> dict | None:
    """The one approved rewrite, or None. This is the only one a cook may see."""
    db_id = _db_id(recipe_id)
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT {_COLUMNS} FROM recipe_enhancements WHERE recipe_id = %s AND outcome = %s",
            (db_id, APPLIED),
        ).fetchall()
    return _row(rows[0], recipe_id) if rows else None


def queue(limit: int = 50) -> list[dict]:
    """Everything still undecided, oldest first: the review queue."""
    with _connect() as conn:
        rows = conn.execute(
            f"""SELECT {_COLUMNS} FROM recipe_enhancements
                 WHERE outcome IS NULL ORDER BY created_at LIMIT %s""",
            (limit,),
        ).fetchall()
    return [_row(row) for row in rows]


def decide(enhancement_id: str, outcome: str, reviewer: str, note: str | None = None) -> dict:
    """Approve or reject one rewrite. A decision is written once and not revised.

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

        try:
            row = conn.execute(
                f"""UPDATE recipe_enhancements
                       SET outcome = %s, reviewer = %s, note = %s, decided_at = now()
                     WHERE enhancement_id = %s AND outcome IS NULL
                 RETURNING {_COLUMNS}""",
                (outcome, reviewer, (note or "").strip() or None, enhancement_id),
            ).fetchone()
        except UniqueViolation:
            # uq_re_applied_per_recipe: this recipe already has an approved
            # rewrite. Two approved rewrites of one recipe have no defined
            # winner, so the second is refused rather than silently shadowed.
            conn.rollback()
            raise HTTPException(
                status_code=409,
                detail={"error": "already_applied",
                        "hint": "Reject the applied rewrite first; one recipe has one approved rewrite."},
            ) from None
        if row is None:
            conn.rollback()
            raise HTTPException(
                status_code=409,
                detail={"error": "already_decided_or_unknown", "enhancement_id": enhancement_id},
            )
        conn.commit()
        return _row(row)
