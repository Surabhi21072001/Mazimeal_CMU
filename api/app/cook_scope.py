"""Which rule categories reach a cook.

The engine evaluates every rule that matches. What a cook is shown is a
narrower thing, and the difference is a product decision rather than a
technical one.

The agreement with the client scores a recipe on its bioavailability and
synergy rules: those are the two columns in Jessica's answer key, and they are
the only categories the AI optimizer selects from. Glycemic rules are a
different job - portion and blood-sugar management belong to planning a day's
meals, not to rewriting one recipe - and on our own data they are also the
loudest thing on the screen: GLY-002 alone asked for a change on 18 of 24
recipes, always the same change, which is noise wearing the clothes of advice.
So they come off the cook's screen. The engine still evaluates them on every
request, and GET /api/recipes/{id}?all=true serves what it decided, so a
decision about what to show has not become a decision to stop measuring. No
screen reads that flag today: the rules themselves stay on the admin rules
screen, and their per-recipe verdicts are a thing to check by hand.

Inhibitor rules stay. They are the one category the AI never loads, and their
job is to catch what a rewrite might cost - which is a constraint on the
result, not advice to the person cooking.

Set MAZI_COOK_HIDDEN_CATEGORIES to change the list without a deploy; empty
shows everything.
"""
from __future__ import annotations

import os

# The four categories in business_rules.rule_category.
CATEGORIES = ("bioavailability", "food_synergy", "glycemic", "inhibitor")

# Rule ids carry their category as a prefix, one to one in both directions
# across all 54 active rules. Only used for a payload that has no
# rule_category - the committed fixtures, which predate the column. Anything
# whose category cannot be established is shown, because a rule a cook sees by
# mistake is a smaller fault than one that vanishes without a trace.
PREFIXES = {
    "BIO": "bioavailability",
    "SYN": "food_synergy",
    "GLY": "glycemic",
    "INH": "inhibitor",
}


def _configured() -> frozenset[str]:
    raw = os.environ.get("MAZI_COOK_HIDDEN_CATEGORIES", "glycemic")
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def category_of(rule: dict) -> str | None:
    """The rule's category, from the column or from its id."""
    category = rule.get("rule_category")
    if category:
        return str(category)
    prefix = str(rule.get("rule_id") or "").split("-")[0].upper()
    return PREFIXES.get(prefix)


def is_cook_facing(rule: dict) -> bool:
    return category_of(rule) not in _configured()


def cook_facing(rules):
    return [rule for rule in (rules or []) if is_cook_facing(rule)]


def for_cook(data: dict) -> dict:
    """The recipe payload a cook's screen is built from.

    A shallow copy: the repository's own dict is left alone, so the reviewer
    endpoints that share it keep every rule the engine found.
    """
    if not data:
        return data
    rules = data.get("matched_rules")
    if rules is None:
        return data
    kept = cook_facing(rules)
    if len(kept) == len(rules):
        return data
    return {**data, "matched_rules": kept}
