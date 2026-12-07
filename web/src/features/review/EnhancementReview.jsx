// Reviewing a rewritten recipe, not a tip about one.
//
// The other two review screens judge what we SAY about a recipe: whether the
// suggestion text is good, whether the numbers can be right. This one judges a
// rewrite of the recipe itself - the garlic crushed before the heat, the lemon
// juice added to the ingredients and worked into a step - produced by the
// offline pipeline and uploaded as the JSON file it wrote.
//
// Nothing on this screen runs a model. The pipeline needs a paid key and its
// own Python environment, so it cannot run in the API, and a button that
// pretended otherwise would be a button that fails. A reviewer brings the file.
//
// Two things the screen is careful to say out loud, because a reviewer who
// assumed either one would approve something wrong:
//   * the nutrition figures are the ORIGINAL recipe's. An added ingredient
//     changes them and nothing recomputes recipe_nutrition.
//   * a rewrite reaches a cook only once it is approved here. The pipeline has
//     no human stage, and a rewrite can be wrong without being numerically wrong.
import { useCallback, useEffect, useRef, useState } from "react";
import { C } from "../../shared/theme/colors";
import { getSession } from "../../shared/services/auth/authStore";
import TopNav, { NAV_RESPONSIVE } from "../../shared/components/TopNav";
import { Card, Chip, SectionTitle, SourceLink } from "../cook/bits";
import { getSeedRecipes } from "../../shared/services/api/client";
import {
  decideEnhancement,
  enhancementCapability,
  enhancementQueue,
  enhancementRun,
  startEnhancementRun,
  uploadEnhancement,
  withdrawEnhancement,
} from "../../shared/services/api/enhancements";
import { normalize } from "./enhancementText";
import { classify } from "./runOutcome";

const RESPONSIVE = NAV_RESPONSIVE + `
.enh-wrap { max-width: 1040px; margin: 0 auto; padding: 20px; display: grid; gap: 16px; }
/* align-items: start, or the grid stretches both cards to the taller one and
   the shorter column ends in a band of blank space that reads as missing lines.
   The rewritten steps are much longer than the lines they replace, so the right
   column is reliably taller. */
.enh-diff { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; align-items: start; }
@media (max-width: 760px) { .enh-diff { grid-template-columns: 1fr; } }

/* A file input draws its own button and its own "no file chosen", in the
   language of the browser rather than the language of this page - so a
   reviewer on a Chinese browser got one Chinese button in the middle of an
   English screen, and no CSS can reach those two strings. The real input is
   still here and still what opens the picker; it is moved out of sight rather
   than display: none, so it keeps its place in the tab order, and the label
   beside it takes the focus ring on its behalf. */
.filepick { position: absolute; width: 1px; height: 1px; opacity: 0; overflow: hidden;
            clip-path: inset(50%); white-space: nowrap; }
.filepick-label { cursor: pointer; }
.filepick:disabled + .filepick-label { cursor: default; opacity: 0.55; }
.filepick:focus-visible + .filepick-label { outline: 2px solid #2F6F4E; outline-offset: 2px; }
`;

function Line({ text, tone }) {
  const tones = {
    kept: { bg: "transparent", color: C.text, border: "transparent" },
    added: { bg: C.accentLight, color: C.navy, border: C.accent },
    gone: { bg: C.coralLight, color: C.navy, border: C.coral },
    unexplained: { bg: C.goldLight, color: C.navy, border: C.gold },
    declined: { bg: C.bg, color: C.dim, border: C.border },
  };
  const t = tones[tone];
  return (
    <li
      style={{
        listStyle: "none",
        padding: "6px 9px",
        marginBottom: 3,
        borderRadius: 7,
        borderLeft: `3px solid ${t.border}`,
        background: t.bg,
        color: t.color,
        fontSize: 12.5,
        lineHeight: 1.6,
      }}
    >
      {tone === "added" ? <strong style={{ color: C.accent }}>+ </strong> : null}
      {tone === "unexplained" ? <strong style={{ color: C.gold }}>+ </strong> : null}
      {tone === "gone" ? <strong style={{ color: C.coral }}>− </strong> : null}
      <span style={{ textDecoration: tone === "declined" ? "line-through" : "none" }}>{text}</span>
      {tone === "unexplained" ? (
        <span style={{ display: "block", marginTop: 2, fontSize: 11, color: C.subtext }}>
          added, but no rule asked for it
        </span>
      ) : null}
      {tone === "declined" ? (
        <span style={{ display: "block", marginTop: 2, fontSize: 11, color: C.dim }}>
          not applying this one
        </span>
      ) : null}
    </li>
  );
}

// Side by side rather than inline marks. The pipeline's output carries no line
// ids - it is plain strings - so lining a change up against one ingredient row
// of OUR recipe would mean matching text back onto a row, which is the one
// fragile step worth avoiding. Two columns need no ids at all.
export function Diff({ original, rewritten, changes = [], selected, unattached = [], extras }) {
  const originalLines = [...(original?.ingredients || []), ...(original?.steps || [])];
  const rewrittenLines = [...(rewritten?.ingredients || []), ...(rewritten?.steps || [])];
  const originalSet = new Set(originalLines.map(normalize));
  const rewrittenSet = new Set(rewrittenLines.map(normalize));

  // The diff follows the ticks. Unticking a change greys its new line and puts
  // the line it would have replaced back as kept, so what is about to be
  // approved is visible before approving it. This matches on text_after and
  // text_before only - the recipe itself is rebuilt by the server from the
  // ticked changes, and duplicating that arithmetic here is how the two drift.
  const isOn = (index) => !selected || selected.has(index);
  const extraAt = new Map(unattached.map((item, index) => [normalize(item.text), index]));
  const extraOn = (index) => !extras || extras.has(index);
  const keyOf = (text) => normalize(text || "");
  const writtenBy = new Map();
  const replacedBy = new Map();
  changes.forEach((change, index) => {
    if (change.text_after) writtenBy.set(keyOf(change.text_after), index);
    if (change.text_before) replacedBy.set(keyOf(change.text_before), index);
  });

  // A new line is accounted for when some change says it wrote that line - its
  // text_after IS the line. Containment is not enough: the model added a bare
  // "breadcrumbs" ingredient whose word also appears inside a rewritten STEP,
  // and treating that as an explanation would hide exactly the case worth
  // seeing. The pipeline's C-rules check that every recorded change is real,
  // not that every new line was recorded, so this is the gap a reader covers.
  const rewrittenTone = (line) => {
    const key = normalize(line);
    if (originalSet.has(key)) return "kept";
    const index = writtenBy.get(key);
    if (index === undefined) {
      // Added with no change citing it. Usually there is a reason - the first
      // real run added a breadcrumbs line the recipe's own steps used - so it
      // is the reviewer's to keep or drop, not a rule's.
      const extra = extraAt.get(key);
      return extra !== undefined && !extraOn(extra) ? "declined" : "unexplained";
    }
    return isOn(index) ? "added" : "declined";
  };

  // An original line only goes away if the change that replaces it is ticked.
  const originalTone = (line) => {
    const key = normalize(line);
    if (rewrittenSet.has(key)) return "kept";
    const index = replacedBy.get(key);
    if (index !== undefined && !isOn(index)) return "kept";
    return "gone";
  };

  return (
    <div className="enh-diff">
      <Card style={{ display: "grid", gap: 8 }}>
        <SectionTitle right={<Chip color={C.subtext}>{originalLines.length} lines</Chip>}>
          The recipe as it was
        </SectionTitle>
        <ul style={{ margin: 0, padding: 0 }}>
          {originalLines.map((line, index) => (
            <Line
              key={`o${index}`}
              text={line}
              tone={originalTone(line)}
            />
          ))}
        </ul>
      </Card>
      <Card style={{ display: "grid", gap: 8 }}>
        <SectionTitle right={<Chip color={C.subtext}>{rewrittenLines.length} lines</Chip>}>
          Rewritten
        </SectionTitle>
        <ul style={{ margin: 0, padding: 0 }}>
          {rewrittenLines.map((line, index) => (
            <Line
              key={`r${index}`}
              text={line}
              tone={rewrittenTone(line)}
            />
          ))}
        </ul>
      </Card>
    </div>
  );
}

// One tick per change, because a rewrite is judged per change. The first real
// run proposed four and one of them - "rest the batter 30 minutes to develop a
// mild fermentation (optionally using sourdough)" - needed refusing: 30 minutes
// ferments nothing, and "optionally" is the hedge the Chef's own instructions
// forbid. All-or-nothing would have cost the three good changes to refuse it.
function ChangeLog({ changes, evidenceSources, selected, onToggle }) {
  const chosen = selected ? selected.size : changes.length;
  return (
    <Card style={{ display: "grid", gap: 12 }}>
      <SectionTitle
        right={<Chip color={C.subtext}>{selected ? `${chosen} of ${changes.length}` : changes.length}</Chip>}
      >
        What changed, and which rule asked for it
      </SectionTitle>
      {selected ? (
        <p style={{ margin: 0, fontSize: 12, color: C.subtext, lineHeight: 1.65 }}>
          Untick anything you do not want. The diff above follows the ticks, and the recipe a cook
          reads is rebuilt from the ones you leave on.
        </p>
      ) : null}
      {changes.map((change, index) => (
        <div
          key={index}
          style={{
            display: "grid",
            gap: 6,
            paddingBottom: 10,
            borderBottom: `1px solid ${C.border}`,
            opacity: selected && !selected.has(index) ? 0.5 : 1,
          }}
        >
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            {selected ? (
              <label style={{ display: "flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={selected.has(index)}
                  onChange={() => onToggle(index)}
                />
                <span style={{ fontSize: 11.5, color: C.subtext }}>apply</span>
              </label>
            ) : null}
            {(change.rule_ids || []).map((ruleId) => (
              <span key={ruleId} style={{ display: "inline-flex", gap: 4, alignItems: "center" }}>
                <Chip color={C.accent} bg={C.accentLight} border={C.accent}>
                  {ruleId}
                </Chip>
                {(evidenceSources?.[ruleId] || []).map((source) => (
                  <SourceLink key={source.url} href={source.url} />
                ))}
              </span>
            ))}
          </div>
          {change.text_before ? (
            <div style={{ fontSize: 12.5, color: C.subtext, textDecoration: "line-through" }}>
              {change.text_before}
            </div>
          ) : null}
          {change.text_after ? (
            <div style={{ fontSize: 12.5, color: C.navy, fontWeight: 600 }}>{change.text_after}</div>
          ) : null}
          {!change.text_before && change.text_after ? (
            <div style={{ fontSize: 11.5, color: C.dim }}>added</div>
          ) : null}
          {change.text_before && !change.text_after ? (
            <div style={{ fontSize: 11.5, color: C.dim }}>removed</div>
          ) : null}
        </div>
      ))}
    </Card>
  );
}

// Lines the rewrite added that no rule asked for. Ticked by default, because a
// model that adds an ingredient usually has a reason and the one real case so
// far was right - the recipe's step 3 used breadcrumbs its ingredient list
// never had. Visible and tickable, so keeping one is a decision somebody made.
function Extras({ unattached, kept, onToggle }) {
  if (!unattached.length) return null;
  // Said only where an ingredient is on offer. A kept step is read by the
  // engine - it evaluates the approved rewrite's instructions - so the warning
  // would be false there. See docs/DATA.md, "An approved rewrite's new
  // ingredients do not trigger rules".
  const anyIngredient = unattached.some((item) => item.field === "ingredients");
  return (
    <Card style={{ display: "grid", gap: 10 }}>
      <SectionTitle right={<Chip color={C.gold} bg={C.goldLight}>{unattached.length}</Chip>}>
        Added without a rule asking
      </SectionTitle>
      <p style={{ margin: 0, fontSize: 12, color: C.subtext, lineHeight: 1.65 }}>
        The model added these and cited no rule for them. That is often right - a step may use
        something the ingredient list forgot - so they are yours to keep or drop.
      </p>
      {anyIngredient ? (
        <p style={{ margin: 0, fontSize: 12, color: C.subtext, lineHeight: 1.65 }}>
          <strong style={{ color: C.navy }}>An ingredient you keep here does not reach the rules
          engine.</strong>{" "}
          A rule becomes a candidate from the codes tagged on the recipe{"’"}s own ingredient rows,
          and a line kept here is not one of them - so it cannot bring a rule into play, and an
          inhibitor arriving with it would not be caught. A step is different: the engine does read
          the rewrite{"’"}s steps.
        </p>
      ) : null}
      {unattached.map((item, index) => (
        <label
          key={index}
          style={{ display: "flex", gap: 8, alignItems: "baseline", cursor: kept ? "pointer" : "default" }}
        >
          {kept ? (
            <input type="checkbox" checked={kept.has(index)} onChange={() => onToggle(index)} />
          ) : null}
          <span style={{ fontSize: 12.5, color: C.navy }}>
            {item.text}
            <span style={{ color: C.dim, fontSize: 11 }}> &middot; {item.field}</span>
          </span>
        </label>
      ))}
    </Card>
  );
}

// The rules the selectors decided needed no change at all.
//
// This is the quiet half of a run and the easier half to get wrong. A rule the
// AI accepts becomes a change, which lands in the diff and the change log and
// gets a tick box. A rule it calls already done, or not relevant, produces
// nothing: no change, no entry, and until this card existed, nothing on the
// screen either. A wrong one is invisible rather than refused.
//
// The pipeline checks that an "already done" quote really appears in the
// recipe. It does not check that the quote SUPPORTS the claim, and that is the
// failure this card is for - one documented run called BIO-015, which asks for
// brief low-water cooking, already done, and quoted a step that deep-fries.
//
// "Not relevant" is folded away. Most of it is "the recipe contains no
// carrots", true and worth nothing, and a dozen such lines is a wall nobody
// reads - which would bury the quotes above them.
function NotChanged({ stageReports }) {
  const stages = (stageReports || []).filter(
    (stage) => stage.stage_name === "bioavailability" || stage.stage_name === "synergy"
  );
  const quotes = stages.flatMap((stage) =>
    Object.entries(stage.already_applied_quotes || {}).map(([ruleId, quote]) => ({ ruleId, quote }))
  );
  const skipped = stages.flatMap((stage) =>
    Object.entries(stage.skipped_reasons || {}).map(([ruleId, reason]) => ({ ruleId, reason }))
  );
  if (!quotes.length && !skipped.length) return null;

  return (
    <Card style={{ display: "grid", gap: 10 }}>
      <SectionTitle>Rules the AI changed nothing for</SectionTitle>
      {quotes.length ? (
        <div style={{ display: "grid", gap: 8 }}>
          <span style={{ fontSize: 11.5, color: C.subtext, lineHeight: 1.6 }}>
            Claimed <strong>already done in this recipe</strong>, with the line the AI copied as its
            evidence. The line is real &mdash; nothing checked that it carries out the rule.
          </span>
          {quotes.map(({ ruleId, quote }) => (
            <div
              key={ruleId}
              style={{ borderLeft: `2px solid ${C.gold}`, paddingLeft: 9, display: "grid", gap: 2 }}
            >
              <span style={{ fontSize: 10.5, color: C.gold, fontWeight: 700 }}>{ruleId}</span>
              <span style={{ fontSize: 12, color: C.navy, lineHeight: 1.55 }}>&ldquo;{quote}&rdquo;</span>
            </div>
          ))}
        </div>
      ) : null}
      {skipped.length ? (
        <details className="rule-row" style={{ padding: 0 }}>
          <summary style={{ cursor: "pointer", fontSize: 11.5, color: C.subtext }}>
            {skipped.length} judged not relevant to this recipe
          </summary>
          <ul style={{ margin: "7px 0 0", paddingLeft: 18, display: "grid", gap: 3 }}>
            {skipped.map(({ ruleId, reason }) => (
              <li key={ruleId} style={{ fontSize: 12, color: C.subtext, lineHeight: 1.55 }}>
                <span style={{ fontWeight: 700, color: C.navy }}>{ruleId}</span> &middot; {reason}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </Card>
  );
}


// What the server was able to prove about the file, said plainly. The one that
// matters most is the one it could NOT prove.
function Checks({ checks }) {
  // Records uploaded before this check existed have no key, and an absent
  // check must not read as a clean one, so the row is left out rather than
  // shown as zero.
  const moved = checks.numbers_changed;
  const rows = [
    ["Lines of the original kept", `${checks.lines_kept} of ${checks.original_lines}`],
    ["Lines replaced by a recorded change", checks.lines_replaced],
    ["Lines added", checks.lines_added],
    ["Lines lost without explanation", checks.lines_unexplained],
    ...(moved ? [["Changes that moved an amount or a timing", moved.length]] : []),
  ];
  return (
    <Card style={{ display: "grid", gap: 10 }}>
      <SectionTitle>What was checked on upload</SectionTitle>
      <dl style={{ margin: 0, display: "grid", gap: 4 }}>
        {rows.map(([label, value]) => (
          <div key={label} style={{ display: "flex", justifyContent: "space-between", gap: 10, fontSize: 12.5 }}>
            <dt style={{ color: C.subtext }}>{label}</dt>
            <dd style={{ margin: 0, color: C.navy, fontWeight: 700 }}>{value}</dd>
          </div>
        ))}
      </dl>
      {moved?.length ? (
        <div style={{ display: "grid", gap: 7 }}>
          <span style={{ fontSize: 11.5, color: C.subtext, lineHeight: 1.6 }}>
            The rewrite is not allowed to change an amount or a timing &mdash; its own ideas belong in
            the adaptation notes, which are never applied. These lines changed one anyway.
          </span>
          {moved.map((change, index) => (
            <div
              key={index}
              style={{ borderLeft: `2px solid ${C.gold}`, paddingLeft: 9, display: "grid", gap: 3 }}
            >
              <span style={{ fontSize: 10.5, color: C.gold, fontWeight: 700 }}>
                {change.rule_ids.join(", ")} &middot; dropped {change.numbers_lost.join(", ")}
              </span>
              <span style={{ fontSize: 12, color: C.subtext, textDecoration: "line-through" }}>
                {change.text_before}
              </span>
              <span style={{ fontSize: 12, color: C.navy, lineHeight: 1.55 }}>{change.text_after}</span>
            </div>
          ))}
        </div>
      ) : null}
      <p
        style={{
          margin: 0,
          padding: "9px 11px",
          borderRadius: 8,
          background: C.goldLight,
          color: C.navy,
          fontSize: 12,
          lineHeight: 1.65,
        }}
      >
        <strong>The nutrition figures on the cook screen are the original recipe&rsquo;s.</strong>{" "}
        A rewrite that adds an ingredient changes them, and nothing recomputes them yet. Judge the
        cooking, not the numbers.
      </p>
    </Card>
  );
}

function Problems({ detail }) {
  const problems = detail?.problems;
  if (!problems?.length) return null;
  return (
    <ul style={{ margin: "6px 0 0", paddingLeft: 18, display: "grid", gap: 4 }}>
      {problems.map((problem, index) => (
        <li key={index} style={{ fontSize: 12, color: C.coral, lineHeight: 1.6 }}>
          {problem}
        </li>
      ))}
    </ul>
  );
}

// Pressing it runs the pipeline for one recipe. The two unattended options -
// a whole batch, and approving without review - are shown and disabled, with
// the reason on them: the first real rewrite contained a change a reviewer had
// to refuse, and a batch is a press that nobody watches. Hiding them would
// invite the question again; disabling them answers it.
function Parked({ label, reason }) {
  return (
    <label
      title={reason}
      style={{ display: "flex", gap: 8, alignItems: "baseline", cursor: "not-allowed", opacity: 0.55 }}
    >
      <input type="checkbox" disabled checked={false} readOnly />
      <span style={{ fontSize: 12.5, color: C.subtext }}>
        {label}
        <span style={{ display: "block", fontSize: 11, color: C.dim, lineHeight: 1.55 }}>{reason}</span>
      </span>
    </label>
  );
}

// Taking an approved rewrite back off the cook screen.
//
// It lives beside the notice that says this recipe already has one, because
// that is where somebody looks when they realise they approved the wrong
// thing. Two presses, not one: the first press is reversible and the second is
// the only destructive-looking button on this screen - though it is not
// destructive at all. The approval stays on record with the reviewer and the
// date; what stops is a cook reading it.
function Withdraw({ record, onWithdrawn }) {
  const [asked, setAsked] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      await withdrawEnhancement(record.enhancement_id, note.trim() || undefined);
      setAsked(false);
      setNote("");
      onWithdrawn();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  if (!asked) {
    return (
      <button
        type="button"
        onClick={() => setAsked(true)}
        style={{
          justifySelf: "start",
          border: `1px solid ${C.border}`,
          background: C.white,
          borderRadius: 8,
          padding: "6px 10px",
          color: C.navy,
          fontSize: 11.5,
          fontWeight: 700,
          cursor: "pointer",
        }}
      >
        Take the approved rewrite off the cook screen
      </button>
    );
  }

  return (
    <div style={{ display: "grid", gap: 7, background: C.white, borderRadius: 8, padding: "9px 11px" }}>
      <span style={{ fontSize: 12, color: C.navy, lineHeight: 1.65 }}>
        Cooks will read the original recipe again. The approval stays on record {"\u2014"} who gave
        it and when {"\u2014"} and this recipe can then be run and approved afresh.
      </span>
      <input
        value={note}
        onChange={(event) => setNote(event.target.value)}
        placeholder="Why, for whoever reads this later (optional)"
        style={{
          padding: "7px 9px",
          borderRadius: 8,
          border: `1px solid ${C.border}`,
          fontSize: 12,
          fontFamily: "inherit",
        }}
      />
      {error ? (
        <strong style={{ fontSize: 11.5, color: C.coral }}>
          {error.detail?.hint || error.message}
        </strong>
      ) : null}
      <div style={{ display: "flex", gap: 8 }}>
        <button
          type="button"
          onClick={go}
          disabled={busy}
          style={{
            border: "none",
            borderRadius: 8,
            padding: "7px 12px",
            background: busy ? C.border : C.coral,
            color: C.white,
            fontSize: 11.5,
            fontWeight: 700,
            cursor: busy ? "default" : "pointer",
          }}
        >
          {busy ? "Withdrawing\u2026" : "Withdraw it"}
        </button>
        <button
          type="button"
          onClick={() => setAsked(false)}
          disabled={busy}
          style={{
            border: `1px solid ${C.border}`,
            borderRadius: 8,
            padding: "7px 12px",
            background: C.white,
            color: C.subtext,
            fontSize: 11.5,
            fontWeight: 600,
            cursor: "pointer",
          }}
        >
          Keep it
        </button>
      </div>
    </div>
  );
}

function RunPanel({ onStarted, running }) {
  const [recipes, setRecipes] = useState([]);
  const [recipeId, setRecipeId] = useState("");
  const [ability, setAbility] = useState(null);
  const [error, setError] = useState(null);
  const [starting, setStarting] = useState(false);
  // Bumped to re-read the capability without changing the recipe, which is
  // what a withdrawal needs: same recipe, different answer.
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let live = true;
    getSeedRecipes()
      .then((data) => live && setRecipes(data?.results || []))
      .catch(() => live && setRecipes([]));
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    let live = true;
    enhancementCapability(recipeId || undefined)
      .then((data) => live && setAbility(data))
      .catch((err) => live && setError(err));
    return () => {
      live = false;
    };
  }, [recipeId, tick]);

  const start = async () => {
    setStarting(true);
    setError(null);
    try {
      onStarted(await startEnhancementRun(recipeId));
    } catch (err) {
      setError(err);
    } finally {
      setStarting(false);
    }
  };

  const alreadyRun = ability?.already_run || [];
  const waiting = ability?.waiting_for_review || null;
  // The one a cook is reading right now, if any. Approved is not enough: it
  // may have been replaced by a later approval, or withdrawn already.
  const live = alreadyRun.find((run) => run.live) || null;
  const refreshAbility = () => setTick((value) => value + 1);
  // A rewrite waiting for review blocks the button, and the history does not.
  // One is a question nobody has answered yet; the other is a question whose
  // answer a better rewrite is allowed to replace.
  const blocked = !ability?.can_run || running || starting || !recipeId || Boolean(waiting);

  return (
    <Card style={{ display: "grid", gap: 12 }}>
      <SectionTitle
        right={
          ability ? (
            <Chip color={ability.can_run ? C.accent : C.gold} bg={ability.can_run ? C.accentLight : C.goldLight}>
              {ability.can_run ? ability.model : "not configured"}
            </Chip>
          ) : null
        }
      >
        Rewrite a recipe now
      </SectionTitle>

      {ability && !ability.can_run ? (
        <p style={{ margin: 0, fontSize: 12.5, color: C.navy, background: C.goldLight, padding: "9px 11px", borderRadius: 8, lineHeight: 1.65 }}>
          {!ability.pipeline_installed
            ? "The rewrite pipeline is not part of this deployment, so nothing can be run here."
            : "No model key is configured on the API host, so nothing can be run here."}{" "}
          Rewrites already stored still work, and a file can still be uploaded below.
        </p>
      ) : null}

      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
        <select
          value={recipeId}
          onChange={(event) => setRecipeId(event.target.value)}
          style={{ padding: "8px 10px", borderRadius: 8, border: `1px solid ${C.border}`, fontSize: 12.5, minWidth: 260 }}
        >
          <option value="">Choose a recipe…</option>
          {recipes.map((recipe) => (
            <option key={recipe.recipe_id} value={recipe.recipe_id}>
              {recipe.name} ({recipe.ingredient_count} ingredients, {recipe.step_count} steps)
            </option>
          ))}
        </select>
        <button
          type="button"
          disabled={blocked}
          onClick={start}
          style={{
            padding: "9px 16px",
            borderRadius: 10,
            border: `1px solid ${blocked ? C.border : C.accent}`,
            background: blocked ? C.bg : C.accent,
            color: blocked ? C.dim : C.white,
            fontSize: 12.5,
            fontWeight: 700,
            cursor: blocked ? "default" : "pointer",
          }}
        >
          {running
            ? "A run is in progress"
            : starting
              ? "Starting…"
              : waiting
                ? "One is waiting for review"
                : "Run the pipeline"}
        </button>
        {ability?.can_run ? (
          <span style={{ fontSize: 11.5, color: C.subtext }}>
            about {ability.typical_seconds}s and {Math.round(ability.typical_tokens / 1000)}k tokens of a
            shared daily budget
          </span>
        ) : null}
      </div>

      {waiting ? (
        <p style={{ margin: 0, fontSize: 12, color: C.navy, background: C.goldLight, padding: "9px 11px", borderRadius: 8, lineHeight: 1.65 }}>
          <strong>One is already waiting for review.</strong>{" "}
          {waiting.author.replace("model:", "")} &middot; {waiting.changes} change
          {waiting.changes === 1 ? "" : "s"}, undecided. Decide it below first {"—"} approving
          or rejecting both clear the way. Two waiting rewrites of one recipe leave nothing to say
          which was meant.
        </p>
      ) : null}

      {!waiting && alreadyRun.length ? (
        <div style={{ background: C.skyLight, padding: "9px 11px", borderRadius: 8, display: "grid", gap: 8 }}>
          <p style={{ margin: 0, fontSize: 12, color: C.navy, lineHeight: 1.65 }}>
            <strong>Rewritten before.</strong> This recipe has{" "}
            {alreadyRun.map((run, index) => (
              <span key={run.enhancement_id}>
                {index ? ", " : ""}
                {run.author.replace("model:", "")} &middot; {run.changes} change
                {run.changes === 1 ? "" : "s"} &middot; {run.outcome || "undecided"}
                {run.withdrawn ? ", withdrawn" : run.outcome === "applied" && !run.live ? ", replaced" : ""}
              </span>
            ))}
            . Running it again is a second attempt, not a duplicate: approving the new one replaces
            the approved one, which stays on record as decided. It costs another press of the budget.
          </p>
          {live ? <Withdraw record={live} onWithdrawn={refreshAbility} /> : null}
        </div>
      ) : null}

      {error ? (
        <div style={{ background: C.coralLight, borderRadius: 8, padding: "9px 11px" }}>
          <strong style={{ fontSize: 12.5, color: C.coral }}>{error.message}</strong>
          {error.detail?.hint ? (
            <p style={{ margin: "4px 0 0", fontSize: 12, color: C.subtext }}>{error.detail.hint}</p>
          ) : null}
        </div>
      ) : null}

      <div style={{ display: "grid", gap: 8, borderTop: `1px solid ${C.border}`, paddingTop: 10 }}>
        <Parked
          label="Run every recipe in one go"
          reason={ability?.parked_reason || "Not enabled."}
        />
        <Parked
          label="Approve without a person looking"
          reason="The first real rewrite proposed resting a batter 30 minutes to ferment it, which a reviewer had to refuse. Nothing in the pipeline could catch that."
        />
      </div>
    </Card>
  );
}

// What the run is doing, from its own stages rather than a timer. One measured
// run took 123 seconds and another 69, so a screen with nothing on it for two
// minutes is a screen that looks broken.
function RunProgress({ run, onFinished }) {
  const [state, setState] = useState(run);

  useEffect(() => {
    if (state.status === "done" || state.status === "failed") return undefined;
    let live = true;
    const timer = setInterval(() => {
      enhancementRun(run.run_id)
        .then((next) => {
          if (!live) return;
          setState(next);
          if (next.status === "done" || next.status === "failed") onFinished(next);
        })
        .catch((err) => {
          if (!live) return;
          // Progress is only kept while the run happens, so a restarted host
          // loses it. The rewrite either reached the queue or it did not.
          setState((previous) => ({
            ...previous,
            status: "failed",
            error: "interrupted",
            problems: [err.detail?.hint || err.message],
          }));
        });
    }, 3000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [run.run_id, state.status, onFinished]);

  const { kind, tone, wash, title } = classify(state);
  const done = kind === "done";
  const nothing = kind === "nothing";
  const failed = kind === "failed";
  return (
    <Card style={{ display: "grid", gap: 10 }}>
      <SectionTitle
        right={
          <Chip color={tone} bg={wash}>
            {state.elapsed_seconds}s
          </Chip>
        }
      >
        {title}
      </SectionTitle>
      <ol style={{ margin: 0, padding: 0, display: "grid", gap: 4 }}>
        {state.stages.map((stage, index) => {
          const number = index + 1;
          const reached = done || number < state.stage_number;
          const current = !done && !failed && !nothing && number === state.stage_number;
          return (
            <li
              key={stage}
              style={{
                listStyle: "none",
                fontSize: 12.5,
                color: current ? C.navy : reached ? C.subtext : C.dim,
                fontWeight: current ? 700 : 500,
              }}
            >
              {reached ? "✓ " : current ? "→ " : "· "}
              {stage}
            </li>
          );
        })}
      </ol>
      {failed ? (
        <div style={{ background: C.coralLight, borderRadius: 8, padding: "9px 11px" }}>
          <strong style={{ fontSize: 12.5, color: C.coral }}>{state.error}</strong>
          <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
            {(state.problems || []).map((problem, index) => (
              <li key={index} style={{ fontSize: 12, color: C.subtext, lineHeight: 1.6 }}>
                {problem}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {nothing ? (
        <div style={{ background: C.goldLight, borderRadius: 8, padding: "9px 11px", display: "grid", gap: 4 }}>
          <strong style={{ fontSize: 12.5, color: C.navy }}>
            The model proposed no changes to this recipe.
          </strong>
          <span style={{ fontSize: 12, color: C.subtext, lineHeight: 1.65 }}>
            Either it judged that the rules it was given are already satisfied here, or its own
            governance refused every rewrite it drafted. Nothing was stored, because a rewrite
            identical to the recipe is not a rewrite. This recipe can be run again.
          </span>
        </div>
      ) : null}

      {done ? (
        <p style={{ margin: 0, fontSize: 12.5, color: C.subtext, lineHeight: 1.65 }}>
          It is in the queue below, undecided. Nothing reaches a cook until you approve it.
        </p>
      ) : null}
    </Card>
  );
}

// The file names the recipe it is about, so the reviewer does not have to.
function UploadBox({ onUploaded }) {
  const input = useRef(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [model, setModel] = useState("");
  // Shown in place of the browser's own "no file chosen", which is in the
  // browser's language and unreachable from here. Kept after a successful
  // upload: it says what was just sent, and the input itself is reset so the
  // same file can be picked again.
  const [chosen, setChosen] = useState("");

  const take = async (file) => {
    setError(null);
    setBusy(true);
    try {
      const text = await file.text();
      let payload;
      try {
        payload = JSON.parse(text);
      } catch {
        throw new Error(`${file.name} is not valid JSON.`);
      }
      const recipeId = payload?.recipe_id;
      if (!recipeId) throw new Error(`${file.name} carries no recipe_id, so there is nothing to attach it to.`);
      const { enhancement } = await uploadEnhancement(recipeId, payload, model.trim() || undefined);
      onUploaded(enhancement);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  return (
    <Card style={{ display: "grid", gap: 10 }}>
      <SectionTitle>Upload a pipeline result</SectionTitle>
      <p style={{ margin: 0, fontSize: 12.5, color: C.subtext, lineHeight: 1.7 }}>
        One JSON file per recipe, as <code>pipeline/enhance_recipes.py</code> wrote it. The file says
        which recipe it is about. The server checks that it really is about that recipe before
        storing it, and refuses it with the reason if not.
      </p>
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
        <span style={{ display: "flex", gap: 9, alignItems: "center", flexWrap: "wrap" }}>
          <input
            ref={input}
            id="enh-file"
            className="filepick"
            type="file"
            accept="application/json,.json"
            disabled={busy}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (!file) return;
              setChosen(file.name);
              take(file);
            }}
          />
          <label
            htmlFor="enh-file"
            className="filepick-label"
            style={{
              display: "inline-block",
              padding: "8px 12px",
              borderRadius: 8,
              border: `1px solid ${busy ? C.border : C.accent}`,
              background: busy ? C.bg : C.white,
              color: busy ? C.dim : C.accentDark,
              fontSize: 12.5,
              fontWeight: 700,
            }}
          >
            Choose a JSON file
          </label>
          <span style={{ fontSize: 12, color: chosen ? C.text : C.muted }}>
            {chosen || "no file chosen yet"}
          </span>
        </span>
        <input
          value={model}
          onChange={(event) => setModel(event.target.value)}
          placeholder="which model wrote it (optional)"
          style={{
            padding: "8px 10px",
            borderRadius: 8,
            border: `1px solid ${C.border}`,
            fontSize: 12.5,
            color: C.text,
            minWidth: 220,
          }}
        />
        {busy ? <Chip color={C.subtext}>checking…</Chip> : null}
      </div>
      {error ? (
        <div style={{ background: C.coralLight, borderRadius: 8, padding: "9px 11px" }}>
          <strong style={{ fontSize: 12.5, color: C.coral }}>{error.message}</strong>
          <Problems detail={error.detail} />
          {error.detail?.problems?.length ? (
            <p style={{ margin: "8px 0 0", fontSize: 11.5, color: C.subtext, lineHeight: 1.6 }}>
              Nothing was stored. Send these lines to whoever ran the pipeline - they describe the
              file, not your upload.
            </p>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}

function Decide({ record, selected, extras, onDecided }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const decide = async (outcome) => {
    setBusy(true);
    setError(null);
    try {
      const { enhancement } = await decideEnhancement(
        record.enhancement_id,
        outcome,
        note,
        outcome === "applied" ? [...selected].sort((a, b) => a - b) : undefined,
        outcome === "applied" ? [...extras].sort((a, b) => a - b) : undefined,
      );
      onDecided(enhancement);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  if (record.review.outcome) {
    const applied = record.applied_rule_ids || [];
    const refused = (record.rule_ids || []).filter((ruleId) => !applied.includes(ruleId));
    return (
      <Card style={{ display: "grid", gap: 6 }}>
        <SectionTitle>Decided</SectionTitle>
        <p style={{ margin: 0, fontSize: 12.5, color: C.subtext }}>
          <strong style={{ color: record.review.outcome === "applied" ? C.accent : C.coral }}>
            {record.review.outcome}
          </strong>{" "}
          by {record.review.reviewer}
          {record.review.note ? ` — ${record.review.note}` : ""}
        </p>
        {record.review.outcome === "applied" ? (
          <p style={{ margin: 0, fontSize: 12, color: C.subtext, lineHeight: 1.65 }}>
            Applied: <strong>{applied.join(", ") || "none"}</strong>
            {refused.length ? <> &middot; proposed and refused: {refused.join(", ")}</> : null}
          </p>
        ) : null}
      </Card>
    );
  }

  const none = selected.size === 0;

  return (
    <Card style={{ display: "grid", gap: 10 }}>
      <SectionTitle>Your decision</SectionTitle>
      <p style={{ margin: 0, fontSize: 12.5, color: C.subtext, lineHeight: 1.7 }}>
        Approving is what lets a cook see it, and only the ticked changes are applied. One recipe
        has one approved rewrite, so approving a second needs the first rejected.
      </p>
      <textarea
        value={note}
        onChange={(event) => setNote(event.target.value)}
        placeholder="Why (optional, and worth writing when you reject)"
        rows={2}
        style={{
          padding: "9px 11px",
          borderRadius: 8,
          border: `1px solid ${C.border}`,
          fontSize: 12.5,
          color: C.text,
          fontFamily: "inherit",
          resize: "vertical",
        }}
      />
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
        <button
          type="button"
          disabled={busy || none}
          title={none ? "Tick at least one change, or reject the whole rewrite" : undefined}
          onClick={() => decide("applied")}
          style={{
            padding: "9px 16px",
            borderRadius: 10,
            border: `1px solid ${busy || none ? C.border : C.accent}`,
            background: busy || none ? C.bg : C.accent,
            color: busy || none ? C.dim : C.white,
            fontSize: 12.5,
            fontWeight: 700,
            cursor: busy || none ? "default" : "pointer",
          }}
        >
          {none
            ? "Nothing ticked"
            : `Apply ${selected.size} change${selected.size === 1 ? "" : "s"}, and show cooks`}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => decide("rejected")}
          style={{
            padding: "9px 16px",
            borderRadius: 10,
            border: `1px solid ${C.coralLight}`,
            background: C.white,
            color: C.coral,
            fontSize: 12.5,
            fontWeight: 700,
            cursor: busy ? "default" : "pointer",
          }}
        >
          Reject
        </button>
      </div>
      {error ? (
        <div style={{ background: C.coralLight, borderRadius: 8, padding: "9px 11px" }}>
          <strong style={{ fontSize: 12.5, color: C.coral }}>{error.message}</strong>
          {error.detail?.hint ? (
            <p style={{ margin: "4px 0 0", fontSize: 12, color: C.subtext }}>{error.detail.hint}</p>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}

function QueueRow({ record, selected, onSelect }) {
  return (
    <button
      type="button"
      onClick={() => onSelect(record)}
      style={{
        textAlign: "left",
        padding: "10px 12px",
        borderRadius: 10,
        border: `1px solid ${selected ? C.accent : C.border}`,
        background: selected ? C.accentLight : C.white,
        cursor: "pointer",
        display: "grid",
        gap: 3,
      }}
    >
      <strong style={{ fontSize: 13, color: C.navy }}>{record.recipe?.title || record.recipe_id}</strong>
      <span style={{ fontSize: 11.5, color: C.subtext }}>
        {record.change_log.length} change{record.change_log.length === 1 ? "" : "s"} ·{" "}
        {record.rule_ids.join(", ") || "no rules"} · {record.author.replace("model:", "")}
      </span>
      <span style={{ fontSize: 11, color: C.dim }}>
        uploaded by {record.uploaded_by} · {new Date(record.created_at).toLocaleDateString()}
      </span>
    </button>
  );
}

// Everything about one rewrite, and the ticks that decide what gets applied.
// Its own component so the selection can start as "all of them" without an
// effect to reset it: the screen mounts this with key={enhancement_id}, so
// choosing a different rewrite remounts with a fresh set rather than carrying
// the last one's ticks over.
function Detail({ record, onDecided }) {
  const unattached = record.unattached || [];
  const [selected, setSelected] = useState(
    () => new Set(record.change_log.map((_change, index) => index))
  );
  const [extras, setExtras] = useState(() => new Set(unattached.map((_item, index) => index)));
  const flip = (setter) => (index) =>
    setter((previous) => {
      const next = new Set(previous);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  const toggle = flip(setSelected);
  const toggleExtra = flip(setExtras);
  const undecided = !record.review.outcome;

  return (
    <>
      <Diff
        original={record.original}
        rewritten={record.recipe}
        changes={record.change_log}
        selected={undecided ? selected : undefined}
        unattached={unattached}
        extras={undecided ? extras : undefined}
      />
      <ChangeLog
        changes={record.change_log}
        evidenceSources={record.evidence_sources}
        selected={undecided ? selected : undefined}
        onToggle={toggle}
      />
      <Extras
        unattached={unattached}
        kept={undecided ? extras : undefined}
        onToggle={toggleExtra}
      />
      {record.adaptation_notes?.length ? (
        <Card style={{ display: "grid", gap: 6 }}>
          <SectionTitle>Suggested, but not applied</SectionTitle>
          <ul style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 4 }}>
            {record.adaptation_notes.map((note, index) => (
              <li key={index} style={{ fontSize: 12.5, color: C.subtext, lineHeight: 1.6 }}>
                {note}
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
      <NotChanged stageReports={record.stage_reports} />
      <Checks checks={record.checks} />
      <Decide record={record} selected={selected} extras={extras} onDecided={onDecided} />
    </>
  );
}

export default function EnhancementReview({ onNavigate }) {
  const [signedIn, setSignedIn] = useState(false);
  const [pending, setPending] = useState(null);
  const [error, setError] = useState(null);
  const [chosen, setChosen] = useState(null);
  const [run, setRun] = useState(null);
  // The last decision made on this screen, so the page can say what it did.
  const [outcome, setOutcome] = useState(null);

  const load = useCallback(() => {
    enhancementQueue()
      .then((data) => {
        setPending(data.pending);
        setError(null);
      })
      .catch((err) => setError(err));
  }, []);

  useEffect(() => {
    let live = true;
    getSession().then((session) => {
      if (!live) return;
      setSignedIn(Boolean(session));
      if (session) load();
      else setPending([]);
    });
    return () => {
      live = false;
    };
  }, [load]);

  // An upload or a decision changes the queue, and the chosen record with it.
  const refresh = (record) => {
    setChosen(record);
    load();
  };

  const decided = (record) => {
    setOutcome(record);
    refresh(record);
  };

  const choose = (record) => {
    setOutcome(null);
    setChosen(record);
  };

  // A finished run puts a rewrite in the queue, so reload to have it there to
  // open - and record the final state here too, or the panel above would go on
  // believing a run is in progress and keep its button disabled.
  const runFinished = useCallback(
    (state) => {
      setRun(state);
      if (state.status === "done") load();
    },
    [load]
  );

  return (
    <div style={{ minHeight: "100vh", background: C.bg, fontFamily: "Plus Jakarta Sans, sans-serif" }}>
      <style>{RESPONSIVE}</style>
      {/* The bar renders the account button itself. Passing another in as a
          child put two of them in the top right of this screen alone. */}
      <TopNav onNavigate={onNavigate} subtitle="Rewritten recipes, waiting on a person" />

      <main className="enh-wrap">
        <Card style={{ display: "grid", gap: 10 }}>
          <h1 style={{ margin: 0, fontFamily: "Fraunces, serif", fontSize: 21, fontWeight: 600, color: C.navy }}>
            Should this rewrite reach a cook?
          </h1>
          <p style={{ margin: 0, fontSize: 12.5, color: C.subtext, lineHeight: 1.7 }}>
            The other review screens judge what we say about a recipe. This one judges a rewrite of
            the recipe itself, written by a model that ran offline against the bioavailability and
            synergy rules. Nothing here calls a model: a reviewer brings the file it wrote, and the
            rewrite stays invisible to cooks until somebody approves it.
          </p>
        </Card>

        {!signedIn ? (
          <Card>
            <p style={{ margin: 0, fontSize: 12.5, color: C.subtext, lineHeight: 1.7 }}>
              Sign in at the top right. Uploading a file and approving a rewrite both need a
              reviewer account, because the record of who decided is the point of it.
            </p>
          </Card>
        ) : (
          <>
            <RunPanel
              onStarted={setRun}
              running={Boolean(run && run.status !== "done" && run.status !== "failed")}
            />

            {run ? (
              <RunProgress key={run.run_id} run={run} onFinished={runFinished} />
            ) : null}

            <UploadBox onUploaded={refresh} />

            {error ? (
              <Card>
                <strong style={{ fontSize: 12.5, color: C.coral }}>{error.message}</strong>
              </Card>
            ) : null}

            {/* Said here and not in the panel the decision was made in: that
                panel is gone by the time the answer arrives, because deciding
                refreshes the queue and the rewrite leaves it. */}
            {outcome ? (
              <Card style={{ background: C.accentLight, border: "none" }}>
                <p style={{ margin: 0, fontSize: 12.5, color: C.accentDark, lineHeight: 1.7 }}>
                  <strong>
                    {outcome.review.outcome === "applied" ? "Approved" : "Rejected"}.
                  </strong>{" "}
                  {outcome.review.outcome === "applied"
                    ? `${outcome.applied_changes.length} change${outcome.applied_changes.length === 1 ? "" : "s"} now reach a cook.`
                    : "Nothing from it reaches a cook."}
                  {outcome.replaced?.length
                    ? ` It replaced the rewrite approved before it, which stays on record as
                       approved by whoever approved it. This recipe can be run again.`
                    : outcome.review.outcome === "applied"
                      ? " This recipe can be run again, and approving the next rewrite would replace this one."
                      : " This recipe can be run again."}
                </p>
              </Card>
            ) : null}

            <Card style={{ display: "grid", gap: 8 }}>
              <SectionTitle right={pending ? <Chip color={C.subtext}>{pending.length}</Chip> : null}>
                Waiting for a decision
              </SectionTitle>
              {pending === null ? (
                <p style={{ margin: 0, fontSize: 12.5, color: C.subtext }}>Reading the queue…</p>
              ) : pending.length === 0 ? (
                <p style={{ margin: 0, fontSize: 12.5, color: C.subtext, lineHeight: 1.7 }}>
                  Nothing waiting. Upload a file above to put a rewrite in this queue.
                </p>
              ) : (
                <div style={{ display: "grid", gap: 8 }}>
                  {pending.map((record) => (
                    <QueueRow
                      key={record.enhancement_id}
                      record={record}
                      selected={chosen?.enhancement_id === record.enhancement_id}
                      onSelect={choose}
                    />
                  ))}
                </div>
              )}
            </Card>

            {chosen ? (
              <Detail key={chosen.enhancement_id} record={chosen} onDecided={decided} />
            ) : null}
          </>
        )}
      </main>
    </div>
  );
}
