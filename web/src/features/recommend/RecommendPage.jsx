import { useEffect, useMemo, useState } from "react";
import { C } from "../../shared/theme/colors";
import { getHousehold, getRecommendations } from "../../shared/services/api/client";
import WakingNotice from "../../shared/components/WakingNotice";
import { useAccount } from "../../shared/services/auth/useAccount";
import { whoAmI } from "../../shared/services/api/admin";
import TopNav, { NAV_RESPONSIVE } from "../../shared/components/TopNav";
import ProfileStrip from "../../shared/components/ProfileStrip";
import { Card, Chip, SourceBadge, SourceTag } from "../cook/bits";
import { listNames, nutrientPhrase, round } from "../cook/focusNutrient";

const MEALS = ["Breakfast", "Lunch", "Dinner", "Snack"];

const RESPONSIVE = NAV_RESPONSIVE + `
.rec-cards { display: grid; gap: 16px; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); }
.rec-targets { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); }
.rec-controls { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
`;

function Selector({ label, options, value, onChange, render = (v) => v }) {
  return (
    <div style={{ display: "grid", gap: 6 }}>
      <span style={{ fontSize: 10.5, fontWeight: 700, letterSpacing: 0.6, color: C.muted, textTransform: "uppercase" }}>
        {label}
      </span>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        {options.map((option) => {
          const active = option === value;
          return (
            <button
              key={option}
              type="button"
              onClick={() => onChange(option)}
              style={{
                padding: "7px 13px",
                borderRadius: 999,
                border: `1px solid ${active ? C.accent : C.border}`,
                background: active ? C.accent : C.white,
                color: active ? C.white : C.subtext,
                fontSize: 12.5,
                fontWeight: active ? 700 : 600,
                cursor: "pointer",
              }}
            >
              {render(option)}
            </button>
          );
        })}
      </div>
    </div>
  );
}

// What this member still needs today - the reason any of these recipes are here.
function TargetStrip({ member }) {
  if (!member) return null;
  return (
    <div className="rec-targets">
      {member.targets.map((target) => {
        const pct = target.target ? Math.round((100 * target.consumed) / target.target) : 0;
        return (
          <Card key={target.nutrient} style={{ padding: 14, display: "grid", gap: 6 }}>
            <span style={{ fontSize: 12, color: C.subtext }}>{target.label}</span>
            <span style={{ fontSize: 20, fontWeight: 700, color: C.navy, lineHeight: 1 }}>
              {round(target.remaining)}
              <span style={{ fontSize: 11, fontWeight: 600, color: C.muted }}> {target.unit} left</span>
            </span>
            <div style={{ height: 4, borderRadius: 999, background: C.bg, overflow: "hidden" }}>
              <div style={{ width: `${Math.min(pct, 100)}%`, height: "100%", background: C.accent }} />
            </div>
            <span style={{ fontSize: 10.5, color: C.muted }}>
              {round(target.consumed)} of {round(target.target)} {target.unit} so far
              {target.adjusted_reason ? ` · ${target.adjusted_reason}` : ""}
            </span>
          </Card>
        );
      })}
    </div>
  );
}

// "Macro_Protein" -> "Protein", "Vitamin_C" -> "Vitamin C". The target rows
// carry the nutrient's id and no label of their own.
function targetLabel(nutrientId) {
  const bare = String(nutrientId || "").replace(/^Macro_/, "");
  return bare === "Energy" ? "Calories" : bare.replace(/_/g, " ");
}

// What a signed-in person who is not a reviewer sees: their own account, and
// nothing belonging to anyone else.
//
// The example household is a showcase - it is Maya and Jeff, with invented
// scores - so it is shown to whoever is demonstrating the product and to a
// visitor who has nothing of their own yet, and never under someone else's
// name. The honest cost is that this view is thin: a target is real and comes
// from the database, but no ranked meal here is computed for this account,
// because the recommender still answers from the fixture and nothing logs what
// anyone ate. Saying so is better than showing a stranger's lunch.
function YourDay({ account, onNavigate }) {
  const { name, profile, targets, household, profileState } = account;
  const others = (household || []).filter((m) => !m.is_you);

  return (
    <>
      <div style={{ display: "grid", gap: 6 }}>
        <span style={{ fontSize: 10.5, fontWeight: 700, letterSpacing: 0.6, color: C.accent, textTransform: "uppercase" }}>
          Your account
        </span>
        <h1
          style={{
            margin: 0,
            fontFamily: "Fraunces, serif",
            fontSize: 30,
            fontWeight: 600,
            color: C.navy,
            lineHeight: 1.15,
          }}
        >
          {profile?.name || name}&rsquo;s day
        </h1>
        <p style={{ margin: 0, fontSize: 14, color: C.subtext, maxWidth: "62ch", lineHeight: 1.6 }}>
          Everything on this page is yours. The example household — Maya and Jeff, with the
          illustrative scores — is for demonstrating the product, so it is not shown here.
        </p>
      </div>

      <ProfileStrip />

      {profileState === "none" ? (
        <Card style={{ display: "grid", gap: 10 }}>
          <span style={{ fontSize: 13.5, color: C.text, lineHeight: 1.7 }}>
            This account has no profile yet. Signing up creates the account; the diet, the
            allergies and the daily targets come from the onboarding questions.
          </span>
          <div>
            <button
              type="button"
              onClick={() => onNavigate("#/classic")}
              style={{
                padding: "8px 14px",
                borderRadius: 999,
                border: "none",
                background: C.accent,
                color: C.white,
                fontSize: 12.5,
                fontWeight: 700,
                cursor: "pointer",
                fontFamily: "inherit",
              }}
            >
              Finish setting up →
            </button>
          </div>
        </Card>
      ) : null}

      {targets?.length ? (
        <>
          <span style={{ fontSize: 10.5, fontWeight: 700, letterSpacing: 0.6, color: C.muted, textTransform: "uppercase" }}>
            Your daily targets
          </span>
          <div className="rec-targets">
            {targets.map((target) => (
              <Card key={target.nutrient_id} style={{ padding: 14, display: "grid", gap: 6 }}>
                <span style={{ fontSize: 12, color: C.subtext }}>{targetLabel(target.nutrient_id)}</span>
                <span style={{ fontSize: 20, fontWeight: 700, color: C.navy, lineHeight: 1 }}>
                  {round(target.daily_target)}
                  <span style={{ fontSize: 11, fontWeight: 600, color: C.muted }}> {target.unit} a day</span>
                </span>
                <span style={{ fontSize: 10.5, color: C.muted, lineHeight: 1.5 }}>
                  {target.upper_limit ? `do not exceed ${round(target.upper_limit)} ${target.unit} · ` : ""}
                  {target.target_source === "Manual" ? "set by hand" : target.target_source}
                </span>
              </Card>
            ))}
          </div>
          {/* The bars on the example household fill up as the day goes;
              these cannot, and a bar at zero would read as "you have eaten
              nothing" rather than "nothing is recorded". */}
          <span style={{ fontSize: 11.5, color: C.muted, lineHeight: 1.6 }}>
            These are the targets, not the gaps. Nothing records what you have eaten yet, so there
            is no "so far today" to show against them.
          </span>
        </>
      ) : profileState === "ready" ? (
        <Card>
          <span style={{ fontSize: 13.5, color: C.subtext, lineHeight: 1.7 }}>
            No daily targets are stored for this account yet. They are what a recommendation would
            be ranked against.
          </span>
        </Card>
      ) : null}

      {others.length ? (
        <span style={{ fontSize: 11.5, color: C.muted, lineHeight: 1.6 }}>
          Also in your household: {listNames(others.map((m) => m.name))}. Switching between them
          needs the per-member targets, which are not computed yet.
        </span>
      ) : null}

      <Card style={{ display: "grid", gap: 10 }}>
        <span style={{ fontSize: 13.5, fontWeight: 700, color: C.navy }}>
          Ranked meals for you are not built yet
        </span>
        <span style={{ fontSize: 12.5, color: C.subtext, lineHeight: 1.7 }}>
          The recommender does not read your account: it answers from the bundled sample, and its
          scores assume a nutrient weighting it does not do. Rather than print someone else&rsquo;s
          ranking under your name, this page says so. What does work on your own data: every
          recipe&rsquo;s nutrition and the research rules that apply to it.
        </span>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button
            type="button"
            onClick={() => onNavigate("#/recipes")}
            style={{
              padding: "8px 14px",
              borderRadius: 999,
              border: "none",
              background: C.accent,
              color: C.white,
              fontSize: 12.5,
              fontWeight: 700,
              cursor: "pointer",
              fontFamily: "inherit",
            }}
          >
            Browse the recipes →
          </button>
          <button
            type="button"
            onClick={() => onNavigate("#/cook/falafel-001")}
            style={{
              padding: "8px 14px",
              borderRadius: 999,
              border: `1px solid ${C.border}`,
              background: C.white,
              color: C.subtext,
              fontSize: 12.5,
              fontWeight: 700,
              cursor: "pointer",
              fontFamily: "inherit",
            }}
          >
            Open one with its rules
          </button>
        </div>
      </Card>
    </>
  );
}

function RecipeCard({ item, rank, nutrientLabel, onOpen }) {
  const contribution = item.nutrient_contribution;
  return (
    <Card style={{ padding: 0, overflow: "hidden", display: "grid", gridTemplateRows: "auto 1fr" }}>
      {/* No photographs in the data yet; the band keeps the card from looking broken. */}
      <div
        style={{
          height: 92,
          background: `linear-gradient(135deg, ${C.accentLight}, ${C.skyLight})`,
          display: "flex",
          alignItems: "flex-end",
          justifyContent: "space-between",
          padding: 10,
        }}
      >
        <Chip color={C.accentDark} bg={C.white}>
          #{rank} for {nutrientLabel}
        </Chip>
        {item.score != null ? (
          <Chip color={C.subtext} bg={C.white}>
            score {item.score}
          </Chip>
        ) : null}
      </div>

      <div style={{ padding: 16, display: "grid", gap: 10, alignContent: "start" }}>
        <span style={{ fontSize: 10.5, fontWeight: 700, letterSpacing: 0.6, color: C.muted, textTransform: "uppercase" }}>
          {item.meal}
        </span>
        <span style={{ fontSize: 16, fontWeight: 700, color: C.navy, lineHeight: 1.3 }}>{item.name}</span>

        {contribution ? (
          <div style={{ display: "grid", gap: 4 }}>
            <div style={{ display: "flex", alignItems: "baseline", gap: 8, flexWrap: "wrap" }}>
              <span style={{ fontSize: 20, fontWeight: 700, color: C.accent, lineHeight: 1 }}>
                {contribution.pct_of_remaining_need}%
              </span>
              <span style={{ fontSize: 12.5, color: C.text }}>
                of the {nutrientPhrase(nutrientLabel)} still needed
              </span>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <span style={{ fontSize: 12, color: C.subtext }}>
                {round(contribution.per_serving)} {contribution.unit} per serving
              </span>
              <SourceTag source={contribution.source} confidence={contribution.confidence} />
            </div>
          </div>
        ) : null}

        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <Chip color={C.subtext} border={C.border}>
            {Math.round(item.kcal_per_serving)} kcal
          </Chip>
          <Chip color={C.subtext} border={C.border}>
            {item.time_min} min
          </Chip>
          {(item.tags || []).slice(0, 2).map((tag) => (
            <Chip key={tag} color={C.subtext} bg={C.skyLight}>
              {tag.replace(/_/g, " ")}
            </Chip>
          ))}
        </div>

        {item.why ? (
          <p style={{ margin: 0, fontSize: 12.5, color: C.subtext, lineHeight: 1.55 }}>{item.why}</p>
        ) : null}

        {(item.matched_rule_ids || []).length ? (
          <div style={{ display: "flex", gap: 5, flexWrap: "wrap", alignItems: "center" }}>
            <span style={{ fontSize: 11, color: C.muted }}>rules</span>
            {item.matched_rule_ids.slice(0, 4).map((id) => (
              <Chip key={id} color={C.accent} bg={C.accentLight}>
                {id}
              </Chip>
            ))}
          </div>
        ) : null}

        <button
          type="button"
          onClick={onOpen}
          style={{
            marginTop: 2,
            padding: "10px 14px",
            borderRadius: 10,
            border: "none",
            background: C.accent,
            color: C.white,
            fontSize: 13,
            fontWeight: 700,
            cursor: "pointer",
          }}
        >
          Cook this
        </button>
      </div>
    </Card>
  );
}

function BlockedList({ blocked }) {
  if (!blocked?.length) return null;
  return (
    <Card style={{ display: "grid", gap: 10 }}>
      <span style={{ fontSize: 13, fontWeight: 700, color: C.navy }}>
        Kept out of this list ({blocked.length})
      </span>
      {blocked.map((item) => (
        <div key={item.recipe_id} style={{ display: "flex", gap: 10, alignItems: "baseline", flexWrap: "wrap" }}>
          <span style={{ fontSize: 13, color: C.subtext, textDecoration: "line-through" }}>{item.name}</span>
          <Chip color={C.coral} bg={C.coralLight}>
            {item.blocked_by?.reason}
          </Chip>
          <span style={{ fontSize: 11.5, color: C.muted }}>{item.blocked_by?.detail}</span>
        </div>
      ))}
      <span style={{ fontSize: 11, color: C.muted, lineHeight: 1.6 }}>
        Allergens and dislikes are applied before anything is scored, so these never reach the household.
      </span>
    </Card>
  );
}

export default function RecommendPage({ onNavigate }) {
  const account = useAccount();
  const [household, setHousehold] = useState(null);
  const [payload, setPayload] = useState(null);
  const [memberId, setMemberId] = useState("maya");
  const [meal, setMeal] = useState("Lunch");
  const [nutrient, setNutrient] = useState("Iron");
  // One record per answered request, tagged with the account it answered for,
  // the same way useAccount carries the profile: a record for a different
  // account than the current one is by definition not yet loaded, so
  // "deciding" below is derived rather than a flag set inside an effect.
  const [reviewer, setReviewer] = useState(null);

  useEffect(() => {
    if (!account.signedIn) return undefined;
    let live = true;
    const answer = (is_admin) => live && setReviewer({ email: account.email, is_admin });
    whoAmI()
      .then((me) => answer(Boolean(me?.is_admin)))
      // Unreachable or refused: not a reviewer. Showing someone the example
      // household because a request failed is the error this screen exists to
      // stop.
      .catch(() => answer(false));
    return () => {
      live = false;
    };
  }, [account.signedIn, account.email]);

  const isAdmin =
    account.signedIn && reviewer?.email === account.email ? reviewer.is_admin : null;

  // Who the example household is for: whoever is demonstrating the product,
  // and a visitor with nothing of their own yet. Not for someone who signed
  // up - "What should Maya eat for lunch?" over their account is the whole
  // complaint this answers.
  const showExample = !account.ready ? false : !account.signedIn || isAdmin === true;
  // Neither view yet: before Supabase has answered from local storage there is
  // no way to know whose page this is, and while whoAmI is in flight there is
  // no way to know whether they are demonstrating or using it. Showing the
  // example for either of those moments would flash a stranger's name.
  const deciding = !account.ready || (account.signedIn && isAdmin === null);

  useEffect(() => {
    if (!showExample) return undefined;
    let cancelled = false;
    getHousehold().then((data) => {
      if (!cancelled) setHousehold(data);
    });
    return () => {
      cancelled = true;
    };
  }, [showExample]);

  useEffect(() => {
    if (!showExample) return undefined;
    let cancelled = false;
    getRecommendations({ memberId, meal, targetNutrient: nutrient }).then((data) => {
      if (!cancelled) setPayload(data);
    });
    return () => {
      cancelled = true;
    };
  }, [showExample, memberId, meal, nutrient]);

  const member = useMemo(
    () => household?.members?.find((m) => m.member_id === memberId) || household?.members?.[0],
    [household, memberId]
  );

  const nutrientOptions = useMemo(
    () => (member?.targets || []).filter((t) => t.nutrient !== "Energy").map((t) => t.nutrient),
    [member]
  );

  const nutrientLabel =
    member?.targets?.find((t) => t.nutrient === nutrient)?.label || nutrient.replace(/_/g, " ");

  const results = payload?.results || [];
  const fixture = payload?.source === "fixture";

  return (
    <div style={{ minHeight: "100vh", background: C.bg, paddingBottom: 48 }}>
      <style>{RESPONSIVE}</style>

      <TopNav onNavigate={onNavigate}>
        {showExample ? <SourceBadge payload={payload} /> : null}
      </TopNav>

      <main style={{ maxWidth: 1180, margin: "0 auto", padding: "20px", display: "grid", gap: 18 }}>
        {deciding ? (
          <span style={{ fontSize: 12.5, color: C.muted }}>Checking your account…</span>
        ) : null}

        {!showExample && !deciding ? <YourDay account={account} onNavigate={onNavigate} /> : null}

        {showExample ? (
        <>
        {/* Whose numbers these are. The selectors below choose a member of the
            sample household, so saying "not signed in" here is the difference
            between a demo and your own day. */}
        <ProfileStrip />

        <div style={{ display: "grid", gap: 6 }}>
          <span style={{ fontSize: 10.5, fontWeight: 700, letterSpacing: 0.6, color: C.accent, textTransform: "uppercase" }}>
            Example household · {meal} · {member?.name}
          </span>
          <h1
            style={{
              margin: 0,
              fontFamily: "Fraunces, serif",
              fontSize: 30,
              fontWeight: 600,
              color: C.navy,
              lineHeight: 1.15,
            }}
          >
            What should {member?.name || "they"} eat for {meal.toLowerCase()}?
          </h1>
          <p style={{ margin: 0, fontSize: 14, color: C.subtext, maxWidth: "62ch", lineHeight: 1.6 }}>
            Ranked by how much of today&rsquo;s {nutrientPhrase(nutrientLabel)} each one closes, after
            allergies and dislikes are removed.{" "}
            {account.signedIn ? (
              <>This is the demonstration household, not your account.</>
            ) : (
              <>Maya and Jeff are an example; sign in at the top right to see your own.</>
            )}
          </p>
        </div>

        <Card>
          <div className="rec-controls">
            <Selector
              label="Member"
              options={(household?.members || []).map((m) => m.member_id)}
              value={memberId}
              onChange={setMemberId}
              render={(id) => household?.members?.find((m) => m.member_id === id)?.name || id}
            />
            <Selector label="Meal" options={MEALS} value={meal} onChange={setMeal} />
            <Selector
              label="Target nutrient"
              options={nutrientOptions}
              value={nutrient}
              onChange={setNutrient}
              render={(id) => member?.targets?.find((t) => t.nutrient === id)?.label || id}
            />
          </div>
        </Card>

        <TargetStrip member={member} />

        {fixture && results.length ? (
          <span style={{ fontSize: 11.5, color: C.muted, lineHeight: 1.6 }}>
            {payload.member_id !== memberId || payload.meal !== meal || payload.target_nutrient !== nutrient ? (
              <>
                The bundled sample only covers{" "}
                {household?.members?.find((m) => m.member_id === payload.member_id)?.name || payload.member_id} ·{" "}
                {payload.meal} · {payload.target_nutrient}, so these cards do not match the selection above.
                They change with it once the recommender is connected.
              </>
            ) : (
              <>Sample results. The recommender replaces them without this page changing.</>
            )}
          </span>
        ) : null}

        <div className="rec-cards">
          {results.map((item, index) => (
            <RecipeCard
              key={item.recipe_id}
              item={item}
              rank={index + 1}
              nutrientLabel={nutrientLabel}
              onOpen={() => onNavigate(`#/cook/${item.recipe_id}?n=${nutrient}`)}
            />
          ))}
        </div>

        {/* An empty list and a request still in flight look the same in the data,
            and saying "nothing to show" during a cold start is simply wrong. */}
        {!payload ? <WakingNotice what="the recommendations" /> : null}

        {payload && !results.length ? (
          <Card>
            <span style={{ fontSize: 13.5, color: C.subtext }}>
              Nothing to show for {member?.name} at {meal.toLowerCase()} yet.
            </span>
          </Card>
        ) : null}

        <BlockedList blocked={payload?.blocked} />

        {results.length ? (
          <span style={{ fontSize: 11.5, color: C.muted, lineHeight: 1.6 }}>
            Top picks use {listNames(results.slice(0, 2).map((r) => r.name))} as examples; every figure on a
            card says whether it was measured or estimated.
          </span>
        ) : null}
        </>
        ) : null}
      </main>
    </div>
  );
}
