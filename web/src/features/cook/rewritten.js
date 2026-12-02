// Whether an approved AI rewrite of this recipe is live.
//
// It does not mean our own rule matches come off the screen. They did for one
// commit, to stop the page contradicting itself - the panel asked for a change
// the approved rewrite had already made - and that was the wrong side to
// silence. The AI pipeline only loads recipe_safe bioavailability and
// food_synergy rules, 20 of the 54 active ones, so a rewrite leaves every
// inhibitor and glycemic rule undecided and the engine is the only thing that
// judges them. The contradiction was that the engine was reading the published
// steps; it now reads the approved rewrite, and retracts what the rewrite has
// done by itself.
//
// So this answers one question: is there a rewrite to show, and to lay over
// the steps. A rewrite carrying no changes is not one - AdjustedRecipe renders
// nothing for it.
export function isRewritten(adjusted) {
  return Boolean(adjusted && (adjusted.change_log || []).length);
}
