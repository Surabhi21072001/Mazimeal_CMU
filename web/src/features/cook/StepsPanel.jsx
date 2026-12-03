import { useMemo, useState } from "react";
import { C } from "../../shared/theme/colors";
import { Card, Chip } from "./bits";
import RuleRow from "./RuleRow";
import { countLabel, groupRules, ruleProminence } from "./ruleStatus";

const TABS = ["Steps", "Variations & Enhancements", "Notes"];

// Bold the ingredients a step actually uses, the way the mockup marks
// turmeric and black pepper inside step 2.
function highlight(text, names) {
  if (!names.length) return text;
  const escaped = names
    .map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .sort((a, b) => b.length - a.length);
  const pattern = new RegExp(`(${escaped.join("|")})`, "gi");
  return text.split(pattern).map((part, index) =>
    names.some((n) => n.toLowerCase() === part.toLowerCase()) ? (
      <strong key={index} style={{ color: C.accent, fontWeight: 700 }}>
        {part}
      </strong>
    ) : (
      <span key={index}>{part}</span>
    )
  );
}

// A step the rewrite changed, said at the step rather than in a list
// somewhere else: a cook following step 2 is the person who needs to know
// that step 2 is not what the recipe shipped with, and which rule asked.
function Rewritten({ step }) {
  return (
    <details className="rule-row" style={{ marginTop: 8 }}>
      <summary
        style={{
          cursor: "pointer",
          listStyle: "none",
          display: "flex",
          gap: 8,
          alignItems: "center",
          flexWrap: "wrap",
        }}
      >
        <span
          aria-hidden="true"
          className="chev"
          style={{ color: C.accent, fontSize: 9, flex: "none", display: "inline-block" }}
        >
          ▶
        </span>
        <span style={{ fontSize: 11.5, fontWeight: 700, color: C.accentDark }}>
          rewritten for nutrition
        </span>
        {(step.rule_ids || []).map((id) => (
          <Chip key={id} color={C.accent} bg={C.accentLight}>
            {id}
          </Chip>
        ))}
      </summary>
      <div style={{ display: "grid", gap: 2, marginTop: 6, paddingLeft: 17 }}>
        <span style={{ fontSize: 10, fontWeight: 700, color: C.muted, letterSpacing: 0.3 }}>
          THE RECIPE AS PUBLISHED
        </span>
        <span
          style={{ fontSize: 12.5, color: C.subtext, lineHeight: 1.55, textDecoration: "line-through" }}
        >
          {step.was}
        </span>
      </div>
    </details>
  );
}

function Step({ step, ingredientNames, rules, focusNutrient }) {
  const names = (step.ingredient_line_ids || [])
    .map((id) => ingredientNames.get(id))
    .filter(Boolean);

  return (
    <li style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
      <span
        aria-hidden="true"
        style={{
          flex: "none",
          width: 28,
          height: 28,
          borderRadius: "50%",
          background: C.accentLight,
          color: C.accentDark,
          fontSize: 12.5,
          fontWeight: 700,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          marginTop: 2,
        }}
      >
        {step.step_number}
      </span>

      <div style={{ flex: 1 }}>
        <div style={{ display: "flex", alignItems: "baseline", gap: 8, flexWrap: "wrap" }}>
          {step.title ? (
            <span style={{ fontSize: 14.5, fontWeight: 700, color: C.navy }}>{step.title}</span>
          ) : null}
          {step.duration_min ? (
            <Chip color={C.muted} border={C.border}>
              {step.duration_min} min
            </Chip>
          ) : null}
          {step.is_key_step ? (
            <Chip color={C.gold} bg={C.goldLight}>
              ★ Key step
            </Chip>
          ) : null}
        </div>
        <p style={{ margin: "4px 0 0", fontSize: 13.5, color: C.text, lineHeight: 1.6 }}>
          {highlight(step.instruction, names)}
        </p>
        {step.changed ? <Rewritten step={step} /> : null}
        {rules.length ? (
          <div style={{ display: "grid", gap: 8, marginTop: 10 }}>
            {rules.map((rule) => (
              <RuleRow
                key={rule.rule_id}
                rule={rule}
                weight={ruleProminence(rule, focusNutrient)}
              />
            ))}
          </div>
        ) : null}
      </div>
    </li>
  );
}

// Every rule that matched, in sections by verdict, under a line that counts
// them.
//
// Flat, they read as a pile of undone work: a falafel matches nineteen rules
// and not one of them is asking the cook to change anything, which the old
// single list had no way of saying. The count line says it in the first
// sentence, and the sections say which is which.
function Enhancements({ rules, focusNutrient }) {
  const groups = useMemo(() => groupRules(rules, focusNutrient), [rules, focusNutrient]);

  if (!rules.length) {
    return (
      <p style={{ margin: 0, fontSize: 13.5, color: C.subtext, lineHeight: 1.6 }}>
        No rules matched this recipe yet. They arrive when the rules workstream links recipes to the
        research database.
      </p>
    );
  }

  const needing = rules.filter((rule) => rule.status === "not_satisfied").length;

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <p style={{ margin: 0, fontSize: 12.5, color: C.subtext, lineHeight: 1.6 }}>
        <strong style={{ color: needing ? C.gold : C.accentDark }}>
          {needing === 0
            ? "Nothing here is asking you to change the recipe."
            : `${needing} ${needing === 1 ? "rule asks" : "rules ask"} you to change something.`}
        </strong>{" "}
        {rules.length} {rules.length === 1 ? "rule" : "rules"} matched in all ·{" "}
        {groups.map(countLabel).join(" · ")}
      </p>

      {groups.map((group) => (
        <div key={group.status} style={{ display: "grid", gap: 8 }}>
          <span
            style={{
              fontSize: 10,
              fontWeight: 700,
              color: C.muted,
              letterSpacing: 0.4,
              textTransform: "uppercase",
            }}
          >
            {group.title} · {group.rules.length}
          </span>
          {group.rules.map((rule) => (
            <RuleRow
              key={rule.rule_id}
              rule={rule}
              weight={ruleProminence(rule, focusNutrient)}
            />
          ))}
        </div>
      ))}
    </div>
  );
}

export default function StepsPanel({
  recipe,
  activeTab,
  onTabChange,
  // The rewritten steps in this recipe's own structure, or null where they
  // could not be laid over it. See adjustedSteps.js.
  aligned = null,
  // The nutrient the headline is about, so a rule that moves it is drawn at
  // full strength here too. Same function as the card at the top of the page.
  focusNutrient = null,
}) {
  // A cook can always read the recipe as published. Nothing is hidden by
  // showing the rewrite; it is just which one is in front by default.
  const [asPublished, setAsPublished] = useState(false);
  const ingredientNames = useMemo(() => {
    const map = new Map();
    (recipe.ingredients || []).forEach((item) => {
      map.set(item.line_id, item.name.replace(/^of\s+/i, ""));
    });
    return map;
  }, [recipe]);

  const rulesByStep = useMemo(() => {
    const map = new Map();
    (recipe.matched_rules || []).forEach((rule) => {
      // step_numbers is what the engine reports; step_number is the single
      // target the first fixtures were written with. A rule can mark a step
      // and an ingredient line at once, so neither depends on `type`.
      const numbers = rule.applies_to?.step_numbers
        || (rule.applies_to?.step_number ? [rule.applies_to.step_number] : []);
      numbers.forEach((n) => {
        map.set(n, [...(map.get(n) || []), rule]);
      });
    });
    return map;
  }, [recipe]);

  // Every match, not just the unsatisfied ones: a rule an approved rewrite has
  // already satisfied is the best thing on this screen to be able to point at,
  // and the sections keep it from reading as another job.
  const matched = recipe.matched_rules || [];

  const shown = aligned && !asPublished ? aligned : recipe.steps;
  const changedCount = (aligned || []).filter((step) => step.changed).length;

  return (
    <Card style={{ padding: 0, overflow: "hidden" }}>
      <div style={{ display: "flex", borderBottom: `1px solid ${C.border}`, overflowX: "auto" }}>
        {TABS.map((tab) => {
          const active = tab === activeTab;
          return (
            <button
              key={tab}
              type="button"
              onClick={() => onTabChange(tab)}
              style={{
                padding: "14px 18px",
                border: "none",
                background: "transparent",
                color: active ? C.accent : C.subtext,
                fontSize: 13.5,
                fontWeight: active ? 700 : 600,
                cursor: "pointer",
                borderBottom: active ? `2px solid ${C.accent}` : "2px solid transparent",
                whiteSpace: "nowrap",
              }}
            >
              {tab}
              {tab === "Variations & Enhancements" && matched.length ? (
                <span style={{ color: C.muted, fontWeight: 600 }}> · {matched.length}</span>
              ) : null}
            </button>
          );
        })}
      </div>

      <div style={{ padding: 20 }}>
        {activeTab === "Steps" ? (
          <>
            <div
              style={{
                marginBottom: 14,
                display: "flex",
                gap: 10,
                alignItems: "baseline",
                flexWrap: "wrap",
              }}
            >
              <span style={{ fontSize: 12, color: C.muted }}>
                {recipe.steps.length} steps
                {aligned
                  ? asPublished
                    ? " · as published"
                    : ` · ${changedCount} rewritten for nutrition`
                  : ""}
              </span>
              {aligned ? (
                <button
                  type="button"
                  onClick={() => setAsPublished((value) => !value)}
                  style={{
                    border: "none",
                    background: "transparent",
                    padding: 0,
                    color: C.accentDark,
                    fontSize: 11.5,
                    fontWeight: 700,
                    cursor: "pointer",
                  }}
                >
                  {asPublished ? "Show the rewritten steps" : "Show the recipe as published"}
                </button>
              ) : null}
            </div>
            <ol style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 18 }}>
              {shown.map((step) => (
                <Step
                  key={step.step_number}
                  step={step}
                  ingredientNames={ingredientNames}
                  // A rule the rewrite names on this step is already on the
                  // line above it, so it is not also given a row of its own.
                  rules={(rulesByStep.get(step.step_number) || []).filter(
                    (rule) => !(step.rule_ids || []).includes(rule.rule_id)
                  )}
                  focusNutrient={focusNutrient}
                />
              ))}
            </ol>
          </>
        ) : null}

        {activeTab === "Variations & Enhancements" ? (
          <Enhancements rules={matched} focusNutrient={focusNutrient} />
        ) : null}

        {activeTab === "Notes" ? (
          <p style={{ margin: 0, fontSize: 13.5, color: C.subtext, lineHeight: 1.6 }}>
            Notes are per household and are saved on the device for now. They move to the backend when
            accounts exist.
          </p>
        ) : null}
      </div>
    </Card>
  );
}
