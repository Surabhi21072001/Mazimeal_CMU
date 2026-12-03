// npm test   (node --test, no test framework in this project)
//
// One definition of "important", used by the card at the top of the screen and
// by the panel's lists. These tests exist mostly to keep the two from drifting
// apart: a rule the card calls the headline must not be one the panel draws
// quietly, and the count line must always equal the sections under it.
import { strict as assert } from "node:assert";
import { test } from "node:test";
import {
  RULE_GROUPS,
  countLabel,
  groupRules,
  pickHeadlineRule,
  ruleProminence,
  ruleWeight,
  targetsNutrient,
} from "./ruleStatus.js";

// Falafel's real verdicts, trimmed to what these functions read.
const FALAFEL = [
  { rule_id: "BIO-002", status: "satisfied", target_code: "CMP_ALLICIN", evidence_tier: "B" },
  { rule_id: "BIO-003", status: "satisfied", target_code: "NUT_LYCOPENE", evidence_tier: "B" },
  { rule_id: "BIO-008", status: "advisory", target_code: "NUT_IRON", evidence_tier: "A" },
  { rule_id: "GLY-011", status: "advisory", target_code: "OUT_GL", evidence_tier: "A" },
  { rule_id: "INH-002", status: "advisory", target_code: "NUT_IRON", evidence_tier: "A" },
  { rule_id: "SYN-012", status: "advisory", target_code: "NUT_IRON", evidence_tier: "B" },
];

test("the workbook's code and our nutrient id are the same nutrient", () => {
  assert.equal(targetsNutrient({ target_code: "NUT_VITC" }, "Vitamin_C"), true);
  assert.equal(targetsNutrient({ target_nutrient: "ascorbic acid" }, "Vitamin_C"), true);
  assert.equal(targetsNutrient({ target_code: "NUT_IRON" }, "Iron"), true);
  assert.equal(targetsNutrient({ target_code: "OUT_GL" }, "Iron"), false);
});

test("a nutrient we have no alias for is matched on its own spelling", () => {
  assert.equal(targetsNutrient({ target_code: "NUT_MAGNESIUM" }, "Magnesium"), true);
  assert.equal(targetsNutrient({ target_code: "MACRO_PROTEIN" }, "Macro_Protein"), true);
});

test("no focus nutrient claims nothing", () => {
  assert.equal(targetsNutrient({ target_code: "NUT_IRON" }, null), false);
  assert.equal(targetsNutrient({ target_code: "NUT_IRON" }, ""), false);
});

test("the nutrient the member came for outweighs every other signal", () => {
  const onTarget = { status: "advisory", target_code: "NUT_IRON", evidence_tier: "C" };
  const askingForWork = { status: "not_satisfied", target_code: "OUT_GL", evidence_tier: "A" };
  assert.ok(ruleWeight(onTarget, "Iron") > ruleWeight(askingForWork, "Iron"));
});

test("asking the cook to act outweighs being already true", () => {
  const act = { status: "not_satisfied", target_code: "OUT_GL" };
  const done = { status: "satisfied", target_code: "OUT_GL" };
  const note = { status: "advisory", target_code: "OUT_GL" };
  assert.ok(ruleWeight(act) > ruleWeight(done));
  assert.ok(ruleWeight(done) > ruleWeight(note));
});

test("a rule asking for a change speaks up whatever it is about", () => {
  assert.equal(ruleProminence({ status: "not_satisfied", target_code: "OUT_GL" }, "Iron"), "primary");
});

test("a rule waiting on a reviewer is never drawn quietly", () => {
  assert.equal(ruleProminence({ status: "needs_review", target_code: "OUT_GL" }, "Iron"), "primary");
});

test("a serving note about the nutrient the member came for still speaks up", () => {
  assert.equal(ruleProminence({ status: "advisory", target_code: "NUT_IRON" }, "Iron"), "primary");
});

test("a serving note about anything else is drawn quietly", () => {
  assert.equal(ruleProminence({ status: "advisory", target_code: "OUT_GL" }, "Iron"), "secondary");
  assert.equal(ruleProminence({ status: "satisfied", target_code: "OUT_GL" }, "Iron"), "secondary");
});

test("where anything on the screen speaks up, the card at the top does too", () => {
  // Not an invariant about every recipe: where nothing asks for a change and
  // nothing moves the member's nutrient - falafel read for vitamin C - the card
  // shows the best rule available and is quiet along with the rest of the page.
  // What must never happen is a quiet card above a list with something loud in
  // it, which is what the separated weight bands buy.
  const cases = [
    ["Iron", FALAFEL],
    ["Vitamin_C", FALAFEL],
    ["Fiber", FALAFEL],
    [null, FALAFEL],
    ["Iron", [...FALAFEL, { rule_id: "BIO-012", status: "not_satisfied", target_code: "OUT_GL" }]],
    ["Vitamin_C", [...FALAFEL, { rule_id: "INH-006", status: "not_satisfied", target_code: "OUT_GL" }]],
  ];
  for (const [nutrient, rules] of cases) {
    const headline = pickHeadlineRule(rules, nutrient);
    const anyLoud = rules
      .filter((rule) => rule.status !== "needs_review")
      .some((rule) => ruleProminence(rule, nutrient) === "primary");
    if (anyLoud) {
      assert.equal(ruleProminence(headline, nutrient), "primary", `${nutrient}`);
    }
  }
});

test("an unresolved rule always outweighs a resolved one, whatever its evidence", () => {
  // The bands ruleProminence relies on. Tier A on a satisfied rule used to tie
  // a rule asking the cook to change something.
  const resolved = [
    { status: "satisfied", evidence_tier: "A" },
    { status: "advisory", evidence_tier: "A" },
  ];
  const unresolved = [
    { status: "not_satisfied", evidence_tier: "C" },
    { status: "needs_review", evidence_tier: "C" },
  ];
  for (const quiet of resolved) {
    for (const loud of unresolved) {
      assert.ok(ruleWeight(loud) > ruleWeight(quiet), `${loud.status} vs ${quiet.status}`);
    }
  }
});

test("the sections account for every matched rule, once each", () => {
  const groups = groupRules(FALAFEL, "Iron");
  const seen = groups.flatMap((group) => group.rules.map((rule) => rule.rule_id));
  assert.equal(seen.length, FALAFEL.length);
  assert.equal(new Set(seen).size, FALAFEL.length);
});

test("sections come in the order a cook needs them, and empty ones are dropped", () => {
  const groups = groupRules(FALAFEL, "Iron");
  assert.deepEqual(groups.map((g) => g.status), ["satisfied", "advisory"]);
  const withWork = groupRules(
    [...FALAFEL, { rule_id: "BIO-012", status: "not_satisfied", target_code: "NUT_IRON" }],
    "Iron"
  );
  assert.deepEqual(withWork.map((g) => g.status), ["not_satisfied", "satisfied", "advisory"]);
});

test("the count line agrees with its own numbers", () => {
  const one = groupRules([{ rule_id: "GLY-002", status: "advisory" }], null);
  assert.deepEqual(one.map(countLabel), ["1 serving note"]);
  const two = groupRules(
    [
      { rule_id: "GLY-002", status: "not_satisfied" },
      { rule_id: "BIO-002", status: "advisory" },
      { rule_id: "BIO-003", status: "advisory" },
    ],
    null
  );
  assert.deepEqual(two.map(countLabel), ["1 needs a change", "2 serving notes"]);
});

test("every section can say its own count in both numbers", () => {
  for (const group of RULE_GROUPS) {
    assert.equal(typeof group.one, "string", group.status);
    assert.equal(typeof group.many, "string", group.status);
    assert.ok(group.one.length && group.many.length, group.status);
  }
});

test("every status the engine can report has a section to go in", () => {
  // Otherwise a rule would match, be counted in the total, and appear nowhere.
  const statuses = ["satisfied", "not_satisfied", "advisory", "needs_review"];
  assert.deepEqual([...RULE_GROUPS.map((g) => g.status)].sort(), [...statuses].sort());
});

test("within a section the heaviest rule is first", () => {
  const [, notes] = groupRules(FALAFEL, "Iron");
  const weights = notes.rules.map((rule) => ruleWeight(rule, "Iron"));
  assert.deepEqual(weights, [...weights].sort((a, b) => b - a));
  assert.equal(notes.rules[0].target_code, "NUT_IRON");
});

test("grouping does not reorder the caller's array", () => {
  const before = FALAFEL.map((rule) => rule.rule_id);
  groupRules(FALAFEL, "Iron");
  assert.deepEqual(FALAFEL.map((rule) => rule.rule_id), before);
});

test("no rules at all is no sections, not a section of nothing", () => {
  assert.deepEqual(groupRules([], "Iron"), []);
  assert.equal(pickHeadlineRule([], "Iron"), null);
});

test("a recipe whose every rule waits on a reviewer has no headline", () => {
  assert.equal(pickHeadlineRule([{ rule_id: "INH-004", status: "needs_review" }], "Iron"), null);
});
