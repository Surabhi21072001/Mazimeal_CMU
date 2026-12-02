#!/usr/bin/env python3
"""The seams that decide which recipe the rules engine judges.

    python3 -m unittest tests.test_rewrite_rules -v

No database: both things under test are pure. What they guard is not.

The AI pipeline loads recipe_safe bioavailability and food_synergy rules only -
20 of the 54 active ones - so an approved rewrite leaves every inhibitor and
glycemic rule undecided, and our engine is the only thing that judges them. For
that judgement to be about the recipe somebody is cooking, the engine has to
read the approved rewrite's steps; and once it does, a rule can move from
not_satisfied to satisfied without any rule id changing, which is a thing the
suggestion cache cannot be allowed to miss.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "api"))

from app import cache  # noqa: E402
from app.supabase_repo import SupabaseRepo  # noqa: E402

PROMPT = "a prompt"
STEPS = [
    {"step_number": 1, "instruction": "Soak the chickpeas.", "duration_min": 5},
    {"step_number": 2, "instruction": "Add the garlic and pulse.", "is_key_step": True},
]


class WhichRecipeTheEngineReads(unittest.TestCase):
    def test_an_equal_length_rewrite_replaces_the_instructions(self):
        out = SupabaseRepo._as_rewritten(STEPS, ["Soak the chickpeas.", "Crush the garlic, rest it, then pulse."])
        self.assertEqual(out[1]["instruction"], "Crush the garlic, rest it, then pulse.")

    def test_everything_but_the_instruction_is_the_published_step(self):
        out = SupabaseRepo._as_rewritten(STEPS, ["one", "two"])
        self.assertEqual([s["step_number"] for s in out], [1, 2])
        self.assertEqual(out[0]["duration_min"], 5)
        self.assertIs(out[1]["is_key_step"], True)

    def test_the_published_steps_are_not_mutated(self):
        SupabaseRepo._as_rewritten(STEPS, ["one", "two"])
        self.assertEqual(STEPS[0]["instruction"], "Soak the chickpeas.")

    def test_a_rewrite_of_another_length_is_refused(self):
        # Position means different things on the two sides, so the recipe as
        # published is what the engine reads. Same rule as the cook screen's
        # alignSteps, deliberately: a cook and the engine must not be looking
        # at different recipes.
        for other in ([], ["only one"], ["one", "two", "three"]):
            with self.subTest(other=other):
                self.assertEqual(SupabaseRepo._as_rewritten(STEPS, other), STEPS)

    def test_no_rewrite_is_not_a_rewrite(self):
        self.assertEqual(SupabaseRepo._as_rewritten(STEPS, None), STEPS)
        self.assertEqual(SupabaseRepo._as_rewritten([], ["one"]), [])

    def test_a_non_string_line_is_not_text(self):
        # A malformed stored rewrite must not be able to blank a step.
        self.assertEqual(SupabaseRepo._as_rewritten(STEPS, ["one", None]), STEPS)


ENGINE_TEXT = "1. Soak the chickpeas.\n2. Add the garlic and pulse."


class WhatTheEvaluatorsRead(unittest.TestCase):
    """The instruction string is rewritten into, never reassembled.

    recipe_facts._load_instructions numbers every line. Rebuilding that format
    here would be a second place that has to agree with it forever, and getting
    it wrong would change the text the evaluators read for every recipe rather
    than for the few with a rewrite.
    """

    def test_the_rewrite_replaces_the_wording_and_keeps_the_formatting(self):
        out = SupabaseRepo._instructions_as_rewritten(
            ENGINE_TEXT, STEPS, ["Soak the chickpeas.", "Crush the garlic, rest it, then pulse."]
        )
        self.assertEqual(out, "1. Soak the chickpeas.\n2. Crush the garlic, rest it, then pulse.")

    def test_a_rewrite_of_another_length_changes_nothing(self):
        self.assertEqual(
            SupabaseRepo._instructions_as_rewritten(ENGINE_TEXT, STEPS, ["only one"]), ENGINE_TEXT
        )

    def test_no_rewrite_changes_nothing(self):
        for rewritten in (None, []):
            with self.subTest(rewritten=rewritten):
                self.assertEqual(
                    SupabaseRepo._instructions_as_rewritten(ENGINE_TEXT, STEPS, rewritten),
                    ENGINE_TEXT,
                )

    def test_a_step_whose_wording_is_not_unique_is_left_alone(self):
        twice = [
            {"step_number": 1, "instruction": "Stir."},
            {"step_number": 2, "instruction": "Stir."},
        ]
        text = "1. Stir.\n2. Stir."
        out = SupabaseRepo._instructions_as_rewritten(text, twice, ["Stir well.", "Stir."])
        self.assertEqual(out, text)

    def test_missing_engine_text_is_not_invented(self):
        self.assertIsNone(SupabaseRepo._instructions_as_rewritten(None, STEPS, ["a", "b"]))


class TheCacheFollowsTheVerdict(unittest.TestCase):
    def key(self, verdicts):
        return cache.key_for("falafel-001", ["BIO-002"], "template", "none", PROMPT, verdicts=verdicts)

    def test_a_rule_turning_satisfied_is_a_different_key(self):
        self.assertNotEqual(self.key(["BIO-002:not_satisfied"]), self.key(["BIO-002:satisfied"]))

    def test_the_same_verdicts_in_another_order_are_the_same_key(self):
        self.assertEqual(
            self.key(["BIO-002:satisfied", "GLY-002:advisory"]),
            self.key(["GLY-002:advisory", "BIO-002:satisfied"]),
        )

    def test_verdicts_are_optional_and_still_part_of_the_key(self):
        self.assertEqual(self.key(None), self.key([]))
        self.assertNotEqual(self.key(None), self.key(["BIO-002:satisfied"]))


if __name__ == "__main__":
    unittest.main()
