"""
Reading the real database instead of the fixtures.

Two things are worth knowing about this file:

1. **It calls the rules engine directly, not over HTTP.** `detect_rules.py` and
   `evaluate_rules.py` live in this repository and take a DB connection, so
   there is no reason to make the network carry a call between two processes
   that will be deployed as one. Their HTTP API still exists and is mounted
   beside ours for anyone testing it with Postman.

2. **Not everything is in the database yet.** Households, members and their
   targets live in the recommender schema, which this project has not loaded,
   and the recommender itself has not been delivered. Those two stay on
   fixtures, and `source` says so per payload rather than for the app as a
   whole - a screen can be truthful about one half being live.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import date
from pathlib import Path
from uuid import UUID

from . import config, seed_list

# The rules engine imports its siblings by bare name (`from recipe_facts
# import ...`), which is why their own entry point runs with --app-dir scripts.
SCRIPTS = Path(__file__).resolve().parent.parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

DSN = os.environ.get("SUPABASE_DB_URL") or os.environ.get("MAZIMEAL_DSN", "")

# Nutrients the cook screen shows, in the order it shows them.
NUTRIENT_ORDER = [
    "Energy", "Macro_Protein", "Macro_Carbohydrate", "Macro_Fat", "Fiber",
    "Sodium", "Iron", "Vitamin_C", "Calcium", "Zinc", "Folate",
]
NUTRIENT_LABEL = {
    "Energy": "Calories", "Macro_Protein": "Protein", "Macro_Fat": "Fat",
    "Macro_Carbohydrate": "Carbohydrates", "Fiber": "Fiber", "Sodium": "Sodium",
    "Iron": "Iron", "Vitamin_C": "Vitamin C", "Calcium": "Calcium",
    "Zinc": "Zinc", "Folate": "Folate",
}

# How the rules engine's verdict reads on a cook screen. APPLICABLE means the
# rule would improve the recipe; NOT_APPLICABLE, in every branch they implement,
# means the recipe already does it - which is the nicest thing on the page.
STATUS_FROM_APPLICABILITY = {
    "APPLICABLE": "not_satisfied",
    "NOT_APPLICABLE": "satisfied",
    "NEEDS_CONTEXT": "advisory",
}


# Food.com's recipes arrived with uuid primary keys, but the screens, the
# committed fixtures and the one reviewed suggestion were all written against
# these slugs first. This is the only place the two id schemes meet: a slug in
# the url reads the real row, so every link in the repo and in docs/deploy.md
# shows live data instead of a 404.
DEMO_ALIASES = {
    "falafel-001": "907c9d1f-618e-49c9-a1fd-61be09d75559",        # Falafel
    "souvlaki-002": "53548206-5aaf-46c3-b24c-e500cd68847e",       # Souvlaki
    "sloppy-joes-003": "bfad8d75-c041-4502-8c58-015b81eb2078",    # Best Ever Sloppy Joes
    "tuna-salad-004": "a38f0788-2bdf-4ae9-a82c-509ffb2ae43f",     # Kittencal's Tuna Salad Sandwiches
    "tomato-spaghetti-005": "714e5793-d16f-4fb5-a4d0-41ba2c94ba27",  # Fresh Tomato Spaghetti Sauce
}


def _resolve(recipe_id: str) -> str | None:
    """The uuid to query, or None when the id cannot name a row.

    recipe_id is a uuid column, so an id that is not a uuid makes Postgres
    raise rather than return nothing - which would reach the caller as a 500
    for what is really a missing recipe. Checking the shape here keeps that a
    clean 404.
    """
    candidate = DEMO_ALIASES.get(recipe_id, recipe_id)
    try:
        return str(UUID(candidate))
    except (ValueError, AttributeError, TypeError):
        return None


# Words that say how an ingredient was prepared, not what it is. Matching a
# step on these would put "Cook tomatoes with oil" against every chopped thing
# in the recipe.
_MODIFIERS = {
    "chopped", "plain", "fresh", "dried", "ground", "frozen", "canned", "sliced",
    "minced", "whole", "large", "small", "cooked", "raw", "unsweetened",
    "shredded", "low-fat", "nonfat", "reduced-sodium", "condensed", "crushed",
    "diced", "grated", "boneless", "skinless", "extra", "virgin", "olive",
}


def _steps_for_rule(steps, ingredient_names):
    """The step numbers a rule should be shown against.

    This reads the method text rather than the engine's own matched_steps, for
    a reason worth writing down. The engine cites every step that contributed a
    process fact, and some of its facts are deliberately loose - garlic_heated
    falls back to "a heat verb appears anywhere" - so on one recipe it cites
    the step that heats the oil rather than the step that adds the garlic. For
    deciding a verdict that is sound. For deciding where a cook should read the
    advice it is not: the useful place for "rest the garlic" is the step where
    the garlic goes in.

    So a rule marks the steps that name the ingredient it fired on, and marks
    nothing when the method never names it - which happens, for instance when a
    recipe says "remaining marinade ingredients". A wrong mark costs more than
    a missing one.

    This is approximate and docs/API.md says so where the shape is documented.
    The exact version needs the engine to say which step it means: its
    matched_on carries no recipe_ingredients.line_id today.
    """
    nouns = set()
    for name in ingredient_names:
        for word in re.split(r"[^a-z]+", name.lower()):
            if len(word) > 3 and word not in _MODIFIERS:
                nouns.add(word)
                # "fresh tomatoes" has to find a step that says "tomato".
                for suffix in ("es", "s"):
                    if word.endswith(suffix) and len(word) - len(suffix) > 3:
                        nouns.add(word[: -len(suffix)])
    if not nouns:
        return []
    # The first step that names it, and only that one. Tomatoes often appear
    # twice - "add tomato" and then "add tomato sauce for consistency" - and
    # marking both would print the same rule card twice in one method. Advice
    # belongs where the ingredient is first handled.
    for step in steps:
        if step["step_number"] is None:
            continue
        if any(noun in step["instruction"].lower() for noun in nouns):
            return [step["step_number"]]
    return []


def _connect():
    if not DSN:
        raise RuntimeError("SUPABASE_DB_URL is not set; run with MAZI_REPO=fixture instead.")
    import psycopg

    return psycopg.connect(DSN)


class SupabaseRepo:
    """Recipes and rules from Postgres; household and recommendations still fixtures."""

    name = "supabase"

    def __init__(self, fallback):
        # Whatever the database cannot answer yet comes from here, so a screen
        # keeps working while one half is still being built.
        self.fallback = fallback

    # ---------------------------------------------------------------- household
    def household(self):
        data = self.fallback.household()
        return {**data, "source": "fixture"} if data else None

    def recommendations(self, member_id, meal, target_nutrient):
        data = self.fallback.recommendations(member_id, meal, target_nutrient)
        return {**data, "source": "fixture"} if data else None

    # ------------------------------------------------------------- seed list
    def seed_recipes(self):
        """The 50 spreadsheet recipes, with enough per row to choose between them.

        Everything here is one query. The rule count in particular is counted
        in SQL rather than by running the engine: a rule is a candidate when
        its trigger_code is tagged on one of the recipe's ingredients, which is
        a join, and evaluating all 50 takes 40 seconds - too slow to sit behind
        a list. Verified equal to the engine's own count on all 50 rows, so the
        number here is the number of rule cards the recipe screen will show;
        only the verdicts need the engine.
        """
        rows = seed_list.seed_rows()
        if not rows:
            return {"results": [], "source": "supabase", "note": "seed list not found"}

        by_external = {row["external_source_id"]: row for row in rows}
        with _connect() as conn:
            found = {
                str(external_id): {
                    "recipe_id": str(recipe_id),
                    "name": name,
                    "meal": meal,
                    "servings": servings or 4,
                    "time_min": (prep or 0) + (cook or 0),
                    "tags": list(tags or []),
                    "ingredient_count": ingredients,
                    "step_count": steps,
                    "nutrient_count": nutrients,
                    "rule_count": rules,
                }
                for (
                    external_id, recipe_id, name, meal, servings, prep, cook, tags,
                    ingredients, steps, nutrients, rules,
                ) in conn.execute(
                    """
                    SELECT r.external_source_id, r.recipe_id, r.recipe_name,
                           r.meal_category, r.servings, r.prep_time_min,
                           r.cook_time_min, r.dietary_tags,
                           (SELECT count(*) FROM recipe_ingredients ri
                             WHERE ri.recipe_id = r.recipe_id),
                           (SELECT count(*) FROM recipe_steps st
                             WHERE st.recipe_id = r.recipe_id),
                           (SELECT count(*) FROM recipe_nutrition n
                             WHERE n.recipe_id = r.recipe_id),
                           (SELECT count(DISTINCT br.rule_id)
                              FROM recipe_ingredients ri
                              JOIN ingredient_rule_tags t USING (ingredient_id)
                              JOIN business_rules br
                                ON br.trigger_code = t.rule_code AND br.is_active
                             WHERE ri.recipe_id = r.recipe_id)
                      FROM recipes r
                     WHERE r.external_source_id = ANY(%s)
                       AND r.deleted_at IS NULL
                    """,
                    (list(by_external),),
                )
            }

        # The spreadsheet's order, and a row for every line in it: one that the
        # database does not have is reported as missing rather than dropped, so
        # the screen can say "47 of 50" instead of quietly showing 47.
        results = []
        for row in rows:
            record = found.get(row["external_source_id"])
            results.append(
                {
                    "external_source_id": row["external_source_id"],
                    "cuisine": row["cuisine"],
                    "csv_name": row["csv_name"],
                    **(record or {"recipe_id": None, "name": row["csv_name"]}),
                    "in_database": record is not None,
                }
            )
        return {
            "results": results,
            "total": len(results),
            "in_database": sum(1 for r in results if r["in_database"]),
            "source": "supabase",
        }

    # ------------------------------------------------------------------ recipe
    @staticmethod
    def _approved_rewrite(conn, recipe_id):
        """The approved rewrite's content, or None. Read, never recomputed.

        `applied_content` was built and stored when a reviewer decided: the
        original plus the changes they ticked, plus any unattached addition
        they kept. Rebuilding it here from the proposal would be a second
        opinion about what was approved, and the two could drift.
        """
        row = conn.execute(
            """SELECT applied_content FROM recipe_enhancements
                WHERE recipe_id = %s AND outcome = 'applied'
                  AND superseded_at IS NULL AND withdrawn_at IS NULL""",
            (recipe_id,),
        ).fetchone()
        content = row[0] if row else None
        if isinstance(content, str):
            import json as _json

            content = _json.loads(content)
        return content or None

    @staticmethod
    def _instructions_as_rewritten(instructions, steps, rewritten):
        """The engine's own instruction text, with the rewrite's wording in it.

        By substitution, not by reassembling the string. recipe_facts builds it
        with a "1. " on every line, and that is its business: reproducing the
        format here would mean two places that have to agree forever, and
        getting it wrong would quietly change the text the evaluators read for
        all 400 recipes rather than for the handful with a rewrite.

        A step whose published wording is not in there exactly once is left
        alone - the same refusal the rest of this path makes.
        """
        text = instructions or ""
        lines = [line for line in (rewritten or []) if isinstance(line, str)]
        if not text or not steps or len(lines) != len(steps):
            return instructions
        for step, line in zip(steps, lines):
            was = (step.get("instruction") or "").strip()
            if was and was != line.strip() and text.count(was) == 1:
                text = text.replace(was, line.strip())
        return text

    @staticmethod
    def _as_rewritten(steps, rewritten):
        """The published steps carrying the rewrite's text, or them unchanged.

        Only at an equal length, because that is the only case in which the
        step at one position is the same step on both sides. The same rule the
        cook screen uses to decide whether it may show the rewritten steps at
        all - see web/src/features/cook/adjustedSteps.js - so the rules a cook
        reads are matched against the text in front of them, not against the
        recipe it replaced.
        """
        lines = [line for line in (rewritten or []) if isinstance(line, str)]
        if not steps or len(lines) != len(steps):
            return steps
        return [{**step, "instruction": line} for step, line in zip(steps, lines)]

    def recipe(self, recipe_id):
        db_id = _resolve(recipe_id)
        if db_id is None:
            return None
        with _connect() as conn:
            row = self._recipe_row(conn, db_id)
            if not row:
                return None
            ingredients = self._ingredients(conn, db_id)
            steps = self._steps(conn, db_id)
            nutrition = self._nutrition(conn, db_id, row["servings"] or 4)
            # The rules are evaluated against the recipe a cook will cook. The
            # AI pipeline only ever sees recipe_safe bioavailability and
            # food_synergy rules - 20 of the 54 active ones - so a rewrite
            # leaves every inhibitor and glycemic rule undecided, and the
            # engine is the only thing that judges them. Reading the published
            # steps instead made it judge a recipe nobody is cooking: it went
            # on asking for a change the approved rewrite had already made.
            rewrite = self._approved_rewrite(conn, db_id)
            rewritten_steps = (rewrite or {}).get("steps")
            rule_steps = self._as_rewritten(steps, rewritten_steps)

            payload = {
                # The id the caller used, not the row's, so a slug stays a slug
                # for the next request - the suggestions endpoint is keyed on it.
                "recipe_id": recipe_id,
                "db_recipe_id": str(row["recipe_id"]),
                "name": row["recipe_name"],
                "meal": row["meal_category"],
                "servings": row["servings"] or 4,
                "time_min": (row["prep_time_min"] or 0) + (row["cook_time_min"] or 0),
                "tags": list(row["dietary_tags"] or []),
                "image_url": None,
                "ingredients": ingredients,
                "nutrition_per_serving": nutrition,
                "provenance": self._provenance(ingredients, nutrition),
                "steps": steps,
                "matched_rules": self._rules(
                    conn, db_id, ingredients, rule_steps,
                    published=steps, rewritten=rewritten_steps,
                ),
                "source": "supabase",
            }
        return payload

    @staticmethod
    def _recipe_row(conn, recipe_id):
        cur = conn.execute(
            """SELECT recipe_id, recipe_name, meal_category, servings, prep_time_min,
                      cook_time_min, dietary_tags
               FROM recipes WHERE recipe_id = %s""",
            (recipe_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        return dict(zip([c.name for c in cur.description], row))

    @staticmethod
    def _ingredients(conn, recipe_id):
        """One row per ingredient line, carrying how its gram weight was arrived at.

        `quantity_g` is never a figure the source gave us. Food.com ships two
        parallel lists - names and bare numbers, no units - matched by
        position, so every gram weight is a guessed pairing times a guessed
        measure. The columns that say which guess was made (`measure`,
        `grams_source`, `quantity_aligned`) travel with the line rather than
        being collapsed away, because a wrong nutrition number can only be
        traced back through them.
        """
        cur = conn.execute(
            """SELECT ri.line_id, i.ingredient_name, ri.quantity, ri.unit, ri.measure,
                      ri.quantity_g, ri.grams_source, ri.quantity_aligned,
                      ri.sequence_order, ri.is_optional, ri.preparation_note,
                      (SELECT count(*) FROM v_ingredient_nutrition v
                        WHERE v.ingredient_id = ri.ingredient_id)
               FROM recipe_ingredients ri
               JOIN ingredients i USING (ingredient_id)
               WHERE ri.recipe_id = %s
               ORDER BY ri.sequence_order NULLS LAST, i.ingredient_name""",
            (recipe_id,),
        )
        return [
            {
                "line_id": str(line_id),
                "name": name,
                "quantity": float(quantity) if quantity is not None else None,
                "unit": measure or unit,
                "grams": float(grams) if grams is not None else None,
                "grams_source": grams_source,
                # `unit` holds a placeholder ("unit", "portion") on every row we
                # have, so the measure beside it is the only real unit there is.
                "measure": measure,
                "raw_unit": unit,
                # FALSE means the two source lists had different lengths for
                # this recipe, so the number may belong to another ingredient.
                "quantity_aligned": None if aligned is None else bool(aligned),
                "sequence_order": sequence_order,
                "nutrient_count": int(nutrients),
                "is_optional": bool(is_optional),
                "required_by_rule": None,
                "notes": note,
            }
            for (
                line_id, name, quantity, unit, measure, grams, grams_source,
                aligned, sequence_order, is_optional, note, nutrients,
            ) in cur
        ]

    def _nutrition(self, conn, recipe_id, servings):
        """Published values where the dataset has them, derived from grams otherwise."""
        published = {
            nutrient: (float(value), unit)
            for nutrient, value, unit in conn.execute(
                "SELECT nutrient_id, per_serving, unit FROM recipe_nutrition WHERE recipe_id = %s",
                (recipe_id,),
            )
        }
        derived = {
            nutrient: (float(value), unit)
            for nutrient, value, unit in conn.execute(
                """SELECT n.nutrient_id,
                          SUM(n.value_per_100g * ri.quantity_g / 100.0) / NULLIF(%s, 0),
                          MIN(n.unit)
                     FROM recipe_ingredients ri
                     -- The view, not the table underneath it: once a second
                     -- source sits beside USDA there are two rows per nutrient
                     -- and summing the table would count the ingredient twice.
                     -- The view picks one by data_sources.precedence.
                     JOIN v_ingredient_nutrition n USING (ingredient_id)
                    WHERE ri.recipe_id = %s AND ri.quantity_g IS NOT NULL
                    GROUP BY n.nutrient_id""",
                (servings, recipe_id),
            )
        }

        out = []
        for nutrient in NUTRIENT_ORDER:
            if nutrient in published:
                value, unit = published[nutrient]
                source, confidence = "published", 1.0
            elif nutrient in derived:
                value, unit = derived[nutrient]
                source, confidence = "derived", 0.6
            else:
                continue
            # Both candidates travel, not just the one that won. Where the
            # dataset publishes a nutrient we can also compute it, and the two
            # disagreeing is the only measurement we have of how wrong the
            # gram chain is - so the comparison belongs in the payload rather
            # than in a one-off query someone runs by hand.
            pub_value = round(published[nutrient][0], 1) if nutrient in published else None
            der_value = round(derived[nutrient][0], 1) if nutrient in derived else None
            ratio = (
                round(der_value / pub_value, 2)
                if pub_value not in (None, 0) and der_value is not None
                else None
            )
            out.append(
                {
                    "nutrient": nutrient,
                    "label": NUTRIENT_LABEL.get(nutrient, nutrient),
                    "value": round(value, 1),
                    "unit": unit,
                    "source": source,
                    "confidence": confidence,
                    "published_value": pub_value,
                    "derived_value": der_value,
                    "derived_over_published": ratio,
                    "pct_of_target": None,  # the screen works this out per member
                    "top_sources": [],
                }
            )
        return out

    @staticmethod
    def _provenance(ingredients, nutrition):
        """Where this recipe's numbers came from, counted rather than asserted.

        Nothing here is new information: it is the per-line and per-nutrient
        fields above, totalled, so a screen can say "15 of 17 weights are a
        measure guess and the two sources disagree by 2.7x" without walking
        the payload itself.
        """
        energy = next((n for n in nutrition if n["nutrient"] == "Energy"), None)
        return {
            "lines": len(ingredients),
            "lines_misaligned": sum(1 for i in ingredients if i["quantity_aligned"] is False),
            "grams_from_measure": sum(1 for i in ingredients if i["grams_source"] == "measure"),
            "grams_assumed": sum(1 for i in ingredients if i["grams_source"] == "assumed"),
            "grams_missing": sum(1 for i in ingredients if i["grams"] is None),
            "lines_without_nutrition": sum(1 for i in ingredients if not i["nutrient_count"]),
            "lines_partial_nutrition": sum(
                1 for i in ingredients if 0 < i["nutrient_count"] < 28
            ),
            "sequence_order_set": sum(1 for i in ingredients if i["sequence_order"] is not None),
            "published_count": sum(1 for n in nutrition if n["source"] == "published"),
            "derived_count": sum(1 for n in nutrition if n["source"] == "derived"),
            # The calibration check: Food.com publishes Energy and we can also
            # compute it, so this one ratio stands in for the accuracy of every
            # nutrient that only exists by computation.
            "energy_published": energy and energy["published_value"],
            "energy_derived": energy and energy["derived_value"],
            "energy_ratio": energy and energy["derived_over_published"],
        }

    @staticmethod
    def _steps(conn, recipe_id):
        return [
            {
                "step_number": number,
                "title": None,
                "instruction": instruction,
                "duration_min": duration,
                "is_key_step": False,
                "ingredient_line_ids": [],
                "technique": None,
            }
            for number, instruction, duration in conn.execute(
                """SELECT step_number, instruction, duration_min FROM recipe_steps
                   WHERE recipe_id = %s ORDER BY step_number""",
                (recipe_id,),
            )
        ]

    def _rules(self, conn, recipe_id, ingredients, steps, published=None, rewritten=None):
        """The rules engine's output, reshaped into what the screens read.

        `steps` is the recipe as it will be read, which is the approved
        rewrite's text where there is one. Only the instructions are swapped:
        which rules are candidates at all comes from the codes tagged on each
        ingredient row, and a rewrite's own ingredient lines are not tagged, so
        a rule that only a new ingredient would trigger cannot be detected
        here. That gap is the reviewer's, and it is why the review screen
        offers an unattached addition as its own item to accept.
        """
        from dataclasses import replace

        from detect_rules import detect_rules_from_facts
        from evaluate_rules import evaluate_rule, extract_process_facts
        from recipe_facts import RecipeNotFound, build_recipe_facts

        try:
            facts = build_recipe_facts(conn, recipe_id)
        except RecipeNotFound:
            return []

        # What the evaluators read for process facts - whether the garlic was
        # crushed and rested, whether the legumes were soaked - is this text.
        # Rewritten into, never reassembled, and only where this recipe has an
        # approved rewrite; otherwise the engine's own string stands untouched.
        if rewritten:
            instructions = self._instructions_as_rewritten(
                facts.instructions, published or [], rewritten
            )
            if instructions != facts.instructions:
                facts = replace(facts, instructions=instructions)

        candidates = detect_rules_from_facts(conn, facts)
        if not candidates:
            return []
        process_facts = extract_process_facts(facts)

        by_name = {item["name"].lower(): item["line_id"] for item in ingredients}
        meta = self._rule_metadata(conn, [c.rule_id for c in candidates])

        out = []
        for candidate in candidates:
            evaluated = evaluate_rule(candidate, facts, process_facts)
            info = meta.get(candidate.rule_id, {})
            status = STATUS_FROM_APPLICABILITY.get(
                str(evaluated.applicability_status), "advisory"
            )
            # do_not_automate never reaches a cook, whatever the verdict was.
            if info.get("automation_status") == "do_not_automate":
                status = "needs_review"

            # RecipeFacts already carries the codes tagged on each line, so the
            # ingredients a rule fired on are in hand - no second query.
            line_ids = [
                by_name[fact.ingredient_name.lower()]
                for fact in facts.ingredients
                if candidate.trigger_code in fact.rule_codes
                and fact.ingredient_name.lower() in by_name
            ]
            matched_names = [name for _, name in evaluated.matched_ingredients]
            step_numbers = _steps_for_rule(steps, matched_names)
            out.append(
                {
                    "rule_id": candidate.rule_id,
                    "name": candidate.rule_name,
                    "status": status,
                    # Which of the four categories this is. Read by cook_scope
                    # to decide whether a cook sees it at all.
                    "rule_category": info.get("rule_category"),
                    "automation_status": info.get("automation_status"),
                    "evidence_tier": info.get("evidence_tier"),
                    "target_code": info.get("target_code"),
                    "target_nutrient": info.get("target_nutrient_or_outcome"),
                    # type names the primary target, for readers written
                    # against the original contract; step_numbers is additive,
                    # because a rule about resting garlic is about both the
                    # garlic line and the step that heats it.
                    "applies_to": {
                        "type": (
                            "ingredients" if line_ids
                            else "step" if step_numbers
                            else "meal"
                        ),
                        "line_ids": line_ids,
                        "step_numbers": step_numbers,
                    },
                    "engine_action": info.get("recipe_engine_instruction") or info.get("action"),
                    "why": info.get("mechanism") or evaluated.reason,
                    "source_url": info.get("source_url"),
                }
            )
        return out

    @staticmethod
    def _rule_metadata(conn, rule_ids):
        if not rule_ids:
            return {}
        cur = conn.execute(
            """SELECT rule_id, rule_category, automation_status, evidence_tier, target_code,
                      target_nutrient_or_outcome, action, recipe_engine_instruction,
                      mechanism, source_url
                 FROM business_rules WHERE rule_id = ANY(%s)""",
            (list(rule_ids),),
        )
        columns = [c.name for c in cur.description]
        return {row[0]: dict(zip(columns, row)) for row in cur}

def get_supabase_repo(fallback):
    return SupabaseRepo(fallback)
