// npm test   (node --test, no test framework in this project)
//
// The rules in adjustedSteps.js decide what a cook is shown about a rewrite,
// from text alone, for every recipe the pipeline will ever produce. So they
// are tested on their refusals as hard as on their answers: a wrong step
// number is worse than none, and a step list laid over the wrong recipe is
// worse than the recipe as published.
import { strict as assert } from "node:assert";
import { test } from "node:test";
import { alignSteps, changeLocation, ingredientChanges, locateChange } from "./adjustedSteps.js";

const STEPS = [
  { step_number: 1, instruction: "Soak the chickpeas overnight.", duration_min: 5 },
  { step_number: 2, instruction: "To make Falafel: Add the garlic and pulse.", is_key_step: true },
  { step_number: 3, instruction: "Fry until golden.", ingredient_line_ids: ["l7"] },
];

test("a quote that is one whole step gives that step", () => {
  assert.equal(locateChange({ text_before: "Fry until golden." }, STEPS), 3);
});

test("spacing and case are not what makes a step a different step", () => {
  assert.equal(locateChange({ text_before: "  fry   UNTIL\n golden.  " }, STEPS), 3);
});

test("a quote the pipeline stripped a section title from still lands", () => {
  // The pipeline quotes "Add the garlic and pulse." for a step our database
  // stores as "To make Falafel: Add the garlic and pulse."
  assert.equal(locateChange({ text_before: "Add the garlic and pulse." }, STEPS), 2);
});

test("a quote spanning more than the step it starts in still lands", () => {
  assert.equal(
    locateChange({ text_before: "Fry until golden. Drain on paper." }, STEPS),
    3
  );
});

test("two identical steps cannot be told apart, so neither is claimed", () => {
  const twice = [
    { step_number: 1, instruction: "Stir." },
    { step_number: 2, instruction: "Stir." },
  ];
  assert.equal(locateChange({ text_before: "Stir." }, twice), null);
});

test("a quote short enough to sit inside two steps is not claimed", () => {
  const vague = [
    { step_number: 1, instruction: "Add the salt and stir." },
    { step_number: 2, instruction: "Add the salt and rest." },
  ];
  assert.equal(locateChange({ text_before: "Add the salt" }, vague), null);
});

test("an added step replaced nothing, so it has no position", () => {
  assert.equal(locateChange({ text_before: "", text_after: "Rest it." }, STEPS), null);
  assert.equal(locateChange({ text_after: "Rest it." }, STEPS), null);
});

test("nothing to match against is not a match", () => {
  assert.equal(locateChange({ text_before: "Fry until golden." }, []), null);
  assert.equal(locateChange({ text_before: "Fry until golden." }, undefined), null);
  assert.equal(locateChange(undefined, STEPS), null);
  assert.equal(locateChange({ text_before: "Not in this recipe." }, STEPS), null);
});

test("the label counts the steps it searched", () => {
  assert.equal(changeLocation({ text_before: "Fry until golden." }, STEPS), "step 3 of 3");
  assert.equal(changeLocation({ text_before: "Not in this recipe." }, STEPS), null);
});

test("plain strings are a step list too", () => {
  const strings = ["Soak the chickpeas overnight.", "Fry until golden."];
  assert.equal(locateChange({ text_before: "Fry until golden." }, strings), 2);
});

test("an equal-length rewrite keeps every published step's structure", () => {
  const rewritten = [
    "Soak the chickpeas overnight.",
    "To make Falafel: Crush the garlic, rest it 10 minutes, then pulse.",
    "Fry until golden.",
  ];
  const changes = [
    { text_before: "Add the garlic and pulse.", rule_ids: ["BIO-002"] },
  ];
  const out = alignSteps(STEPS, rewritten, changes);

  assert.equal(out.length, 3);
  assert.deepEqual(
    out.map((s) => s.changed),
    [false, true, false]
  );
  // the rewritten text is what a cook now reads
  assert.match(out[1].instruction, /Crush the garlic/);
  // and everything the rewrite does not carry is still the published step's
  assert.equal(out[0].duration_min, 5);
  assert.equal(out[1].is_key_step, true);
  assert.equal(out[1].step_number, 2);
  assert.deepEqual(out[2].ingredient_line_ids, ["l7"]);
  // what it said before, and which rule changed it
  assert.equal(out[1].was, "To make Falafel: Add the garlic and pulse.");
  assert.deepEqual(out[1].rule_ids, ["BIO-002"]);
  // an unchanged step carries neither
  assert.equal(out[0].was, null);
  assert.deepEqual(out[0].rule_ids, []);
});

test("two rules changing one step are listed once each", () => {
  const out = alignSteps(STEPS, ["Soak longer.", STEPS[1].instruction, STEPS[2].instruction], [
    { text_before: "Soak the chickpeas overnight.", rule_ids: ["BIO-008", "BIO-012"] },
    { text_before: "Soak the chickpeas overnight.", rule_ids: ["BIO-008"] },
  ]);
  assert.deepEqual(out[0].rule_ids, ["BIO-008", "BIO-012"]);
});

test("a step that changed with no change log entry is still marked changed", () => {
  const out = alignSteps(STEPS, ["Soak the chickpeas for 12 hours.", STEPS[1].instruction, STEPS[2].instruction], []);
  assert.equal(out[0].changed, true);
  assert.deepEqual(out[0].rule_ids, []);
  assert.equal(out[0].was, "Soak the chickpeas overnight.");
});

test("a rewrite of a different length is not laid over the recipe", () => {
  assert.equal(alignSteps(STEPS, ["one", "two"], []), null);
  assert.equal(alignSteps(STEPS, [...STEPS.map((s) => s.instruction), "extra"], []), null);
});

test("nothing to align is not an alignment", () => {
  assert.equal(alignSteps([], [], []), null);
  assert.equal(alignSteps(STEPS, [], []), null);
  assert.equal(alignSteps(undefined, undefined, undefined), null);
});

test("rewritten text identical but for spacing is not a change", () => {
  const out = alignSteps(STEPS, STEPS.map((s) => `  ${s.instruction.toUpperCase()}  `), []);
  assert.deepEqual(
    out.map((s) => s.changed),
    [false, false, false]
  );
  // shown as stored, even where the comparison ignored the difference
  assert.equal(out[0].instruction, "  SOAK THE CHICKPEAS OVERNIGHT.  ");
});

test("an ingredient line only the rewrite has is reported as added", () => {
  const out = ingredientChanges(["2 unit garlic", "1 unit salt"], ["2 unit garlic", "1 unit salt", "breadcrumbs"], []);
  assert.deepEqual(out, [{ line: "breadcrumbs", kind: "added", explained: false }]);
});

test("a line the change log accounts for is marked explained", () => {
  const out = ingredientChanges(
    ["2 unit garlic"],
    ["2 unit garlic", "1 tbsp olive oil"],
    [{ text_after: "1 tbsp olive oil", rule_ids: ["BIO-003"] }]
  );
  assert.deepEqual(out, [{ line: "1 tbsp olive oil", kind: "added", explained: true }]);
});

test("a line the rewrite drops is reported too", () => {
  const out = ingredientChanges(["2 unit garlic", "1 unit salt"], ["2 unit garlic"], []);
  assert.deepEqual(out, [{ line: "1 unit salt", kind: "dropped", explained: false }]);
});

test("identical ingredient lists have no changes, whatever their spacing", () => {
  assert.deepEqual(ingredientChanges(["2 unit garlic"], ["  2  UNIT garlic "], []), []);
  assert.deepEqual(ingredientChanges([], [], []), []);
  assert.deepEqual(ingredientChanges(undefined, undefined, undefined), []);
});
