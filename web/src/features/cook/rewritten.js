// Whether this recipe's advice comes from the AI engine instead of our own
// rule matches.
//
// The two were computed independently and shown side by side, which let the
// page contradict itself: the rule engine reads `recipe_steps`, a rewrite is
// never written back to it, so falafel's panel still said "crush the garlic
// and let it rest" directly above an approved rewrite that already did.
// Where a rewrite is live it is the advice, and the rule-based suggestions
// come off the screen.
//
// A rewrite carrying no changes is not one. AdjustedRecipe renders nothing
// for it, so hiding the rule-based advice too would leave the page with no
// advice at all.
export function isRewritten(adjusted) {
  return Boolean(adjusted && (adjusted.change_log || []).length);
}
