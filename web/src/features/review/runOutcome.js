import { C } from "../../shared/theme/colors";

// How a run ended, in the three ways it can rather than the two the server
// reports.
//
// The server says `done` or `failed`, and `failed` covers two different
// things. One is a breakage: the model's budget is gone, the host restarted
// mid-run, the file it produced does not describe this recipe. The other is an
// answer about the recipe - the model proposed no change, because the rules it
// was given are already satisfied here or because the pipeline's own
// governance refused every rewrite it drafted. Nothing is stored either way,
// which is why the server calls both of them failed; but painting the second
// one in the colour of the first tells a reviewer something untrue.
//
// Its own module because this is the part worth testing. Whether a card looks
// right can be looked at; whether a run that proposed nothing reads as an
// outcome has to be asserted.
export function classify(state) {
  if (state.status === "done") {
    return { kind: "done", tone: C.accent, wash: C.accentLight, title: "Rewritten" };
  }
  if (state.status === "failed") {
    if (state.error === "no_changes_proposed") {
      return { kind: "nothing", tone: C.gold, wash: C.goldLight, title: "No rewrite to review" };
    }
    return { kind: "failed", tone: C.coral, wash: C.coralLight, title: "The run stopped" };
  }
  return {
    kind: "running",
    tone: C.subtext,
    wash: C.bg,
    title: `Rewriting ${state.recipe_id}`,
  };
}
