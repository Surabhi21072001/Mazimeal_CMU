import { useState } from "react";
import { C } from "../../shared/theme/colors";
import { Card, Chip, SectionTitle, SourceTag } from "./bits";
import { figureStory } from "./figureStory";

function Row({ item, servings, energyRatio }) {
  const [open, setOpen] = useState(false);
  const pct = item.pct_of_target;
  const overLimit = item.nutrient === "Sodium" && pct != null && pct > 50;
  const told = figureStory(item, servings, energyRatio);

  return (
    <div style={{ display: "grid", gap: 4 }}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        style={{
          display: "flex",
          alignItems: "baseline",
          gap: 8,
          border: "none",
          background: "transparent",
          padding: 0,
          cursor: "pointer",
          textAlign: "left",
        }}
      >
        <span style={{ flex: 1, fontSize: 13.5, color: C.text }}>{item.label}</span>
        <span style={{ fontSize: 14, fontWeight: 700, color: C.navy, fontVariantNumeric: "tabular-nums" }}>
          {item.value}
          <span style={{ fontSize: 11, fontWeight: 600, color: C.muted }}> {item.unit}</span>
        </span>
        <SourceTag source={item.source} confidence={item.confidence} />
        <span aria-hidden="true" style={{ fontSize: 10, color: C.dim }}>
          {open ? "▴" : "▾"}
        </span>
      </button>

      {pct != null ? (
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <div style={{ flex: 1, height: 4, borderRadius: 999, background: C.bg, overflow: "hidden" }}>
            <div
              style={{
                width: `${Math.min(pct, 100)}%`,
                height: "100%",
                borderRadius: 999,
                background: overLimit ? C.coral : item.source === "published" ? C.accent : C.gold,
              }}
            />
          </div>
          <span style={{ fontSize: 11, color: overLimit ? C.coral : C.muted, minWidth: 74, textAlign: "right" }}>
            {pct}% of {item.nutrient === "Sodium" ? "daily limit" : "daily target"}
          </span>
        </div>
      ) : null}

      {open ? (
        <div
          style={{
            margin: "2px 0 4px",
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
    </div>
  );
}

export default function NutritionPanel({ recipe, memberName = "Maya" }) {
  const [why, setWhy] = useState(false);
  const rows = recipe.nutrition_per_serving || [];
  const ours = rows.filter((r) => r.source !== "published").length;
  const energyRatio = recipe.provenance?.energy_ratio ?? null;

  return (
    <Card>
      <SectionTitle right={<Chip color={C.muted} border={C.border}>per serving</Chip>}>
        Nutrition facts
      </SectionTitle>

      <div style={{ display: "grid", gap: 12 }}>
        {rows.map((item) => (
          <Row
            key={item.nutrient}
            item={item}
            servings={recipe.servings || 1}
            energyRatio={energyRatio}
          />
        ))}
      </div>

      <button
        type="button"
        onClick={() => setWhy((value) => !value)}
        aria-expanded={why}
        style={{
          marginTop: 16,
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
        Which of these we can stand behind {why ? "▴" : "▾"}
      </button>
      {why ? (
        <p style={{ margin: "6px 0 0", fontSize: 11.5, color: C.muted, lineHeight: 1.65 }}>
          Percentages are against {memberName}&rsquo;s own targets, not a generic adult.{" "}
          {ours > 0 ? (
            <>
              {ours} of these {rows.length} figures the source never published, so we add them up
              from the ingredient weights. Tap any figure to see how it was made and how far it can
              be trusted.
            </>
          ) : null}
        </p>
      ) : null}
    </Card>
  );
}
