#!/usr/bin/env python3
"""Tests for uploaded AI-rewritten recipes (migration 015, api/app/enhancements.py).

The rewrite is produced by the offline pipeline, which cannot run in this API's
process, so a file crosses the gap instead. A file is not evidence of itself, and
these tests cover the four claims the upload path rests on:

  * a file that is not about THIS recipe is refused, whatever it claims;
  * a file that quietly loses lines of the original is refused;
  * a rewrite is invisible to a cook until somebody approves it;
  * who uploaded and who approved cannot come from the browser.

The shape and verification tests need no database. The behaviour tests need a
disposable local PostgreSQL and skip otherwise, so the normal run needs no database:

    createdb -h 127.0.0.1 -U postgres mazi_enh_test
    DSN=postgresql://postgres@127.0.0.1/mazi_enh_test
    psql "$DSN" -f schema/00_data_sources.sql -f schema/01_recipes.sql
    psql "$DSN" -f schema/migrations/001_household_identity.sql   # for gen_ulid()
    psql "$DSN" -f schema/migrations/015_recipe_enhancements.sql

    MAZIMEAL_TEST_DSN=$DSN python3 -m pytest tests/test_enhancements.py -v

Safety: tests/dbguard.py refuses any non-local host, so these can never reach
Supabase. Every row written is deleted again in tearDown, and only rows for this
module's own synthetic recipe are touched.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))
sys.path.insert(0, str(REPO / "api"))
import dbguard  # noqa: E402

DSN = os.environ.get("MAZIMEAL_TEST_DSN")
if DSN:
    dbguard.assert_local_dsn(DSN) if hasattr(dbguard, "assert_local_dsn") else dbguard.assert_local_host(
        dbguard.host_of_dsn(DSN)
    )

try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

from fastapi import HTTPException  # noqa: E402

from app import enhancements  # noqa: E402

MIGRATION = (REPO / "schema" / "migrations" / "015_recipe_enhancements.sql").read_text()

ORIGINAL_INGREDIENTS = ["2 unit garlic", "1 unit chickpeas", "0.25 unit of fresh mint"]
ORIGINAL_STEPS = ["Peel and roughly chop the garlic.", "Fry in batches for 2-3 minutes."]


def a_file(ingredients=None, steps=None, change_log=None, **extra):
    """A pipeline result with one Add change, by default a valid one."""
    payload = {
        "recipe": {
            "title": "Falafel",
            "ingredients": ingredients if ingredients is not None
            else ORIGINAL_INGREDIENTS + ["1 tbsp lemon juice"],
            "steps": steps if steps is not None else ORIGINAL_STEPS,
        },
        "change_log": change_log if change_log is not None else [
            {"rule_ids": ["SYN-001"], "text_before": "", "text_after": "1 tbsp lemon juice"}
        ],
    }
    payload.update(extra)
    return payload


def check(payload, known=("SYN-001", "BIO-002")):
    recipe, ingredients, steps, _model = enhancements.read_shape(payload)
    return enhancements.verify(
        ORIGINAL_INGREDIENTS, ORIGINAL_STEPS, ingredients, steps,
        payload["change_log"], set(known),
    )


# --------------------------------------------------------------- the migration


class MigrationText(unittest.TestCase):
    def test_it_is_additive_and_safe_to_re_run(self):
        self.assertIn("CREATE TABLE IF NOT EXISTS", MIGRATION)
        for forbidden in ("DROP TABLE", "DELETE FROM", "TRUNCATE", "ALTER TABLE public.recipes"):
            self.assertNotIn(forbidden, MIGRATION, f"{forbidden} has no place in an additive migration")

    def test_the_browser_keys_cannot_reach_the_table(self):
        self.assertIn("ENABLE ROW LEVEL SECURITY", MIGRATION)
        self.assertIn("REVOKE ALL ON public.recipe_enhancements FROM anon, authenticated", MIGRATION)
        self.assertNotIn("CREATE POLICY", MIGRATION)

    def test_the_original_is_kept_with_the_rewrite(self):
        """A diff read against the recipe today would misreport a rewrite made
        before somebody edited that recipe."""
        self.assertIn("source_content    JSONB       NOT NULL", MIGRATION)
        self.assertIn("ck_re_source", MIGRATION)

    def test_a_null_safe_content_check(self):
        """A bare jsonb_typeof(content -> 'key') is NULL for a missing key, and a
        CHECK that evaluates to NULL passes. The constraint must coalesce."""
        self.assertIn("coalesce(jsonb_typeof(content -> 'steps'), '') = 'array'", MIGRATION)
        self.assertIn("coalesce(jsonb_typeof(content -> 'ingredients'), '') = 'array'", MIGRATION)
        self.assertIn("coalesce(jsonb_typeof(source_content -> 'steps'), '') = 'array'", MIGRATION)

    def test_a_decision_is_all_three_columns_or_none(self):
        self.assertIn("ck_re_decision", MIGRATION)

    def test_one_approved_rewrite_per_recipe(self):
        self.assertIn("uq_re_applied_per_recipe", MIGRATION)
        self.assertIn("WHERE outcome = 'applied'", MIGRATION)

    def test_the_two_outcomes_are_the_ones_the_module_sends(self):
        for outcome in enhancements.OUTCOMES:
            self.assertIn(f"'{outcome}'", MIGRATION)


# ------------------------------------------------------------------- the shape


class Shape(unittest.TestCase):
    def detail(self, payload):
        with self.assertRaises(HTTPException) as caught:
            enhancements.read_shape(payload)
        self.assertEqual(caught.exception.status_code, 400)
        return json.dumps(caught.exception.detail)

    def test_a_valid_file_reads(self):
        recipe, ingredients, steps, model = enhancements.read_shape(a_file(model="gpt-oss-120b"))
        self.assertEqual(recipe["title"], "Falafel")
        self.assertEqual(len(ingredients), 4)
        self.assertEqual(model, "gpt-oss-120b")

    def test_a_file_that_names_no_model_is_not_guessed_at(self):
        *_, model = enhancements.read_shape(a_file())
        self.assertIsNone(model)

    def test_an_empty_change_log_is_refused_with_the_reason(self):
        detail = self.detail(a_file(change_log=[]))
        self.assertIn("governance refused every attempt", detail)

    def test_a_missing_recipe_body(self):
        self.assertIn("recipe", self.detail({"change_log": [{"rule_ids": ["X"], "text_after": "y"}]}))

    def test_steps_must_be_strings(self):
        self.assertIn("recipe.steps", self.detail(a_file(steps=[{"instruction": "Fry it."}])))

    def test_a_change_must_cite_a_rule(self):
        detail = self.detail(a_file(change_log=[{"rule_ids": [], "text_before": "", "text_after": "x"}]))
        self.assertIn("rule_ids", detail)

    def test_a_change_must_record_some_text(self):
        detail = self.detail(a_file(change_log=[{"rule_ids": ["SYN-001"], "text_before": "", "text_after": ""}]))
        self.assertIn("neither text_before nor text_after", detail)

    def test_every_problem_is_reported_at_once(self):
        """Whoever uploads a file did not write it, so one error at a time means
        one round trip to its author per error."""
        detail = json.loads(self.detail({"recipe": {}, "change_log": []}))
        self.assertGreater(len(detail["problems"]), 2)


# ------------------------------------------- verification against our own rows


class Verification(unittest.TestCase):
    def test_a_good_file_has_no_problems(self):
        checks, problems = check(a_file())
        self.assertEqual(problems, [])
        self.assertEqual(checks["lines_unexplained"], 0)
        self.assertEqual(checks["lines_added"], 1)
        self.assertEqual(checks["rules_cited"], ["SYN-001"])

    def test_nutrition_is_never_claimed_to_be_recomputed(self):
        checks, _ = check(a_file())
        self.assertFalse(checks["nutrition_recomputed"])

    def test_a_dropped_line_is_refused_and_named(self):
        kept = ORIGINAL_INGREDIENTS[:1] + ["1 tbsp lemon juice"]
        _checks, problems = check(a_file(ingredients=kept))
        self.assertTrue(any("chickpeas" in p for p in problems), problems)
        self.assertTrue(any("missing and no change accounts for it" in p for p in problems))

    def test_a_dropped_line_is_fine_when_a_change_names_it(self):
        _checks, problems = check(a_file(
            ingredients=["2 unit garlic", "0.25 unit of fresh mint", "1 unit cooked chickpeas"],
            change_log=[{"rule_ids": ["BIO-002"], "text_before": "1 unit chickpeas",
                         "text_after": "1 unit cooked chickpeas"}],
        ))
        self.assertEqual(problems, [])

    def test_text_after_must_really_be_in_the_rewrite(self):
        _checks, problems = check(a_file(change_log=[
            {"rule_ids": ["SYN-001"], "text_before": "", "text_after": "a sprinkle of moon dust"}
        ]))
        self.assertTrue(any("but it does not" in p for p in problems), problems)

    def test_a_file_about_a_different_recipe_is_refused(self):
        _checks, problems = check(a_file(change_log=[
            {"rule_ids": ["SYN-001"], "text_before": "3 unit pork shoulder",
             "text_after": "1 tbsp lemon juice"}
        ]))
        self.assertTrue(any("different recipe" in p for p in problems), problems)

    def test_an_unknown_rule_id_is_refused(self):
        _checks, problems = check(a_file(change_log=[
            {"rule_ids": ["SYN-999"], "text_before": "", "text_after": "1 tbsp lemon juice"}
        ]), known=("SYN-001",))
        self.assertTrue(any("SYN-999" in p for p in problems), problems)

    def test_a_rewrite_identical_to_the_original_is_refused(self):
        _checks, problems = check(a_file(
            ingredients=ORIGINAL_INGREDIENTS,
            change_log=[{"rule_ids": ["SYN-001"], "text_before": "", "text_after": "2 unit garlic"}],
        ))
        self.assertTrue(any("identical to the original" in p for p in problems), problems)

    def test_list_markers_and_case_do_not_read_as_edits(self):
        """The pipeline shows the model "- 2 unit garlic" and "1. Fry it", and a
        model copying a line back often keeps the marker."""
        _checks, problems = check(a_file(
            ingredients=["- 2 Unit Garlic", "- 1 unit  chickpeas", "- 0.25 unit of fresh mint",
                         "- 1 tbsp lemon juice"],
            steps=["1. Peel and roughly chop the garlic.", "2. Fry in batches for 2-3 minutes."],
        ))
        self.assertEqual(problems, [])

    def test_a_typographic_dash_does_not_read_as_an_edit(self):
        _checks, problems = check(a_file(
            steps=["Peel and roughly chop the garlic.", "Fry in batches for 2–3 minutes."],
        ))
        self.assertEqual(problems, [])

    def test_order_is_not_compared(self):
        """Our reader orders ingredients by name, the pipeline's by line id, so
        the same recipe arrives in a different order."""
        _checks, problems = check(a_file(
            ingredients=["1 tbsp lemon juice", "0.25 unit of fresh mint", "2 unit garlic",
                         "1 unit chickpeas"],
            steps=list(reversed(ORIGINAL_STEPS)),
        ))
        self.assertEqual(problems, [])


# --------------------------------------------------------- behaviour, with a db


@unittest.skipIf(not DSN, "set MAZIMEAL_TEST_DSN to a disposable local database to run these")
@unittest.skipIf(psycopg is None, "psycopg is not installed")
class Behaviour(unittest.TestCase):
    recipe_id: str

    def setUp(self):
        self.recipe_id = str(uuid.uuid4())
        self.connection = psycopg.connect(DSN)
        self.connection.execute(
            "INSERT INTO recipes (recipe_id, recipe_name) VALUES (%s, %s)",
            (self.recipe_id, "Enhancement test recipe"),
        )
        self.connection.commit()
        enhancements._connect = lambda: psycopg.connect(DSN)
        enhancements._resolve = lambda rid: rid
        enhancements._original = lambda conn, db_id: (ORIGINAL_INGREDIENTS, ORIGINAL_STEPS)
        enhancements._known_rule_ids = lambda conn, ids: set(ids)

    def tearDown(self):
        self.connection.execute("DELETE FROM recipe_enhancements WHERE recipe_id = %s", (self.recipe_id,))
        self.connection.execute("DELETE FROM recipes WHERE recipe_id = %s", (self.recipe_id,))
        self.connection.commit()
        self.connection.close()

    def upload(self, payload=None, **kw):
        return enhancements.upload(self.recipe_id, payload or a_file(), uploaded_by="kevin@example.com", **kw)

    def test_the_diff_can_be_read_without_re_reading_the_recipe(self):
        record = self.upload()
        self.assertEqual(record["original"]["ingredients"], ORIGINAL_INGREDIENTS)
        self.assertEqual(record["original"]["steps"], ORIGINAL_STEPS)
        self.assertEqual(len(record["recipe"]["ingredients"]), len(ORIGINAL_INGREDIENTS) + 1)

    def test_an_upload_is_stored_undecided(self):
        record = self.upload()
        self.assertIsNone(record["review"]["outcome"])
        self.assertEqual(record["uploaded_by"], "kevin@example.com")
        self.assertEqual(record["rule_ids"], ["SYN-001"])

    def test_the_author_is_the_model_and_the_uploader_is_a_person(self):
        record = self.upload(a_file(model="openai/gpt-oss-120b"))
        self.assertEqual(record["author"], "model:gpt-oss-120b")
        self.assertNotIn("kevin", record["author"])

    def test_a_file_naming_no_model_is_recorded_as_unknown_not_as_the_uploader(self):
        self.assertEqual(self.upload()["author"], "model:unknown")

    def test_an_upload_with_no_uploader_on_the_token_is_refused(self):
        with self.assertRaises(HTTPException) as caught:
            enhancements.upload(self.recipe_id, a_file(), uploaded_by="")
        self.assertEqual(caught.exception.detail["error"], "no_uploader_on_token")

    def test_a_cook_sees_nothing_until_it_is_approved(self):
        record = self.upload()
        self.assertIsNone(enhancements.applied_for(self.recipe_id))
        enhancements.decide(record["enhancement_id"], "applied", reviewer="jess@example.com")
        self.assertIsNotNone(enhancements.applied_for(self.recipe_id))

    def test_a_rejected_rewrite_never_reaches_a_cook(self):
        record = self.upload()
        enhancements.decide(record["enhancement_id"], "rejected", reviewer="jess@example.com")
        self.assertIsNone(enhancements.applied_for(self.recipe_id))

    def test_a_decision_is_not_revised(self):
        record = self.upload()
        enhancements.decide(record["enhancement_id"], "rejected", reviewer="jess@example.com")
        with self.assertRaises(HTTPException) as caught:
            enhancements.decide(record["enhancement_id"], "applied", reviewer="someone@example.com")
        self.assertEqual(caught.exception.status_code, 409)

    def test_a_second_approval_of_one_recipe_is_refused(self):
        first = self.upload()
        second = self.upload(a_file(ingredients=ORIGINAL_INGREDIENTS + ["2 tbsp lemon juice"],
                                    change_log=[{"rule_ids": ["SYN-001"], "text_before": "",
                                                 "text_after": "2 tbsp lemon juice"}]))
        enhancements.decide(first["enhancement_id"], "applied", reviewer="jess@example.com")
        with self.assertRaises(HTTPException) as caught:
            enhancements.decide(second["enhancement_id"], "applied", reviewer="jess@example.com")
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.detail["error"], "already_applied")

    def test_a_decision_with_no_reviewer_on_the_token_is_refused(self):
        record = self.upload()
        with self.assertRaises(HTTPException) as caught:
            enhancements.decide(record["enhancement_id"], "applied", reviewer="")
        self.assertEqual(caught.exception.detail["error"], "no_reviewer_on_token")

    def test_an_unknown_outcome_is_refused(self):
        record = self.upload()
        with self.assertRaises(HTTPException) as caught:
            enhancements.decide(record["enhancement_id"], "maybe", reviewer="jess@example.com")
        self.assertEqual(caught.exception.detail["error"], "bad_outcome")

    def test_the_queue_holds_only_undecided_rewrites(self):
        record = self.upload()
        ids = [row["enhancement_id"] for row in enhancements.queue()]
        self.assertIn(record["enhancement_id"], ids)
        enhancements.decide(record["enhancement_id"], "rejected", reviewer="jess@example.com")
        ids = [row["enhancement_id"] for row in enhancements.queue()]
        self.assertNotIn(record["enhancement_id"], ids)

    def test_a_file_that_does_not_match_is_never_stored(self):
        with self.assertRaises(HTTPException) as caught:
            self.upload(a_file(ingredients=["1 tbsp lemon juice"]))
        self.assertEqual(caught.exception.detail["error"], "does_not_match_this_recipe")
        self.assertEqual(enhancements.for_recipe(self.recipe_id), [])
