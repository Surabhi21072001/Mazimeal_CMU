// One navigation bar, on every screen.
//
// Each screen used to carry its own header and its own one-off buttons: the
// cook screen could reach the review screen, the review screen could reach the
// nutrition queue, the admin screen could reach the recipes. No screen could
// reach all of them, so finding a screen a second time meant remembering its
// hash. In the client's words: "Clicking around a while to find - and I'll
// lose it."
//
// The destinations are few and fixed, so they are listed here rather than
// derived from the router, in the order someone actually works through them.
// The hash is read here instead of being passed in by each page, so adding
// this bar to a screen is one line and the active tab cannot go stale.
import { useEffect, useState } from "react";
import { C } from "../theme/colors";
import AccountMenu from "./AccountMenu";

const TABS = [
  {
    hash: "#/recommend",
    label: "Recommendations",
    title: "What Maya and Jeff should eat, and why - the example household",
    // The root is this screen, so an empty hash belongs to it too.
    active: (h) => h === "" || h === "#/" || h.startsWith("#/recommend"),
  },
  {
    hash: "#/recipes",
    label: "Recipes",
    title: "The seed recipes, as an index. Opening one is cook mode",
    active: (h) => h.startsWith("#/recipes") || h.startsWith("#/cook"),
  },
  {
    hash: "#/review",
    label: "Recipe review",
    title: "Approve, edit or reject the suggestion text, one recipe at a time",
    // The two deeper review screens are their own tabs, so this one must not
    // claim their hashes.
    active: (h) =>
      h.startsWith("#/review")
      && !h.startsWith("#/review/nutrition")
      && !h.startsWith("#/review/enhancements"),
  },
  {
    hash: "#/review/nutrition",
    label: "Nutrition review",
    title: "Whether each recipe's numbers can be right at all",
    active: (h) => h.startsWith("#/review/nutrition"),
  },
  {
    hash: "#/review/enhancements",
    label: "Rewrites",
    title: "Recipes the offline pipeline rewrote, waiting for a person to approve them",
    active: (h) => h.startsWith("#/review/enhancements"),
  },
  {
    hash: "#/admin",
    label: "Rules",
    title: "The rules table, the code vocabulary, and the queue that changes them",
    active: (h) => h.startsWith("#/admin"),
  },
];

export const NAV_RESPONSIVE = `
  .nav-tabs::-webkit-scrollbar { display: none; }
  @media (max-width: 860px) {
    .nav-bar { padding: 10px 14px; }
    .nav-tagline { display: none; }
    .nav-tabs {
      order: 3;
      width: 100%;
      overflow-x: auto;
      scrollbar-width: none;
      -webkit-overflow-scrolling: touch;
    }
  }
`;

function useHash() {
  const [hash, setHash] = useState(() =>
    typeof window === "undefined" ? "" : window.location.hash
  );
  useEffect(() => {
    const onChange = () => setHash(window.location.hash);
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return hash;
}

function Tab({ tab, current, onNavigate }) {
  const active = tab.active(current);
  return (
    <button
      type="button"
      onClick={() => onNavigate(tab.hash)}
      title={tab.title}
      aria-current={active ? "page" : undefined}
      style={{
        flex: "0 0 auto",
        padding: "6px 12px",
        borderRadius: 999,
        border: `1px solid ${active ? C.accent : "transparent"}`,
        background: active ? C.accentLight : "transparent",
        color: active ? C.accentDark : C.subtext,
        fontSize: 12.5,
        fontWeight: active ? 700 : 600,
        cursor: "pointer",
        fontFamily: "inherit",
        whiteSpace: "nowrap",
      }}
    >
      {tab.label}
    </button>
  );
}

// `subtitle` is the one word under the wordmark that says where you are when
// the tabs cannot: cook mode is reached from a recipe, not from the bar.
// `children` lands to the left of the account button, which is where every
// screen already put its source badge.
export default function TopNav({ onNavigate, subtitle, children }) {
  const current = useHash();

  return (
    <header
      className="nav-bar"
      style={{
        background: C.surface,
        borderBottom: `1px solid ${C.border}`,
        padding: "10px 20px",
        display: "flex",
        alignItems: "center",
        gap: 14,
        flexWrap: "wrap",
      }}
    >
      <button
        type="button"
        onClick={() => onNavigate("#/recommend")}
        title="Back to the recommendations"
        style={{
          flex: "0 0 auto",
          display: "grid",
          justifyItems: "start",
          border: "none",
          background: "transparent",
          padding: 0,
          cursor: "pointer",
          textAlign: "left",
        }}
      >
        <span style={{ fontFamily: "Fraunces, serif", fontSize: 18, fontWeight: 700, color: C.accent }}>
          MaziMeal
        </span>
        <span className="nav-tagline" style={{ fontSize: 10.5, color: C.muted }}>
          {subtitle || "One meal at a time"}
        </span>
      </button>

      <nav
        className="nav-tabs"
        aria-label="Screens"
        style={{ display: "flex", alignItems: "center", gap: 2, flex: "1 1 auto" }}
      >
        {TABS.map((tab) => (
          <Tab key={tab.hash} tab={tab} current={current} onNavigate={onNavigate} />
        ))}
      </nav>

      {children}
      <AccountMenu onNavigate={onNavigate} />
    </header>
  );
}
