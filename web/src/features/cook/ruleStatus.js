// Extension spelled out: Vite resolves it either way, but `npm test` runs this
// module under node, which does not.
import { C } from "../../shared/theme/colors.js";

// A matched rule's status decides its colour everywhere it appears, so the
// same rule reads the same way on a step, in a card and in the AI panel.
export const RULE_STATUS = {
  satisfied: { label: "Already true here", color: C.accent, bg: C.accentLight },
  not_satisfied: { label: "Suggested change", color: C.gold, bg: C.goldLight },
  advisory: { label: "Serving note", color: C.sky, bg: C.skyLight },
  needs_review: { label: "Flagged for review", color: C.coral, bg: C.coralLight },
};

export function statusOf(rule) {
  return RULE_STATUS[rule?.status] || RULE_STATUS.advisory;
}

// The tiers are the client's, defined on the Read Me sheet of their rules
// workbook. A tier says how well established the finding is, not how large the
// effect is - worth spelling out, because people read "A" as "works better".
export const EVIDENCE = {
  A: "Tier A: authoritative guidance, a systematic review, or replicated human evidence.",
  B: "Tier B: limited human evidence, or strong food-processing evidence.",
  C: "Tier C: preliminary or mechanistic evidence only.",
};

export function evidenceTitle(tier) {
  return `${EVIDENCE[tier] || "Evidence tier from the rules database."} A tier is not a measure of effect size.`;
}

// How much a matched rule matters, used for the card at the top of the screen,
// for the order of the panel's lists, and for which rules are drawn quietly.
//
// The one that moves the nutrient this person is here for wins; after that, a
// rule the cook can act on beats one that is already true. Rules waiting for a
// reviewer never reach the card at the top, though the panel still lists them.
// Our nutrient ids and the workbook's target codes spell the same nutrient
// differently (Vitamin_C here, NUT_VITC there), so match on both spellings.
const NUTRIENT_ALIASES = {
  Iron: ["IRON"],
  Calcium: ["CALCIUM"],
  Zinc: ["ZINC"],
  Vitamin_C: ["VITC", "VITAMIN C", "ASCORBIC"],
  Vitamin_D: ["VITD", "VITAMIN D"],
  Vitamin_K: ["VITK", "VITAMIN K"],
  Vitamin_A: ["VITA", "VITAMIN A", "CAROTEN"],
  Folate: ["FOLATE"],
  Macro_Protein: ["PROTEIN", "AMINO"],
  Fiber: ["FIBER", "FIBRE"],
};

// Does this rule move the nutrient the member is on this screen for?
export function targetsNutrient(rule, focusNutrient) {
  const keys = NUTRIENT_ALIASES[focusNutrient] || [
    String(focusNutrient || "").toUpperCase().replace("MACRO_", ""),
  ];
  const target = `${rule?.target_code || ""} ${rule?.target_nutrient || ""}`.toUpperCase();
  return keys.some((key) => key && target.includes(key));
}

// How loud a rule is, as one number. The card at the top of the screen and
// every list in the panel rank by this same function, so they cannot come to
// different conclusions about which rule matters.
//
// The bands do not overlap, and that is load-bearing rather than tidy: an
// unresolved rule scores at least 4 and a resolved one at most 3 (satisfied,
// plus the point for tier A), so no rule the panel draws at full strength can
// outweigh one it draws quietly. Before the spread, "already true, tier A" and
// "change this" both scored 3, and which one the card at the top picked came
// down to the order the engine happened to return them in.
const STATUS_POINTS = {
  needs_review: 4,
  not_satisfied: 4,
  satisfied: 2,
  advisory: 1,
};

export function ruleWeight(rule, focusNutrient) {
  let points = STATUS_POINTS[rule?.status] || 0;
  if (targetsNutrient(rule, focusNutrient)) points += 10;
  if (rule?.evidence_tier === "A") points += 1;
  return points;
}

// Whether a rule is drawn at full strength or quietly, decided by a rule
// rather than marked by hand: a rule speaks up when it asks the cook to do
// something, or when it moves the nutrient this member came for. The rest are
// true, or worth knowing, but they are not why anybody opened the recipe - and
// fourteen of them in the same colour reads as fourteen jobs, which is exactly
// what a cook should not be left thinking.
export function ruleProminence(rule, focusNutrient) {
  if (rule?.status === "not_satisfied" || rule?.status === "needs_review") return "primary";
  if (targetsNutrient(rule, focusNutrient)) return "primary";
  return "secondary";
}

export function pickHeadlineRule(rules = [], focusNutrient) {
  const usable = rules.filter((rule) => rule.status !== "needs_review");
  if (!usable.length) return null;
  return usable.reduce((best, rule) =>
    ruleWeight(rule, focusNutrient) > ruleWeight(best, focusNutrient) ? rule : best
  );
}

// The panel's sections, in the order a cook needs them: what to do, what is
// waiting on somebody else, what is already true, what to keep in mind. The
// count line above them is built from the same list, so the heading and the
// section can never disagree.
export const RULE_GROUPS = [
  { status: "not_satisfied", title: "Needs a change", one: "needs a change", many: "need a change" },
  { status: "needs_review", title: "Flagged for review", one: "flagged for review", many: "flagged for review" },
  { status: "satisfied", title: "Already true here", one: "already true", many: "already true" },
  { status: "advisory", title: "Serving notes", one: "serving note", many: "serving notes" },
];

// "1 needs a change · 6 serving notes", with both words agreeing with both
// numbers.
export function countLabel(group) {
  const n = group.rules.length;
  return `${n} ${n === 1 ? group.one : group.many}`;
}

export function groupRules(rules = [], focusNutrient) {
  return RULE_GROUPS.map((group) => ({
    ...group,
    rules: rules
      .filter((rule) => rule.status === group.status)
      .sort((a, b) => ruleWeight(b, focusNutrient) - ruleWeight(a, focusNutrient)),
  })).filter((group) => group.rules.length);
}

// The eyebrow on that card, so it does not say "food synergy" above a rule
// about soaking chickpeas.
export function headlineKicker(rule) {
  if (!rule) return "";
  if (rule.rule_id?.startsWith("SYN")) return "FOOD SYNERGY";
  if (rule.status === "not_satisfied") return "ONE CHANGE WORTH MAKING";
  if (rule.status === "advisory") return "WORTH KNOWING";
  return "WHY THIS RECIPE WORKS";
}
