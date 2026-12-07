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

from app import enhancement_runs, enhancements  # noqa: E402

MIGRATION = (REPO / "schema" / "migrations" / "015_recipe_enhancements.sql").read_text()
MIGRATION_016 = (REPO / "schema" / "migrations" / "016_enhancement_partial_approval.sql").read_text()
MIGRATION_017 = (REPO / "schema" / "migrations" / "017_enhancement_supersede.sql").read_text()
MIGRATION_018 = (REPO / "schema" / "migrations" / "018_enhancement_withdrawal.sql").read_text()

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


class PartialApprovalMigration(unittest.TestCase):
    def test_it_only_adds(self):
        self.assertIn("ADD COLUMN IF NOT EXISTS", MIGRATION_016)
        for forbidden in ("DROP COLUMN", "DROP TABLE", "DELETE FROM", "TRUNCATE"):
            self.assertNotIn(forbidden, MIGRATION_016)

    def test_an_approval_carries_the_recipe_it_approved(self):
        """Otherwise an applied row could have nothing for a cook to read.

        coalesce, not a bare comparison: outcome is NULL while a rewrite is
        undecided, (NULL = 'applied') is NULL, and a CHECK that evaluates to
        NULL passes - so the obvious form admitted an undecided row carrying an
        approved recipe."""
        self.assertIn(
            "(coalesce(outcome, '') = 'applied') = (applied_content IS NOT NULL)", MIGRATION_016
        )

    def test_the_same_null_safe_shape_check(self):
        self.assertIn("coalesce(jsonb_typeof(applied_content -> 'steps'), '') = 'array'", MIGRATION_016)

    def test_an_approval_of_nothing_is_refused(self):
        self.assertIn("ck_re_applied_changes", MIGRATION_016)


# --------------------------------------------- approving some of the changes


class SupersedeMigration(unittest.TestCase):
    def test_it_only_adds(self):
        self.assertIn("ADD COLUMN IF NOT EXISTS", MIGRATION_017)
        for forbidden in ("DROP TABLE", "DELETE FROM", "TRUNCATE", "DROP COLUMN"):
            self.assertNotIn(forbidden, MIGRATION_017)

    def test_it_replaces_the_applied_index_rather_than_leaving_two(self):
        # Dropping it first is the point: the 015 index has no superseded_at
        # clause, so leaving it in place would still refuse every replacement.
        self.assertIn("DROP INDEX IF EXISTS public.uq_re_applied_per_recipe", MIGRATION_017)
        self.assertIn(
            "WHERE outcome = 'applied' AND superseded_at IS NULL", MIGRATION_017
        )

    def test_one_rewrite_waits_per_recipe(self):
        self.assertIn("uq_re_pending_per_recipe", MIGRATION_017)

    def test_being_superseded_is_null_safe(self):
        # The same trap 015 and 016 both fell into: outcome is NULL while a
        # rewrite is undecided, and a CHECK evaluating to NULL passes - so an
        # undecided row could be marked superseded.
        self.assertIn("coalesce(outcome, '') = 'applied'", MIGRATION_017)

    def test_a_rewrite_cannot_supersede_itself(self):
        self.assertIn("superseded_by <> enhancement_id", MIGRATION_017)

    def test_the_two_columns_travel_together(self):
        self.assertIn("(superseded_at IS NULL) = (superseded_by IS NULL)", MIGRATION_017)


class WithdrawalMigration(unittest.TestCase):
    def test_it_only_adds(self):
        self.assertIn("ADD COLUMN IF NOT EXISTS", MIGRATION_018)
        for forbidden in ("DROP TABLE", "DELETE FROM", "TRUNCATE", "DROP COLUMN"):
            self.assertNotIn(forbidden, MIGRATION_018)

    def test_the_live_rewrite_is_neither_replaced_nor_withdrawn(self):
        self.assertIn("DROP INDEX IF EXISTS public.uq_re_applied_per_recipe", MIGRATION_018)
        self.assertIn(
            "WHERE outcome = 'applied' AND superseded_at IS NULL AND withdrawn_at IS NULL",
            MIGRATION_018,
        )

    def test_a_withdrawal_names_somebody(self):
        # Not just NOT NULL: a withdrawal credited to an empty string is the
        # thing the column exists to prevent.
        self.assertIn("nullif(btrim(withdrawn_by), '') IS NULL", MIGRATION_018)

    def test_only_an_approved_rewrite_can_be_withdrawn_null_safely(self):
        self.assertIn("coalesce(outcome, '') = 'applied'", MIGRATION_018)

    def test_a_rewrite_leaves_the_screen_for_one_reason(self):
        self.assertIn("withdrawn_at IS NULL OR superseded_at IS NULL", MIGRATION_018)


class Subset(unittest.TestCase):
    """The pipeline's first real run proposed four changes to one recipe and one
    of them needed refusing, so these cover rebuilding the recipe from a subset."""

    SOURCE = {"ingredients": list(ORIGINAL_INGREDIENTS), "steps": list(ORIGINAL_STEPS)}
    LOG = [
        {"rule_ids": ["BIO-002"], "text_before": "Peel and roughly chop the garlic.",
         "text_after": "Crush the garlic and let it rest 10 minutes."},
        {"rule_ids": ["SYN-001"], "text_before": "", "text_after": "1 tbsp lemon juice"},
        {"rule_ids": ["BIO-010"], "text_before": "Fry in batches for 2-3 minutes.",
         "text_after": "Fry in batches for 2-3 minutes; rest the batter 30 minutes first."},
    ]
    UPLOADED = {
        "title": "Falafel",
        "ingredients": ORIGINAL_INGREDIENTS + ["1 tbsp lemon juice", "breadcrumbs"],
        "steps": ["Crush the garlic and let it rest 10 minutes.",
                  "Fry in batches for 2-3 minutes; rest the batter 30 minutes first."],
    }

    def build(self, accepted):
        return enhancements.build_applied(self.SOURCE, self.UPLOADED, self.LOG, accepted)

    def test_all_of_them(self):
        content, problems = self.build([0, 1, 2])
        self.assertEqual(problems, [])
        self.assertIn("Crush the garlic and let it rest 10 minutes.", content["steps"])
        self.assertIn("1 tbsp lemon juice", content["ingredients"])

    def test_an_addition_joins_the_list_the_model_put_it_in(self):
        content, _ = self.build([1])
        self.assertIn("1 tbsp lemon juice", content["ingredients"])
        self.assertNotIn("1 tbsp lemon juice", content["steps"])

    def test_refusing_one_change_keeps_the_others(self):
        content, problems = self.build([0, 1])
        self.assertEqual(problems, [])
        self.assertIn("Crush the garlic and let it rest 10 minutes.", content["steps"])
        self.assertIn("1 tbsp lemon juice", content["ingredients"])
        # the refused one is not applied, and the line it would have edited stands
        self.assertIn("Fry in batches for 2-3 minutes.", content["steps"])

    def test_a_line_added_with_no_rule_behind_it_is_offered_not_dropped(self):
        """A model that adds an ingredient usually has a reason, and the one real
        case was right: the recipe's step 3 used breadcrumbs its ingredient list
        never had. So it is the reviewer's to keep, not a rule's to drop."""
        extras = enhancements.unattached_additions(self.SOURCE, self.UPLOADED, self.LOG)
        self.assertEqual([e["text"] for e in extras], ["breadcrumbs"])
        self.assertEqual(extras[0]["field"], "ingredients")

    def test_an_addition_a_change_wrote_is_not_offered_as_an_extra(self):
        extras = enhancements.unattached_additions(self.SOURCE, self.UPLOADED, self.LOG)
        self.assertNotIn("1 tbsp lemon juice", [e["text"] for e in extras])

    def test_a_word_inside_a_rewritten_step_does_not_explain_an_ingredient_line(self):
        """Containment is not enough. "breadcrumbs" also appears inside a
        rewritten step, and reading that as an explanation would hide the one
        case worth seeing."""
        log = self.LOG + [{"rule_ids": ["Z"], "text_before": "Fry it.",
                           "text_after": "Add breadcrumbs and fry it."}]
        extras = enhancements.unattached_additions(self.SOURCE, self.UPLOADED, log)
        self.assertIn("breadcrumbs", [e["text"] for e in extras])

    def test_keeping_an_extra_puts_it_in_the_applied_recipe(self):
        content, problems = enhancements.build_applied(
            self.SOURCE, self.UPLOADED, self.LOG, [0, 1, 2], [0])
        self.assertEqual(problems, [])
        self.assertIn("breadcrumbs", content["ingredients"])

    def test_dropping_an_extra_leaves_it_out(self):
        content, problems = enhancements.build_applied(
            self.SOURCE, self.UPLOADED, self.LOG, [0, 1, 2], [])
        self.assertEqual(problems, [])
        self.assertNotIn("breadcrumbs", content["ingredients"])

    def test_extras_default_to_kept(self):
        """None means all of them, the same as for changes."""
        self.assertEqual(enhancements.read_positions(1, None, "addition", allow_empty=True), [0])

    def test_keeping_no_extras_is_allowed_but_accepting_no_changes_is_not(self):
        self.assertEqual(enhancements.read_positions(2, [], "addition", allow_empty=True), [])
        with self.assertRaises(HTTPException):
            enhancements.read_positions(2, [], "change", allow_empty=False)

    def test_an_extra_that_does_not_exist_is_refused(self):
        with self.assertRaises(HTTPException) as caught:
            enhancements.read_positions(1, [0, 4], "addition", allow_empty=True)
        self.assertEqual(caught.exception.detail["unknown"], [4])

    def test_a_removal_drops_the_line(self):
        content, problems = enhancements.build_applied(
            self.SOURCE, self.UPLOADED,
            [{"rule_ids": ["X"], "text_before": "1 unit chickpeas", "text_after": ""}], [0])
        self.assertEqual(problems, [])
        self.assertNotIn("1 unit chickpeas", content["ingredients"])

    def test_a_change_whose_text_is_gone_is_refused_not_skipped(self):
        """Two changes editing one line: the second cannot be placed, and a
        partial approval that silently dropped it would say the reviewer
        approved something they did not see."""
        log = [
            {"rule_ids": ["A"], "text_before": "1 unit chickpeas", "text_after": "1 unit cooked chickpeas"},
            {"rule_ids": ["B"], "text_before": "1 unit chickpeas", "text_after": "2 unit chickpeas"},
        ]
        _content, problems = enhancements.build_applied(self.SOURCE, self.UPLOADED, log, [0, 1])
        self.assertTrue(any("no longer in the recipe" in p for p in problems), problems)

    def test_substitution_ignores_how_a_line_is_spaced(self):
        content, problems = enhancements.build_applied(
            {"ingredients": ["2   unit    garlic"], "steps": ["Fry it."]}, self.UPLOADED,
            [{"rule_ids": ["X"], "text_before": "2 unit garlic", "text_after": "2 unit crushed garlic"}], [0])
        self.assertEqual(problems, [])
        self.assertEqual(content["ingredients"], ["2 unit crushed garlic"])

    def test_none_means_every_change(self):
        self.assertEqual(enhancements.read_accepted(self.LOG, None), [0, 1, 2])

    def test_accepting_nothing_is_a_rejection_not_an_approval(self):
        with self.assertRaises(HTTPException) as caught:
            enhancements.read_accepted(self.LOG, [])
        self.assertEqual(caught.exception.detail["error"], "nothing_accepted")

    def test_a_change_that_does_not_exist_is_refused(self):
        with self.assertRaises(HTTPException) as caught:
            enhancements.read_accepted(self.LOG, [0, 7])
        self.assertEqual(caught.exception.detail["unknown"], [7])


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


class AmountsAndTimings(unittest.TestCase):
    """The pipeline forbids the Chef from changing an amount or a timing, and
    nothing in the pipeline enforces it. The upload reports it instead of
    refusing it: the rest of the rewrite is still worth a reviewer's eyes.

    The real case is from the pipeline's own documented Gallo Pinto run, where
    the Chef turned "saute for about 5 minutes" into "about 2 minutes".
    """

    def swap(self, before, after):
        steps = [after if line == before else line for line in ORIGINAL_STEPS]
        if before not in ORIGINAL_STEPS:
            steps = ORIGINAL_STEPS + [after]
        return check(a_file(
            ingredients=ORIGINAL_INGREDIENTS,
            steps=steps,
            change_log=[{"rule_ids": ["BIO-002"], "text_before": before, "text_after": after}],
        ))

    def test_a_dropped_timing_is_reported(self):
        checks, problems = self.swap(
            "Fry in batches for 2-3 minutes.",
            "Crush the garlic, rest it 10 minutes, then fry in batches for 2 minutes.",
        )
        self.assertEqual(problems, [])  # reported, not refused
        self.assertEqual(len(checks["numbers_changed"]), 1)
        self.assertEqual(checks["numbers_changed"][0]["numbers_lost"], ["3"])
        self.assertEqual(checks["numbers_changed"][0]["rule_ids"], ["BIO-002"])

    def test_a_timing_the_rule_adds_is_not_a_loss(self):
        """BIO-002 puts "about 10 minutes" into a step that had no timing. That
        is the rule doing its job, not the Chef inventing one."""
        checks, problems = self.swap(
            "Peel and roughly chop the garlic.",
            "Crush the garlic and let it rest for about 10 minutes.",
        )
        self.assertEqual(problems, [])
        self.assertEqual(checks["numbers_changed"], [])

    def test_a_kept_timing_is_not_reported(self):
        checks, _problems = self.swap(
            "Fry in batches for 2-3 minutes.",
            "Fry in batches for 2-3 minutes in a modest amount of olive oil.",
        )
        self.assertEqual(checks["numbers_changed"], [])

    def test_a_renumbered_step_is_not_a_changed_amount(self):
        """normalize() strips the leading marker, because a step number is not
        an amount and a rewrite that inserts a step renumbers everything after."""
        checks, _problems = self.swap("2. Fry in batches for 2-3 minutes.",
                                      "4. Fry in batches for 2-3 minutes.")
        self.assertEqual(checks["numbers_changed"], [])

    def test_an_added_line_carries_no_amount_to_lose(self):
        checks, problems = check(a_file())
        self.assertEqual(problems, [])
        self.assertEqual(checks["numbers_changed"], [])

    def test_the_same_number_twice_is_counted_twice(self):
        """A line that said it twice and now says it once has lost one."""
        checks, _problems = self.swap(
            "Fry in batches for 2-3 minutes.",
            "Fry for 2 minutes, turn, and fry for 2 more.",
        )
        self.assertEqual(checks["numbers_changed"][0]["numbers_lost"], ["3"])

    def test_both_lines_are_recorded_so_a_reviewer_compares_them(self):
        checks, _problems = self.swap(
            "Fry in batches for 2-3 minutes.",
            "Fry in batches for 2 minutes.",
        )
        change = checks["numbers_changed"][0]
        self.assertEqual(change["text_before"], "Fry in batches for 2-3 minutes.")
        self.assertEqual(change["text_after"], "Fry in batches for 2 minutes.")


# ------------------------------------------------------------ running it here
#
# The model calls themselves are not exercised: they cost about 25k tokens of a
# shared daily budget per run. What is covered is every refusal and every state
# a reviewer can see, all of which are reached without a model.


class Runs(unittest.TestCase):
    def setUp(self):
        self.key = os.environ.pop(enhancement_runs.KEY_ENV, None)
        enhancement_runs._runs.clear()

    def tearDown(self):
        enhancement_runs._runs.clear()
        if self.key is not None:
            os.environ[enhancement_runs.KEY_ENV] = self.key

    def test_the_unattended_options_are_off(self):
        """A batch is a press nobody watches, and the first real rewrite
        contained a change a reviewer had to refuse. Both stay off until that
        is no longer true, and the reason travels with the flag."""
        ability = enhancement_runs.capability()
        self.assertFalse(ability["batch_enabled"])
        self.assertFalse(ability["skip_review_enabled"])
        self.assertIn("refuse", ability["parked_reason"])

    def test_no_key_means_no_run_but_the_rest_still_works(self):
        ability = enhancement_runs.capability()
        self.assertFalse(ability["can_run"])
        self.assertFalse(ability["model_key_configured"])
        with self.assertRaises(HTTPException) as caught:
            enhancement_runs.start("falafel-001", "kevin@example.com")
        self.assertEqual(caught.exception.status_code, 503)
        self.assertIn(caught.exception.detail["error"], ("no_model_key", "pipeline_not_installed"))

    def test_a_press_with_no_caller_on_the_token_is_refused(self):
        with self.assertRaises(HTTPException) as caught:
            enhancement_runs.start("falafel-001", "")
        self.assertEqual(caught.exception.detail["error"], "no_caller_on_token")

    def test_an_unknown_run_says_why_it_cannot_be_found(self):
        with self.assertRaises(HTTPException) as caught:
            enhancement_runs.status("nope")
        self.assertEqual(caught.exception.status_code, 404)
        self.assertIn("restart", caught.exception.detail["hint"])

    def test_one_run_at_a_time(self):
        """A tenth of a CPU and a shared token budget: two runs would race
        through the day's allowance twice as fast."""
        enhancement_runs._runs["a"] = {
            "run_id": "a", "recipe_id": "falafel-001", "status": "running",
            "stage": "x", "stage_number": 2, "stages": list(enhancement_runs.STAGES),
            "requested_by": "k@x.com", "started_at": 0, "finished_at": None,
            "enhancement_id": None, "error": None, "problems": [],
        }
        self.assertEqual(enhancement_runs._busy_recipe(), "falafel-001")
        os.environ[enhancement_runs.KEY_ENV] = "test-only"
        try:
            with self.assertRaises(HTTPException) as caught:
                enhancement_runs.start("souvlaki-002", "kevin@example.com")
            # Either refusal is correct here: the pipeline package is not part
            # of this repository, so its absence is reported before the clash.
            self.assertIn(
                caught.exception.detail["error"], ("already_running", "pipeline_not_installed")
            )
        finally:
            os.environ.pop(enhancement_runs.KEY_ENV, None)

    def test_a_run_that_proposed_nothing_is_told_apart_from_a_breakage(self):
        """The model finding nothing to change is an answer, not a failure.

        It still cannot be stored - a rewrite identical to the recipe is not a
        rewrite - so the status stays failed and the polling stops. What it
        gets is its own error key, so the screen can show it as an outcome
        rather than in the colour it uses for a rate limit or a bad file.
        """
        self.assertEqual(enhancement_runs.NO_CHANGES_PROPOSED, "no_changes_proposed")
        # The two modules must agree on which refusal this is without either of
        # them matching prose of its own.
        self.assertIn("change_log: empty", enhancements.NO_CHANGES)
        with self.assertRaises(HTTPException) as caught:
            enhancements.read_shape({
                "recipe": {"title": "x", "ingredients": ["1 unit garlic"], "steps": ["Chop it."]},
                "change_log": [],
            })
        self.assertEqual(caught.exception.detail["problems"], [enhancements.NO_CHANGES])

    def test_the_stages_are_the_pipelines_own(self):
        """Driven one at a time through its public methods, so the progress a
        reviewer watches is where the work is rather than a timer pretending."""
        self.assertEqual(len(enhancement_runs.STAGES), 5)
        self.assertIn("bioavailability", enhancement_runs.STAGES[1])
        self.assertIn("synergy", enhancement_runs.STAGES[2])
        self.assertIn("rewriting", enhancement_runs.STAGES[3])

    def test_the_repository_root_is_on_the_path(self):
        """The pipeline sits beside api/, and the server starts with
        `uvicorn --app-dir api`, which puts api/ on the path and not the root.
        Without this the import fails and reads as "not installed" while the
        package is sitting right there - and an env var that has to be right
        for an import to work is one somebody will forget."""
        root = enhancement_runs._REPO_ROOT
        self.assertTrue((root / "pipeline").is_dir(), f"{root} should contain pipeline/")
        self.assertTrue((root / "api" / "app").is_dir(), f"{root} should contain api/app/")
        self.assertIn(str(root), sys.path)

    def test_a_missing_pipeline_is_reported_not_raised_at_import(self):
        """The package lives outside this app with its own requirements, so a
        deployment without it must still serve every other endpoint."""
        ability = enhancement_runs.capability()
        self.assertIn("pipeline_installed", ability)
        self.assertIn("pipeline_error", ability)


# --------------------------------------------------------- behaviour, with a db


@unittest.skipIf(not DSN, "set MAZIMEAL_TEST_DSN to a disposable local database to run these")
@unittest.skipIf(psycopg is None, "psycopg is not installed")
class Behaviour(unittest.TestCase):
    recipe_id: str

    def setUp(self):
        self.recipe_id = str(uuid.uuid4())
        self.connection = psycopg.connect(DSN)
        # meal_category is NOT NULL on the real table, so it goes in here:
        # without it every test in this class fails on the insert rather than
        # on what it is testing, and they all silently skip when no DSN is set.
        self.connection.execute(
            "INSERT INTO recipes (recipe_id, recipe_name, meal_category) VALUES (%s, %s, %s)",
            (self.recipe_id, "Enhancement test recipe", "Dinner"),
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

    def test_only_one_rewrite_of_a_recipe_reaches_a_cook(self):
        """Two approvals are allowed; two live approved rewrites are not.

        This used to be a refusal, and the refusal was a dead end: decide()
        writes only a row whose outcome IS NULL, so the 409's advice to reject
        the approved one first could not be followed. 017 made the first one
        step aside instead.
        """
        first = self.upload()
        enhancements.decide(first["enhancement_id"], "applied", reviewer="jess@example.com")
        second = self.upload(a_file(ingredients=ORIGINAL_INGREDIENTS + ["2 tbsp lemon juice"],
                                    change_log=[{"rule_ids": ["SYN-001"], "text_before": "",
                                                 "text_after": "2 tbsp lemon juice"}]))
        enhancements.decide(second["enhancement_id"], "applied", reviewer="jess@example.com")

        approved = [
            r for r in enhancements.for_recipe(self.recipe_id)
            if r["review"]["outcome"] == "applied"
        ]
        self.assertEqual(len(approved), 2, "both approvals are on record")
        live = [r for r in approved if r["superseded"] is None]
        self.assertEqual(len(live), 1, "only one of them reaches a cook")
        self.assertEqual(live[0]["enhancement_id"], second["enhancement_id"])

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

    def test_a_partial_approval_records_what_was_accepted(self):
        record = self.upload(a_file(change_log=[
            {"rule_ids": ["SYN-001"], "text_before": "", "text_after": "1 tbsp lemon juice"},
            {"rule_ids": ["BIO-002"], "text_before": "Peel and roughly chop the garlic.",
             "text_after": "Crush the garlic and let it rest 10 minutes."},
        ], steps=["Crush the garlic and let it rest 10 minutes.", ORIGINAL_STEPS[1]]))
        decided = enhancements.decide(
            record["enhancement_id"], "applied", reviewer="jess@example.com", accepted=[0])
        self.assertEqual(decided["applied_rule_ids"], ["SYN-001"])
        self.assertEqual(len(decided["applied_changes"]), 1)
        self.assertIn("1 tbsp lemon juice", decided["applied"]["ingredients"])
        # the refused change is not applied, and the proposal still records it
        self.assertIn("Peel and roughly chop the garlic.", decided["applied"]["steps"])
        self.assertEqual(len(decided["change_log"]), 2)

    def test_an_unattached_addition_can_be_kept_or_dropped(self):
        payload = a_file(
            ingredients=ORIGINAL_INGREDIENTS + ["1 tbsp lemon juice", "breadcrumbs"])
        record = self.upload(payload)
        self.assertEqual([e["text"] for e in record["unattached"]], ["breadcrumbs"])
        decided = enhancements.decide(
            record["enhancement_id"], "applied", reviewer="jess@example.com", extras=[])
        self.assertNotIn("breadcrumbs", decided["applied"]["ingredients"])

        other = self.upload(payload := a_file(
            ingredients=ORIGINAL_INGREDIENTS + ["2 tbsp lemon juice", "breadcrumbs"],
            change_log=[{"rule_ids": ["SYN-001"], "text_before": "", "text_after": "2 tbsp lemon juice"}]))
        kept = enhancements.decide(
            other["enhancement_id"], "rejected", reviewer="jess@example.com")
        self.assertIsNone(kept["applied"])

    def test_approving_everything_keeps_the_unattached_additions(self):
        record = self.upload(a_file(
            ingredients=ORIGINAL_INGREDIENTS + ["1 tbsp lemon juice", "breadcrumbs"]))
        decided = enhancements.decide(record["enhancement_id"], "applied", reviewer="jess@example.com")
        self.assertIn("breadcrumbs", decided["applied"]["ingredients"])

    def test_a_rejection_stores_no_applied_recipe(self):
        record = self.upload()
        decided = enhancements.decide(record["enhancement_id"], "rejected", reviewer="jess@example.com")
        self.assertIsNone(decided["applied"])

    def test_what_a_cook_reads_is_the_approved_recipe_and_carries_no_emails(self):
        record = self.upload()
        enhancements.decide(record["enhancement_id"], "applied", reviewer="jess@example.com")
        public = enhancements.applied_for(self.recipe_id)
        self.assertIn("1 tbsp lemon juice", public["recipe"]["ingredients"])
        blob = json.dumps(public)
        for secret in ("kevin@example.com", "jess@example.com", "uploaded_by", "reviewer", "stage_reports"):
            self.assertNotIn(secret, blob, f"{secret} must not reach an endpoint that needs no account")

    def test_approving_no_changes_is_refused(self):
        record = self.upload()
        with self.assertRaises(HTTPException) as caught:
            enhancements.decide(record["enhancement_id"], "applied", reviewer="jess@example.com", accepted=[])
        self.assertEqual(caught.exception.detail["error"], "nothing_accepted")

    # ------------------------------------------- one waiting, and replacement

    def test_a_second_rewrite_cannot_wait_beside_the_first(self):
        self.upload()
        with self.assertRaises(HTTPException) as caught:
            self.upload()
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.detail["error"], "already_waiting_for_review")

    def test_deciding_the_waiting_one_clears_the_way(self):
        first = self.upload()
        enhancements.decide(first["enhancement_id"], "rejected", reviewer="kevin@example.com")
        second = self.upload()
        self.assertIsNone(second["review"]["outcome"])

    def test_approving_a_second_rewrite_replaces_the_first(self):
        first = self.upload()
        enhancements.decide(first["enhancement_id"], "applied", reviewer="kevin@example.com")
        second = self.upload()
        decided = enhancements.decide(second["enhancement_id"], "applied", reviewer="jess@example.com")

        self.assertEqual(decided["replaced"], [first["enhancement_id"]])
        # One rewrite reaches a cook, and it is the new one.
        live = enhancements.applied_for(self.recipe_id)
        self.assertEqual(live["enhancement_id"], second["enhancement_id"])

    def test_a_replaced_rewrite_keeps_the_decision_somebody_made(self):
        first = self.upload()
        enhancements.decide(first["enhancement_id"], "applied", reviewer="kevin@example.com")
        second = self.upload()
        enhancements.decide(second["enhancement_id"], "applied", reviewer="jess@example.com")

        old = next(
            r for r in enhancements.for_recipe(self.recipe_id)
            if r["enhancement_id"] == first["enhancement_id"]
        )
        # It was approved, by that person, on that day. A later approval does
        # not make any of that untrue - it only stops a cook reading it.
        self.assertEqual(old["review"]["outcome"], "applied")
        self.assertEqual(old["review"]["reviewer"], "kevin@example.com")
        self.assertIsNotNone(old["review"]["decided_at"])
        self.assertIsNotNone(old["superseded"])
        self.assertEqual(old["superseded"]["by"], second["enhancement_id"])

    def test_a_rejection_replaces_nothing(self):
        first = self.upload()
        enhancements.decide(first["enhancement_id"], "applied", reviewer="kevin@example.com")
        second = self.upload()
        decided = enhancements.decide(second["enhancement_id"], "rejected", reviewer="jess@example.com")

        self.assertEqual(decided["replaced"], [])
        live = enhancements.applied_for(self.recipe_id)
        self.assertEqual(live["enhancement_id"], first["enhancement_id"])

    def test_a_decision_is_still_written_once(self):
        record = self.upload()
        enhancements.decide(record["enhancement_id"], "applied", reviewer="kevin@example.com")
        with self.assertRaises(HTTPException) as caught:
            enhancements.decide(record["enhancement_id"], "rejected", reviewer="jess@example.com")
        self.assertEqual(caught.exception.detail["error"], "already_decided_or_unknown")

    # --------------------------------------------------------- withdrawal

    def test_withdrawing_takes_it_off_the_cook_screen(self):
        record = self.upload()
        enhancements.decide(record["enhancement_id"], "applied", reviewer="kevin@example.com")
        self.assertIsNotNone(enhancements.applied_for(self.recipe_id))

        enhancements.withdraw(record["enhancement_id"], reviewer="jess@example.com")
        self.assertIsNone(enhancements.applied_for(self.recipe_id),
                          "a withdrawn rewrite must not reach a cook")

    def test_a_withdrawn_rewrite_keeps_the_approval_somebody_gave(self):
        record = self.upload()
        enhancements.decide(record["enhancement_id"], "applied", reviewer="kevin@example.com")
        after = enhancements.withdraw(record["enhancement_id"], reviewer="jess@example.com")

        self.assertEqual(after["review"]["outcome"], "applied")
        self.assertEqual(after["review"]["reviewer"], "kevin@example.com")
        self.assertIsNotNone(after["review"]["decided_at"])
        self.assertEqual(after["withdrawn"]["by"], "jess@example.com")
        self.assertIsNone(after["superseded"])

    def test_a_withdrawal_note_is_added_to_the_reviewers_own(self):
        record = self.upload()
        enhancements.decide(record["enhancement_id"], "applied",
                            reviewer="kevin@example.com", note="Looks right.")
        after = enhancements.withdraw(record["enhancement_id"], reviewer="jess@example.com",
                                      note="The 30 minute rest is invented.")
        # Two different sentences by two different people. The second must not
        # erase the first.
        self.assertIn("Looks right.", after["review"]["note"])
        self.assertIn("The 30 minute rest is invented.", after["review"]["note"])

    def test_withdrawing_frees_the_recipe_for_a_new_approval(self):
        first = self.upload()
        enhancements.decide(first["enhancement_id"], "applied", reviewer="kevin@example.com")
        enhancements.withdraw(first["enhancement_id"], reviewer="kevin@example.com")

        second = self.upload()
        decided = enhancements.decide(second["enhancement_id"], "applied", reviewer="kevin@example.com")
        # Nothing was superseded: the first one had already left of its own accord.
        self.assertEqual(decided["replaced"], [])
        self.assertEqual(enhancements.applied_for(self.recipe_id)["enhancement_id"],
                         second["enhancement_id"])

    def test_an_undecided_rewrite_cannot_be_withdrawn(self):
        record = self.upload()
        with self.assertRaises(HTTPException) as caught:
            enhancements.withdraw(record["enhancement_id"], reviewer="jess@example.com")
        self.assertEqual(caught.exception.detail["error"], "not_a_live_approved_rewrite")

    def test_a_rejected_rewrite_cannot_be_withdrawn(self):
        record = self.upload()
        enhancements.decide(record["enhancement_id"], "rejected", reviewer="kevin@example.com")
        with self.assertRaises(HTTPException) as caught:
            enhancements.withdraw(record["enhancement_id"], reviewer="jess@example.com")
        self.assertEqual(caught.exception.detail["error"], "not_a_live_approved_rewrite")

    def test_withdrawing_twice_is_refused(self):
        record = self.upload()
        enhancements.decide(record["enhancement_id"], "applied", reviewer="kevin@example.com")
        enhancements.withdraw(record["enhancement_id"], reviewer="jess@example.com")
        with self.assertRaises(HTTPException) as caught:
            enhancements.withdraw(record["enhancement_id"], reviewer="jess@example.com")
        self.assertEqual(caught.exception.detail["error"], "not_a_live_approved_rewrite")

    def test_a_superseded_rewrite_cannot_be_withdrawn(self):
        first = self.upload()
        enhancements.decide(first["enhancement_id"], "applied", reviewer="kevin@example.com")
        second = self.upload()
        enhancements.decide(second["enhancement_id"], "applied", reviewer="kevin@example.com")
        # It is already off the screen, and a row must not record both reasons.
        with self.assertRaises(HTTPException) as caught:
            enhancements.withdraw(first["enhancement_id"], reviewer="jess@example.com")
        self.assertEqual(caught.exception.detail["error"], "not_a_live_approved_rewrite")

    def test_a_withdrawal_with_no_reviewer_on_the_token_is_refused(self):
        record = self.upload()
        enhancements.decide(record["enhancement_id"], "applied", reviewer="kevin@example.com")
        with self.assertRaises(HTTPException) as caught:
            enhancements.withdraw(record["enhancement_id"], reviewer="")
        self.assertEqual(caught.exception.detail["error"], "no_reviewer_on_token")

    def test_a_file_that_does_not_match_is_never_stored(self):
        with self.assertRaises(HTTPException) as caught:
            self.upload(a_file(ingredients=["1 tbsp lemon juice"]))
        self.assertEqual(caught.exception.detail["error"], "does_not_match_this_recipe")
        self.assertEqual(enhancements.for_recipe(self.recipe_id), [])
