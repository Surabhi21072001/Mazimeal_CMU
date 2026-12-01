import { useState } from "react";
import { C } from "../../shared/theme/colors";
import { Card, Chip, SectionTitle } from "./bits";
import { ingredientStory, num, weakWeight } from "./figureStory";

function Stepper({ servings, baseServings, onChange }) {
  const button = (label, next, disabled) => (
    <button
      type="button"
      onClick={() => onChange(next)}
      disabled={disabled}
      aria-label={label === "−" ? "Fewer servings" : "More servings"}
      style={{
        width: 28,
        height: 28,
        borderRadius: 8,
        border: `1px solid ${C.border}`,
        background: disabled ? C.bg : C.white,
        color: disabled ? C.dim : C.navy,
        fontSize: 15,
        lineHeight: 1,
        cursor: disabled ? "default" : "pointer",
      }}
    >
      {label}
    </button>
  );
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
      {button("−", servings - 1, servings <= 1)}
      <span style={{ fontSize: 13, fontWeight: 600, color: C.navy, minWidth: 62, textAlign: "center" }}>
        {servings} serving{servings === 1 ? "" : "s"}
      </span>
      {button("+", servings + 1, servings >= 12)}
      {servings !== baseServings ? (
        <button
          type="button"
          onClick={() => onChange(baseServings)}
          style={{
            border: "none",
            background: "transparent",
            color: C.accent,
            fontSize: 11,
            fontWeight: 600,
            cursor: "pointer",
            padding: 0,
          }}
        >
          reset
        </button>
      ) : null}
    </div>
  );
}

function Row({ item, scale, highlighted }) {
  const [open, setOpen] = useState(false);
  const told = ingredientStory(item);
  const amber = weakWeight(item);

  return (
    <li
      style={{
        padding: highlighted ? "6px 8px" : 0,
        margin: highlighted ? "-6px -8px" : 0,
        borderRadius: 10,
        background: highlighted ? C.accentLight : "transparent",
        transition: "background 150ms ease",
      }}
    >
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        style={{
          width: "100%",
          display: "flex",
          gap: 10,
          alignItems: "baseline",
          border: "none",
          background: "transparent",
          padding: 0,
          cursor: told.length ? "pointer" : "default",
          textAlign: "left",
        }}
      >
        <span
          aria-hidden="true"
          title={amber ? "Our weight for this line is a weaker guess than the others" : undefined}
          style={{
            marginTop: 6,
            width: 8,
            height: 8,
            borderRadius: "50%",
            flex: "none",
            background: item.is_optional ? "transparent" : amber ? C.gold : C.accent,
            border: item.is_optional ? `1.5px solid ${C.dim}` : "none",
          }}
        />
        <span style={{ flex: 1, fontSize: 14, color: C.text, lineHeight: 1.5 }}>
          <strong style={{ fontWeight: 600 }}>
            {num(item.quantity * scale)} {item.unit}
          </strong>{" "}
          {item.name}
          {item.is_optional ? <span style={{ color: C.muted }}> (optional)</span> : null}
          {item.notes ? (
            <span style={{ display: "block", color: C.subtext, fontSize: 12.5 }}>{item.notes}</span>
          ) : null}
        </span>
        {item.required_by_rule ? (
          <span
            title={`Required by rule ${item.required_by_rule}`}
            style={{ color: C.gold, fontSize: 13, flex: "none" }}
          >
            {"★"}
          </span>
        ) : null}
        {item.grams != null ? (
          <span style={{ fontSize: 11.5, color: C.muted, flex: "none", fontVariantNumeric: "tabular-nums" }}>
            {num(item.grams * scale)} g
          </span>
        ) : null}
        {told.length ? (
          <span aria-hidden="true" style={{ fontSize: 10, color: C.dim, flex: "none" }}>
            {open ? "▴" : "▾"}
          </span>
        ) : null}
      </button>

      {open && told.length ? (
        <div
          style={{
            margin: "6px 0 2px 18px",
            padding: "8px 10px",
            borderRadius: 8,
            background: C.bg,
            display: "grid",
            gap: 5,
          }}
        >
          {told.map((text, index) => (
            <span key={index} style={{ fontSize: 11.5, color: C.subtext, lineHeight: 1.6 }}>
              {text}
            </span>
          ))}
        </div>
      ) : null}
    </li>
  );
}

export default function IngredientsPanel({ recipe, servings, onServingsChange, highlightLineIds = [] }) {
  const [why, setWhy] = useState(false);
  const base = recipe.servings || 1;
  const scale = servings / base;
  const weakLines = recipe.ingredients.filter(weakWeight).length;

  return (
    <Card>
      <SectionTitle
        right={<Chip color={C.muted} border={C.border}>{recipe.ingredients.length} items</Chip>}
      >
        Ingredients
      </SectionTitle>

      <div style={{ marginBottom: 14 }}>
        <Stepper servings={servings} baseServings={base} onChange={onServingsChange} />
      </div>

      <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 10 }}>
        {recipe.ingredients.map((item) => (
          <Row
            key={item.line_id}
            item={item}
            scale={scale}
            highlighted={highlightLineIds.includes(item.line_id)}
          />
        ))}
      </ul>

      <button
        type="button"
        onClick={() => setWhy((value) => !value)}
        aria-expanded={why}
        style={{
          marginTop: 14,
          border: "none",
          background: "transparent",
          padding: 0,
          color: C.muted,
          fontSize: 11.5,
          fontWeight: 600,
          cursor: "pointer",
          textAlign: "left",
        }}
      >
        Where the gram weights come from {why ? "▴" : "▾"}
      </button>
      {why ? (
        <p style={{ margin: "6px 0 0", fontSize: 11.5, color: C.muted, lineHeight: 1.65 }}>
          The source recipe gives a bare number and no unit for every line, so each gram weight is
          that number times a measure our import chose by rule
          {weakLines ? `, and ${weakLines} of these lines rest on something weaker still` : ""}. Tap
          a line to see which. The data workstream replaces these with reviewed conversions, and the
          nutrition figures change with them.
        </p>
      ) : null}
    </Card>
  );
}
