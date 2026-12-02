// Laying a rewrite over the recipe a cook is reading.
//
// The pipeline describes a rewrite as text: a list of finished steps, and a
// change log quoting what each change replaced. Neither carries a position.
// So everything positional on the cook screen - which step number changed,
// which rule changed it, which step keeps its timer and its key-step mark -
// has to be derived from that text, and derived by rule, because every recipe
// run from here on arrives the same way and nobody is going to sit and mark
// them up by hand.
//
// Two rules, and both refuse rather than guess:
//
//   locateChange  which step one change landed on, by matching the text it
//                 quotes against the recipe. A step number we are not sure of
//                 is worse than no step number, so a match has to be unique.
//   alignSteps    the rewritten steps in the recipe's own structure. Only
//                 where the two lists are the same length, because that is
//                 the only case in which a position means the same thing on
//                 both sides; otherwise it returns null and the caller keeps
//                 the recipe as published.
//
// Measured over everything stored when this was written - 3 recipes, 9
// changes: every change located to exactly one step, 8 of them on the whole
// text and 1 on a quote the pipeline had stripped a leading section title
// from, and all three rewrites were step-for-step with their original. The
// pipeline promises neither, which is why both rules have a way of saying no.

// For comparison only. What is shown is always the stored text.
function norm(text) {
  return String(text ?? "").replace(/\s+/g, " ").trim().toLowerCase();
}

// A step list is plain strings from the pipeline or step rows from our own
// database, and both are read the same way here.
function instructionsOf(steps) {
  return (steps || []).map((step) =>
    typeof step === "string" ? step : String(step?.instruction ?? "")
  );
}

function matches(lines, quoted, test) {
  const hits = [];
  lines.forEach((line, index) => {
    if (test(line, quoted)) hits.push(index + 1);
  });
  return hits;
}

// The 1-based step a change landed on, or null where that cannot be derived.
export function locateChange(change, steps) {
  const quoted = norm(change?.text_before);
  if (!quoted) return null; // an added step replaced nothing
  const lines = instructionsOf(steps).map(norm);

  const whole = matches(lines, quoted, (line) => line === quoted);
  if (whole.length === 1) return whole[0];
  // The same step written twice leaves no way to choose between them.
  if (whole.length > 1) return null;

  // A quote can be shorter than the step it came from, where the pipeline
  // dropped a leading section title, or longer, where it quoted across a step
  // boundary. Neither side is reliably the longer one, so both are tried, and
  // the answer still has to be the only one.
  const partial = matches(
    lines,
    quoted,
    (line, text) => Boolean(line) && (line.includes(text) || text.includes(line))
  );
  return partial.length === 1 ? partial[0] : null;
}

// "step 2 of 10", or null where the position could not be derived.
export function changeLocation(change, steps) {
  const at = locateChange(change, steps);
  return at ? `step ${at} of ${instructionsOf(steps).length}` : null;
}

// The rewritten steps carrying the published recipe's own structure, or null
// where the two cannot be laid side by side.
//
// Each returned step is the published step with its instruction replaced, plus
// `changed`, the text it `was`, and the rules that changed it. Everything else
// - number, title, timer, key-step mark, ingredient line ids - is the
// published step's, because at an equal length the step at one position is the
// same step on both sides.
export function alignSteps(steps, adjustedSteps, changes) {
  const published = steps || [];
  const rewritten = adjustedSteps || [];
  if (!published.length || published.length !== rewritten.length) return null;

  const rulesByStep = new Map();
  (changes || []).forEach((change) => {
    const at = locateChange(change, published);
    if (!at) return;
    rulesByStep.set(at, [...(rulesByStep.get(at) || []), ...(change.rule_ids || [])]);
  });

  return published.map((step, index) => {
    const instruction = String(rewritten[index] ?? "");
    const base = typeof step === "string" ? { instruction: step } : step;
    const was = String(base?.instruction ?? "");
    // Whether a step changed is read off the text rather than off the change
    // log, so a change nobody could locate still shows up as a changed step.
    const changed = norm(instruction) !== norm(was);
    return {
      ...base,
      instruction,
      was: changed ? was : null,
      changed,
      rule_ids: changed ? [...new Set(rulesByStep.get(index + 1) || [])] : [],
    };
  });
}

// The ingredient lines a rewrite does not share with the recipe it rewrote,
// each marked with whether a change in the log accounts for it.
//
// The pipeline rewrites an ingredient list as well as the steps, and it does
// not always explain itself: falafel's approved rewrite carries a bare
// "breadcrumbs" line that no change in its log mentions. Dropping that
// silently would hide part of what a reviewer approved; showing it as an
// approved change would claim something the log does not say. So each line
// says which of the two it is, and the screen can word them differently.
//
// Both lists come from the pipeline, so they are written the same way and can
// be compared as text. Our own ingredient rows are not comparable to them -
// they are a name, a quantity and a unit in separate columns - which is why
// this takes the rewrite's own copy of the original.
export function ingredientChanges(originalIngredients, adjustedIngredients, changes) {
  const quoted = new Set(
    (changes || [])
      .flatMap((change) => [norm(change?.text_after), norm(change?.text_before)])
      .filter(Boolean)
  );
  const before = new Map();
  (originalIngredients || []).forEach((line) => before.set(norm(line), line));
  const after = new Map();
  (adjustedIngredients || []).forEach((line) => after.set(norm(line), line));

  const out = [];
  after.forEach((line, key) => {
    if (key && !before.has(key)) out.push({ line, kind: "added", explained: quoted.has(key) });
  });
  before.forEach((line, key) => {
    if (key && !after.has(key)) out.push({ line, kind: "dropped", explained: quoted.has(key) });
  });
  return out;
}
