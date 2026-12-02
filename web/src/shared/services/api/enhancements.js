// AI-rewritten recipes: uploading one, reviewing it, and reading the approved one.
//
// The rewrite is produced by an offline pipeline that runs against a paid model
// in its own Python environment and cannot run inside the API. So nothing here
// triggers it: a reviewer uploads the JSON file it wrote, the server verifies
// that the file is about that recipe, and it waits for an approval. Only the
// approved one is readable without an account, because only that one is for a cook.
import { call } from "./authed";

export { ApiError } from "./authed";

// The whole file, as the pipeline wrote it. `model` is a fallback: the pipeline
// does not record which model it used, so the reviewer who ran it can say.
export function uploadEnhancement(recipeId, file, model) {
  const query = model ? `?model=${encodeURIComponent(model)}` : "";
  return call(`/api/review/enhancements/${encodeURIComponent(recipeId)}${query}`, {
    method: "POST",
    body: file,
  });
}

// Whether the button can run anything, why not, what a press costs, and what
// this recipe already has. Asked before showing the button, because a press
// spends about 25k tokens of a shared daily budget and a recipe already run
// does not need running again.
export function enhancementCapability(recipeId) {
  const query = recipeId ? `?recipe_id=${encodeURIComponent(recipeId)}` : "";
  return call(`/api/review/enhancements/capability${query}`);
}

// Starts a run and returns at once. One measured run took 123 seconds, which is
// far longer than a browser will hold a request open, so the screen polls.
export function startEnhancementRun(recipeId) {
  return call(`/api/review/enhancements/${encodeURIComponent(recipeId)}/run`, { method: "POST" });
}

export function enhancementRun(runId) {
  return call(`/api/review/enhancements/runs/${encodeURIComponent(runId)}`);
}

// Everything still undecided, oldest first.
export function enhancementQueue(limit = 50) {
  return call(`/api/review/enhancements?limit=${limit}`);
}

// Every rewrite of one recipe, newest first, decided or not.
export function enhancementsFor(recipeId) {
  return call(`/api/review/enhancements/${encodeURIComponent(recipeId)}`);
}

// One decision. No reviewer: the server takes it from the token, because an
// approval is what lets a rewrite reach a cook.
//
// `accepted` is the change positions to apply; leaving it out applies all of
// them. The recipe a cook ends up reading is rebuilt by the server from the
// original and these positions - it is never posted from here, because a
// browser that could post the approved text could post any text.
export function decideEnhancement(enhancementId, outcome, note, accepted, extras) {
  const body = { outcome, note };
  if (accepted !== undefined) body.accepted = accepted;
  if (extras !== undefined) body.extras = extras;
  return call(`/api/review/enhancements/${encodeURIComponent(enhancementId)}/decision`, {
    method: "POST",
    body,
  });
}

// Take an approved rewrite back off the cook screen. The approval stays on
// record - this is not an undo, it is a later fact about the same row - so no
// reviewer field: the server takes who withdrew it from the token, as it does
// for who approved it.
export function withdrawEnhancement(enhancementId, note) {
  return call(`/api/review/enhancements/${encodeURIComponent(enhancementId)}/withdrawal`, {
    method: "POST",
    body: { note },
  });
}

// Open, like the recipe itself.
export function appliedEnhancement(recipeId) {
  return call(`/api/recipes/${encodeURIComponent(recipeId)}/enhancement`, { auth: false });
}
