#!/usr/bin/env python3
"""Which rule categories reach a cook, and which stay for a reviewer.

    python3 -m unittest tests.test_cook_scope -v

No database for the filter itself, which is pure. One test does read the
committed seed SQL, to check the convention the fixture fallback depends on:
rule ids carry their category as a prefix. If a rule ever breaks that, the
fallback would quietly misfile it, so this fails instead.
"""
from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "api"))

from app import cook_scope  # noqa: E402

RULES = [
    {"rule_id": "BIO-002", "rule_category": "bioavailability", "status": "satisfied"},
    {"rule_id": "SYN-012", "rule_category": "food_synergy", "status": "advisory"},
    {"rule_id": "GLY-002", "rule_category": "glycemic", "status": "not_satisfied"},
    {"rule_id": "GLY-011", "rule_category": "glycemic", "status": "advisory"},
    {"rule_id": "INH-006", "rule_category": "inhibitor", "status": "advisory"},
]


class WhatACookIsShown(unittest.TestCase):
    def test_glycemic_rules_come_off_by_default(self):
        kept = [rule["rule_id"] for rule in cook_scope.cook_facing(RULES)]
        self.assertEqual(kept, ["BIO-002", "SYN-012", "INH-006"])

    def test_the_inhibitor_rules_stay(self):
        # The one category the AI never loads, so dropping it would leave
        # nothing at all judging what a rewrite costs.
        self.assertTrue(cook_scope.is_cook_facing(
            {"rule_id": "INH-002", "rule_category": "inhibitor"}
        ))

    def test_a_rule_asking_for_a_change_is_not_spared(self):
        # GLY-002 is not_satisfied on most recipes. Hiding the category means
        # hiding that too - which is the decision, not an oversight.
        self.assertFalse(cook_scope.is_cook_facing(
            {"rule_id": "GLY-002", "rule_category": "glycemic", "status": "not_satisfied"}
        ))

    def test_the_category_can_be_read_from_the_rule_id_alone(self):
        # The committed fixtures predate the rule_category column.
        self.assertEqual(cook_scope.category_of({"rule_id": "GLY-014"}), "glycemic")
        self.assertEqual(cook_scope.category_of({"rule_id": "INH-003"}), "inhibitor")
        self.assertFalse(cook_scope.is_cook_facing({"rule_id": "GLY-014"}))

    def test_the_column_wins_over_the_prefix(self):
        odd = {"rule_id": "GLY-999", "rule_category": "inhibitor"}
        self.assertEqual(cook_scope.category_of(odd), "inhibitor")
        self.assertTrue(cook_scope.is_cook_facing(odd))

    def test_a_rule_of_no_known_category_is_shown(self):
        # Shown, not dropped: a rule a cook sees by mistake is a smaller fault
        # than one that disappears with no trace of why.
        self.assertTrue(cook_scope.is_cook_facing({"rule_id": "XYZ-001"}))
        self.assertTrue(cook_scope.is_cook_facing({}))
        self.assertIsNone(cook_scope.category_of({"rule_id": "XYZ-001"}))


class WhatTheRepositoryKeeps(unittest.TestCase):
    def test_the_payload_handed_to_a_cook_is_a_copy(self):
        data = {"recipe_id": "falafel-001", "matched_rules": RULES}
        out = cook_scope.for_cook(data)
        self.assertEqual(len(out["matched_rules"]), 3)
        self.assertEqual(len(data["matched_rules"]), 5, "the repository's own dict changed")
        self.assertIsNot(out, data)

    def test_a_recipe_with_nothing_to_hide_is_handed_back_unchanged(self):
        data = {"recipe_id": "x", "matched_rules": [RULES[0], RULES[4]]}
        self.assertIs(cook_scope.for_cook(data), data)

    def test_a_payload_with_no_rules_at_all_is_left_alone(self):
        data = {"recipe_id": "x"}
        self.assertIs(cook_scope.for_cook(data), data)
        self.assertIsNone(cook_scope.for_cook(None))


class WhatTheEnvironmentCanChange(unittest.TestCase):
    def setUp(self):
        self._was = os.environ.get("MAZI_COOK_HIDDEN_CATEGORIES")

    def tearDown(self):
        if self._was is None:
            os.environ.pop("MAZI_COOK_HIDDEN_CATEGORIES", None)
        else:
            os.environ["MAZI_COOK_HIDDEN_CATEGORIES"] = self._was

    def test_an_empty_setting_shows_every_category(self):
        os.environ["MAZI_COOK_HIDDEN_CATEGORIES"] = ""
        self.assertEqual(len(cook_scope.cook_facing(RULES)), 5)

    def test_more_than_one_category_can_be_hidden(self):
        os.environ["MAZI_COOK_HIDDEN_CATEGORIES"] = "glycemic, inhibitor"
        kept = [rule["rule_id"] for rule in cook_scope.cook_facing(RULES)]
        self.assertEqual(kept, ["BIO-002", "SYN-012"])

    def test_the_setting_is_read_per_call_so_a_restart_is_not_needed(self):
        os.environ["MAZI_COOK_HIDDEN_CATEGORIES"] = "bioavailability"
        self.assertFalse(cook_scope.is_cook_facing(RULES[0]))
        os.environ["MAZI_COOK_HIDDEN_CATEGORIES"] = "glycemic"
        self.assertTrue(cook_scope.is_cook_facing(RULES[0]))


class TheConventionTheFallbackRelies(unittest.TestCase):
    def test_every_seeded_rule_id_prefix_names_its_own_category(self):
        sql = (REPO / "schema/seed/business_rules.sql").read_text()
        pairs = re.findall(r"^VALUES \('([A-Z]+)-\d+',\s*'(?:[^']|'')*',\s*'([a-z_]+)'", sql, re.M)
        self.assertGreaterEqual(len(pairs), 54, "seed file did not parse")
        for prefix, category in pairs:
            self.assertEqual(
                cook_scope.PREFIXES.get(prefix), category,
                f"{prefix}-* is {category}, which the prefix table does not say",
            )
        self.assertEqual(
            sorted(set(category for _, category in pairs)), sorted(cook_scope.CATEGORIES)
        )


if __name__ == "__main__":
    unittest.main()
