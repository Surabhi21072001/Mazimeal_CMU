import { useMemo, useState } from "react";
import { C } from "../../shared/theme/colors";
import { Card, Chip } from "./bits";
import { changeLocation, ingredientChanges } from "./adjustedSteps";

// The one approved rewrite of this recipe, shown to whoever is cooking.
//
// This is the end of the chain the review screen starts: a model proposed a
// rewrite, a reviewer ticked the changes they agreed with, and the server
// rebuilt the recipe from the original plus those ticks. Only that rebuilt
// recipe reaches this component, so nothing a reviewer declined is on screen.
//
// Folded shut by default. Open, it is the longest thing on the page, and the
// recipe is what somebody came for - so the headline says a change was made
// and by which rules, and the before and after wait for a click.
//
// Whether it is open is the page's state, not this card's: the banner that
// stands where the rule-based summary used to be opens this card and scrolls
// to it, so two components have to agree on one answer.
//
// The changes are shown before and after rather than silently swapped into the
// steps panel. A cook who is told "simmer the tomatoes in oil first" deserves
// to see that it was not in the recipe they picked, and which rule asked for
// it. The whole adjusted recipe is one more click away for cooking from.
//
// Where the rewrite is step-for-step with the recipe, the steps panel shows
// the rewritten steps in the recipe's own structure and this card does not
// list them a second time; it is then the record of what changed and why.
// Where it is not - a rewrite that adds or drops a step - position means
// different things on the two sides, so the panel keeps the recipe as
// published and the whole rewritten recipe is readable here instead.

function kindOf(change) {
  const before = (change.text_before || "").trim();
  const after = (change.text_after || "").trim();
  if (!before) return "added";
  if (!after) return "removed";
  return "rewritten";
}

function reviewedOn(iso) {
  if (!iso) return null;
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) return null;
  return when.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function Line({ label, text, tone, strike }) {
  return (
    <div style={{ display: "grid", gap: 1 }}>
      <span style={{ fontSize: 10, fontWeight: 700, color: C.muted, letterSpacing: 0.3 }}>
        {label}
      </span>
      <span
        style={{
          fontSize: 12.5,
          color: tone,
          lineHeight: 1.55,
          textDecoration: strike ? "line-through" : "none",
        }}
      >
        {text}
      </span>
    </div>
  );
}

function Change({ change, where, location }) {
  const kind = kindOf(change);
  const before = (change.text_before || "").trim();
  const after = (change.text_after || "").trim();
  return (
    <div style={{ display: "grid", gap: 6, padding: "10px 0", borderTop: `1px solid ${C.border}` }}>
      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
        <span style={{ fontSize: 10.5, fontWeight: 700, color: C.accentDark, letterSpacing: 0.3 }}>
          {kind} {location || where}
        </span>
        {(change.rule_ids || []).map((id) => (
          <Chip key={id} color={C.accent} bg={C.white}>
            {id}
          </Chip>
        ))}
      </div>
      {before ? <Line label="WAS" text={before} tone={C.subtext} strike={!!after} /> : null}
      {after ? <Line label="NOW" text={after} tone={C.text} /> : null}
    </div>
  );
}

// An ingredient line the rewrite carries that the recipe does not, and that
// no change in the log explains. It is still part of what a reviewer
// approved, so it is not dropped; it is also not evidence of a rule, so it is
// not dressed up as a change. See ingredientChanges in adjustedSteps.js.
function Unexplained({ lines }) {
  if (!lines.length) return null;
  return (
    <div style={{ display: "grid", gap: 3, padding: "10px 0", borderTop: `1px solid ${C.border}` }}>
      <span style={{ fontSize: 10, fontWeight: 700, color: C.muted, letterSpacing: 0.3 }}>
        ALSO IN THE REWRITE{"’"}S INGREDIENT LIST
      </span>
      {lines.map((item) => (
        <span key={item.line} style={{ fontSize: 12.5, color: C.text, lineHeight: 1.55 }}>
          {item.kind === "dropped" ? "− " : "+ "}
          {item.line}
        </span>
      ))}
      <span style={{ fontSize: 11, color: C.subtext, lineHeight: 1.5 }}>
        No change in the log accounts for{" "}
        {lines.length === 1 ? "this line" : "these lines"}, so no rule is claimed for{" "}
        {lines.length === 1 ? "it" : "them"}.
      </span>
    </div>
  );
}

function Reveal({ children, onClick, open }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-expanded={open}
      style={{
        justifySelf: "start",
        border: "none",
        background: "transparent",
        padding: 0,
        color: C.accentDark,
        fontSize: 11.5,
        fontWeight: 700,
        cursor: "pointer",
        textAlign: "left",
      }}
    >
      {children}
    </button>
  );
}

export default function AdjustedRecipe({ adjusted, id, open = false, onToggle, stepsShown = false }) {
  const [full, setFull] = useState(false);

  const ingredients = adjusted?.recipe?.ingredients || [];
  const steps = adjusted?.recipe?.steps || [];
  const changes = adjusted?.change_log || [];

  // Whether a change landed in the ingredients or the steps, read the way the
  // server read it when it rebuilt the recipe: by which list the new line is
  // in. A change with no new line is a removal, so look at the old one.
  const ingredientSet = useMemo(
    () => new Set((adjusted?.recipe?.ingredients || []).map((line) => line.trim().toLowerCase())),
    [adjusted]
  );
  const whereOf = (change) => {
    const text = ((change.text_after || change.text_before) || "").trim().toLowerCase();
    return ingredientSet.has(text) ? "ingredient" : "step";
  };

  // "step 2 of 10", derived from the text the change quotes - see
  // adjustedSteps.js. null where it could not be derived, and the change is
  // then shown without a number rather than with a guessed one.
  const locationOf = (change) =>
    whereOf(change) === "step" ? changeLocation(change, adjusted?.original?.steps) : null;

  // Only the lines the change log does not explain. An explained one is
  // already in the list above as an added or dropped ingredient.
  const unexplained = ingredientChanges(
    adjusted?.original?.ingredients,
    adjusted?.recipe?.ingredients,
    changes
  ).filter((item) => !item.explained);

  if (!adjusted || !changes.length) return null;

  const when = reviewedOn(adjusted.decided_at);
  const count = changes.length === 1 ? "One change" : `${changes.length} changes`;

  return (
    <Card id={id} style={{ display: "grid", gap: 10, background: C.accentLight, border: "none" }}>
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        style={{
          display: "grid",
          gap: 6,
          border: "none",
          background: "transparent",
          padding: 0,
          cursor: "pointer",
          textAlign: "left",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span style={{ fontSize: 12, fontWeight: 700, color: C.accentDark, letterSpacing: 0.3 }}>
            ADJUSTED FOR NUTRITION
          </span>
          <span style={{ fontSize: 11, color: C.accentDark, marginLeft: "auto" }}>
            {open ? "hide" : "show"}
          </span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
          {(adjusted.rule_ids || []).map((id) => (
            <Chip key={id} color={C.accent} bg={C.white}>
              {id}
            </Chip>
          ))}
        </div>
        <span style={{ fontSize: 12.5, color: C.text, lineHeight: 1.55 }}>
          {count} to this recipe, so the nutrients already in it are easier for the body to take up.
          {when ? ` Approved ${when}.` : ""}
        </span>
      </button>

      {open ? (
        <>
          <div style={{ display: "grid" }}>
            {changes.map((change, index) => (
              <Change
                key={index}
                change={change}
                where={whereOf(change)}
                location={locationOf(change)}
              />
            ))}
            <Unexplained lines={unexplained} />
          </div>

          {stepsShown ? (
            <span style={{ fontSize: 11.5, color: C.accentDark, lineHeight: 1.5, fontWeight: 600 }}>
              The steps on this page are these ones. Each rewritten step says so where it stands,
              and the steps panel can show the recipe as published instead.
            </span>
          ) : (
            <Reveal open={full} onClick={() => setFull((value) => !value)}>
              {full ? "Hide the adjusted recipe" : "Show the whole adjusted recipe"}
            </Reveal>
          )}

          {full && !stepsShown ? (
            <div style={{ display: "grid", gap: 12, background: C.white, borderRadius: 10, padding: 12 }}>
              <div style={{ display: "grid", gap: 4 }}>
                <span style={{ fontSize: 10.5, fontWeight: 700, color: C.muted, letterSpacing: 0.3 }}>
                  INGREDIENTS
                </span>
                {ingredients.map((line, index) => (
                  <span key={index} style={{ fontSize: 12.5, color: C.text, lineHeight: 1.55 }}>
                    {line}
                  </span>
                ))}
              </div>
              <div style={{ display: "grid", gap: 6 }}>
                <span style={{ fontSize: 10.5, fontWeight: 700, color: C.muted, letterSpacing: 0.3 }}>
                  STEPS
                </span>
                {steps.map((line, index) => (
                  <div
                    key={index}
                    style={{ display: "grid", gridTemplateColumns: "16px minmax(0, 1fr)", gap: 6 }}
                  >
                    <span style={{ fontSize: 11.5, fontWeight: 700, color: C.accent, paddingTop: 1 }}>
                      {index + 1}
                    </span>
                    <span style={{ fontSize: 12.5, color: C.text, lineHeight: 1.55 }}>{line}</span>
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          {adjusted.nutrition_recomputed === false ? (
            <span style={{ fontSize: 11, color: C.subtext, lineHeight: 1.5 }}>
              The nutrition figures on this page are still the original recipe{"’"}s. These
              changes alter how much of a nutrient the body absorbs, which is not what those figures
              measure.
            </span>
          ) : null}
        </>
      ) : null}
    </Card>
  );
}
