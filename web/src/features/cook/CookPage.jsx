import { useEffect, useMemo, useState } from "react";
import { C } from "../../shared/theme/colors";
import { getHousehold, getRecipe, getSeedRecipes, getSuggestions } from "../../shared/services/api/client";
import { getCurrentReviewVersion } from "../../shared/services/api/contentReview";
import { appliedEnhancement } from "../../shared/services/api/enhancements";
import { applyReview } from "../review/reviewStore";
import AiPanel from "./AiPanel";
import IngredientsPanel from "./IngredientsPanel";
import NutrientHeadline from "./NutrientHeadline";
import DataTrace from "./DataTrace";
import AdjustedRecipe from "./AdjustedRecipe";
import NutritionPanel from "./NutritionPanel";
import StepsPanel from "./StepsPanel";
import RecipePicker from "../recipes/RecipePicker";
import WakingNotice from "../../shared/components/WakingNotice";
import { Card, Chip, RuleChip, SourceBadge, SourceLink } from "./bits";
import { pickFocusNutrient } from "./focusNutrient";
import { isRewritten } from "./rewritten";
import { alignSteps } from "./adjustedSteps";
import { headlineKicker, pickHeadlineRule, statusOf } from "./ruleStatus";
import TopNav, { NAV_RESPONSIVE } from "../../shared/components/TopNav";
import ProfileStrip from "../../shared/components/ProfileStrip";

const RESPONSIVE = NAV_RESPONSIVE + `
.cook-grid { display: grid; gap: 18px; grid-template-columns: minmax(0, 320px) minmax(0, 1fr) minmax(0, 330px); align-items: start; }
.cook-hero { display: grid; gap: 18px; grid-template-columns: minmax(0, 1fr) minmax(0, 420px); align-items: stretch; }
.rule-row > summary::-webkit-details-marker { display: none; }
.rule-row > summary:hover { opacity: 0.85; }
.rule-row .chev { transition: transform 150ms ease; }
.rule-row[open] .chev { transform: rotate(90deg); }
@media (max-width: 1100px) {
  .cook-grid { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .cook-grid > :nth-child(3) { grid-column: 1 / -1; }
}
@media (max-width: 760px) {
  .cook-grid, .cook-hero { grid-template-columns: minmax(0, 1fr); }
  .cook-grid > :nth-child(3) { grid-column: auto; }
}
`;

// A row inside the rules card rather than a card of its own. Two cards in the
// hero said the same thing twice: what changed belongs to the rewrite's own
// card at the foot of the page, and all the hero has to do is say which recipe
// the rules above were judged against, and offer the way down to it.
//
// The sentence is only told where it says something a reader cannot see. With
// the rewrite laid over the steps, the rules and the steps are the same text
// and naming the difference invents one; where alignSteps gave up and the
// published steps are what is on screen, it is the only thing saying the
// verdicts above belong to a different version of the recipe.
function CheckedAgainstRewrite({ onShow, stepsShown }) {
  return (
    <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
      <button
        type="button"
        onClick={onShow}
        style={{
          border: "none",
          borderRadius: 8,
          padding: "6px 11px",
          background: C.accent,
          color: C.white,
          fontSize: 12,
          fontWeight: 700,
          cursor: "pointer",
          whiteSpace: "nowrap",
        }}
      >
        See what changed
      </button>
      {stepsShown ? null : (
        <span style={{ flex: 1, minWidth: 150, fontSize: 11, color: C.subtext, lineHeight: 1.5 }}>
          These rules read the approved rewrite, not the steps below.
        </span>
      )}
    </div>
  );
}

function HeadlineRuleCard({ rule, rewritten, stepsShown, onShowChanges }) {
  if (!rule) return null;
  const status = statusOf(rule);
  return (
    <Card style={{ background: status.bg, border: "none", display: "grid", gap: 8, alignContent: "start" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <span style={{ fontSize: 12, fontWeight: 700, color: status.color, letterSpacing: 0.3 }}>
          {headlineKicker(rule)}
        </span>
        <RuleChip rule={rule} />
      </div>
      <span style={{ fontSize: 16, fontWeight: 700, color: C.navy, lineHeight: 1.3 }}>{rule.name}</span>
      <p style={{ margin: 0, fontSize: 13, color: C.text, lineHeight: 1.6 }}>{rule.why}</p>
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <span style={{ fontSize: 11.5, fontWeight: 700, color: status.color }}>{status.label}</span>
        <SourceLink href={rule.source_url} />
      </div>
      {rewritten ? <CheckedAgainstRewrite onShow={onShowChanges} stepsShown={stepsShown} /> : null}
    </Card>
  );
}

function SummaryCard({ summary, reviewed, rewritten, stepsShown, onShowChanges }) {
  // Long by design now: covering every rule is worth more than fitting in a
  // fixed box, so the box gives way instead of the content.
  const [open, setOpen] = useState(false);
  if (!summary?.text) return null;
  const long = summary.text.length > 260;
  return (
    <Card style={{ background: C.accentLight, border: "none", display: "grid", gap: 8, alignContent: "start" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <span style={{ fontSize: 12, fontWeight: 700, color: C.accentDark, letterSpacing: 0.3 }}>
          WHAT MATTERS HERE
        </span>
        {(summary.rule_ids || []).map((id) => (
          <Chip key={id} color={C.accent} bg={C.white}>
            {id}
          </Chip>
        ))}
      </div>
      <p
        style={{
          margin: 0,
          fontSize: 13.5,
          color: C.text,
          lineHeight: 1.65,
          ...(long && !open
            ? { display: "-webkit-box", WebkitLineClamp: 4, WebkitBoxOrient: "vertical", overflow: "hidden" }
            : {}),
        }}
      >
        {summary.text}
      </p>
      {long ? (
        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          style={{
            justifySelf: "start",
            border: "none",
            background: "transparent",
            padding: 0,
            color: C.accentDark,
            fontSize: 11.5,
            fontWeight: 700,
            cursor: "pointer",
          }}
        >
          {open ? "Show less" : "Read all of it"}
        </button>
      ) : null}
      <span style={{ fontSize: 11, color: C.subtext }}>
        {reviewed
          ? "Approved by a reviewer."
          : summary.source === "local"
            ? "Written from every rule that applies to this recipe."
            : "Taken straight from the rules that apply to this recipe."}
      </span>
      {rewritten ? <CheckedAgainstRewrite onShow={onShowChanges} stepsShown={stepsShown} /> : null}
    </Card>
  );
}

function ReviewFlag({ rules }) {
  const flagged = rules.filter((r) => r.status === "needs_review");
  if (!flagged.length) return null;
  return (
    <Card style={{ background: C.coralLight, border: "none", display: "grid", gap: 6 }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <span style={{ fontSize: 12, fontWeight: 700, color: C.coral }}>FOR THE REVIEWER</span>
        {flagged.map((rule) => (
          <RuleChip key={rule.rule_id} rule={rule} />
        ))}
      </div>
      {flagged.map((rule) => (
        <p key={rule.rule_id} style={{ margin: 0, fontSize: 12.5, color: C.text, lineHeight: 1.6 }}>
          {rule.engine_action}
        </p>
      ))}
      <span style={{ fontSize: 11, color: C.subtext }}>
        Shown here for the demo. In the product this sits in the review console, not in the cook screen.
      </span>
    </Card>
  );
}

export default function CookPage({ recipeId, focusNutrient, onNavigate }) {
  const [recipe, setRecipe] = useState(null);
  const [household, setHousehold] = useState(null);
  const [suggestions, setSuggestions] = useState(null);
  // The reviewer-corrected version of this recipe's text, or null. Held in
  // state because both the recipe and the suggestions have to be read through
  // it, and the two arrive from different requests.
  const [reviewVersion, setReviewVersion] = useState(null);
  // The approved AI rewrite of this recipe, or null. A separate thing from
  // reviewVersion: that one is a reviewer correcting our own text, this one is
  // a model proposing a different recipe and a reviewer agreeing to part of it.
  const [adjusted, setAdjusted] = useState(null);
  // Whether the rewrite card is open. Here rather than in the card because the
  // banner in the hero opens it, and both have to agree on one answer.
  const [showAdjusted, setShowAdjusted] = useState(false);
  const [loading, setLoading] = useState(true);
  const [servings, setServings] = useState(4);
  const [activeTab, setActiveTab] = useState("Steps");
  const [favorite, setFavorite] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const [seed, setSeed] = useState([]);

  useEffect(() => {
    // The list of seed recipes, for the tab strip. Its own effect because it
    // does not depend on which recipe is open, and a failure here must not
    // stop the recipe from rendering.
    let cancelled = false;
    getSeedRecipes()
      .then((data) => !cancelled && setSeed(data.results || []))
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    // The page is keyed on recipeId in App, so it remounts with fresh state
    // when the recipe changes. This effect only fetches.
    let cancelled = false;

    // The reviewed version comes from the server now, so it is fetched with
    // the recipe rather than read out of this browser's storage. A failure
    // here must not blank the recipe: no review simply means the model's own
    // output, which is what an unreviewed recipe shows anyway.
    Promise.all([
      getRecipe(recipeId),
      getHousehold(),
      getCurrentReviewVersion(recipeId).catch(() => null),
      // Most recipes have no approved rewrite, and one that fails to load must
      // not take the recipe down with it: the recipe as published is still the
      // recipe.
      appliedEnhancement(recipeId).catch(() => null),
    ]).then(([recipeData, householdData, reviewData, adjustedData]) => {
      if (cancelled) return;
      const version = reviewData?.version || null;
      const reviewed = recipeData
        ? applyReview(recipeData, null, version)
        : { recipe: recipeData };
      setReviewVersion(version);
      setAdjusted(adjustedData?.enhancement || null);
      setRecipe(reviewed.recipe);
      setHousehold(householdData);
      setServings(recipeData?.servings || 4);
      setLoading(false);
    });

    return () => {
      cancelled = true;
    };
  }, [recipeId]);

  useEffect(() => {
    if (!recipe) return undefined;
    let cancelled = false;
    const ruleIds = (recipe.matched_rules || []).map((r) => r.rule_id);
    getSuggestions(recipe.recipe_id, "maya", ruleIds).then((data) => {
      if (cancelled) return;
      // A reviewer's wording wins over whatever the backend just produced.
      setSuggestions(applyReview(recipe, data, reviewVersion).payload);
    });
    return () => {
      cancelled = true;
    };
  }, [recipe, reviewVersion]);

  // Testers press this when they want to see what the model writes now; it
  // never changes what anyone else sees, because only reviewed text does that.
  const regenerate = () => {
    if (!recipe || regenerating) return;
    setRegenerating(true);
    const ruleIds = (recipe.matched_rules || []).map((r) => r.rule_id);
    getSuggestions(recipe.recipe_id, "maya", ruleIds, { refresh: true })
      .then(setSuggestions)
      .finally(() => setRegenerating(false));
  };

  const member = household?.members?.[0];

  // An approved rewrite is this recipe's advice, so our own rule matches come
  // off the screen rather than sitting beside it saying the same thing in the
  // imperative. See rewritten.js for why the page contradicted itself without
  // this.
  const rewritten = isRewritten(adjusted);

  const focus = useMemo(
    () => pickFocusNutrient(recipe, member, focusNutrient),
    [recipe, member, focusNutrient]
  );

  // The card at the top follows the nutrient the headline is about, so the
  // rule shown is the one that moves what this member actually needs.
  // Only used when there is no summary to show; the summary covers every rule.
  const headlineRule = useMemo(
    () => pickHeadlineRule(recipe?.matched_rules || [], focus?.row?.nutrient),
    [recipe, focus]
  );

  // The ingredient lines a rule points at.
  const highlightLineIds = useMemo(() => {
    const ids = new Set();
    (recipe?.matched_rules || []).forEach((rule) => {
      if (rule.applies_to?.type === "ingredients") {
        (rule.applies_to.line_ids || []).forEach((id) => ids.add(id));
      }
    });
    return [...ids];
  }, [recipe]);

  // The rewritten steps in this recipe's own structure, so the steps panel can
  // show the recipe a cook is meant to follow rather than the one it replaced.
  // null where the rewrite and the recipe are not step-for-step: see
  // adjustedSteps.js, which would rather show nothing than line up the wrong
  // two steps.
  const alignedSteps = useMemo(
    () =>
      rewritten
        ? alignSteps(recipe?.steps, adjusted?.recipe?.steps, adjusted?.change_log)
        : null,
    [rewritten, recipe, adjusted]
  );

  const revealAdjusted = () => {
    setShowAdjusted(true);
    // Opening it is not enough: on a wide screen the card is in the third
    // column and on a narrow one it is far down the page.
    requestAnimationFrame(() => {
      document.getElementById("adjusted-recipe")?.scrollIntoView({
        behavior: "smooth",
        block: "center",
      });
    });
  };

  if (loading) {
    return <WakingNotice what="the recipe" />;
  }

  if (!recipe) {
    return (
      <div style={{ padding: 48, textAlign: "center", display: "grid", gap: 12, justifyItems: "center" }}>
        <p style={{ margin: 0, color: C.text, fontSize: 15 }}>No recipe with the id “{recipeId}”.</p>
        <button
          type="button"
          onClick={() => onNavigate(`#/cook/falafel-001`)}
          style={{
            padding: "10px 16px",
            borderRadius: 10,
            border: "none",
            background: C.accent,
            color: C.white,
            fontSize: 13,
            fontWeight: 700,
            cursor: "pointer",
          }}
        >
          Open the falafel
        </button>
      </div>
    );
  }

  return (
    <div style={{ minHeight: "100vh", background: C.bg, paddingBottom: 40 }}>
      <style>{RESPONSIVE}</style>

      {/* Cook mode is reached from a recipe rather than from the bar, so the
          subtitle says where you are and the Recipes tab stays marked. The
          picker rides along because switching recipe is the thing you do most
          on this screen; Review moved into the bar. */}
      <TopNav onNavigate={onNavigate} subtitle="Cook mode">
        <RecipePicker
          items={seed}
          currentId={recipe.recipe_id}
          onPick={(id) => onNavigate(`#/cook/${id}`)}
          onBrowseAll={() => onNavigate("#/recipes")}
        />
        <SourceBadge payload={recipe} />
      </TopNav>

      <main style={{ maxWidth: 1320, margin: "0 auto", padding: "18px 20px", display: "grid", gap: 18 }}>
        <div className="cook-hero">
          <Card style={{ display: "grid", gap: 10, alignContent: "start" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
              <h1
                style={{
                  margin: 0,
                  fontFamily: "Fraunces, serif",
                  fontSize: 28,
                  fontWeight: 600,
                  color: C.navy,
                  lineHeight: 1.15,
                }}
              >
                {recipe.name}
              </h1>
              <Chip color={C.accent} bg={C.accentLight}>
                {recipe.meal}
              </Chip>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <Chip color={C.subtext} border={C.border}>
                {recipe.time_min} min
              </Chip>
              <Chip color={C.subtext} border={C.border}>
                {recipe.servings} servings
              </Chip>
              {(recipe.tags || []).map((tag) => (
                <Chip key={tag} color={C.subtext} bg={C.skyLight}>
                  {tag.replace(/_/g, " ")}
                </Chip>
              ))}
            </div>
            <NutrientHeadline focus={focus} memberName={member?.name || "this member"} />
            <ProfileStrip
              compact
              ingredientNames={(recipe.ingredients || []).map((line) => line.name)}
            />
          </Card>

          <div style={{ display: "grid", gap: 18, alignContent: "start" }}>
            {/* One card. Our own rules are what it says, judged against the
                rewrite where there is one; the rewrite's own card at the foot
                of the page is what changed, and the row inside this one is the
                way down to it. */}
            {suggestions?.summary?.text ? (
              <SummaryCard
                summary={suggestions.summary}
                reviewed={suggestions.source === "reviewed"}
                rewritten={rewritten}
                stepsShown={Boolean(alignedSteps)}
                onShowChanges={revealAdjusted}
              />
            ) : (
              <HeadlineRuleCard
                rule={headlineRule}
                rewritten={rewritten}
                stepsShown={Boolean(alignedSteps)}
                onShowChanges={revealAdjusted}
              />
            )}
            <ReviewFlag rules={recipe.matched_rules || []} />
          </div>
        </div>

        <div className="cook-grid">
          <div style={{ display: "grid", gap: 18 }}>
            <IngredientsPanel
              recipe={recipe}
              servings={servings}
              onServingsChange={setServings}
              highlightLineIds={highlightLineIds}
            />
            <NutritionPanel recipe={recipe} memberName={member?.name} />
            <DataTrace recipe={recipe} />
          </div>

          <StepsPanel
            recipe={recipe}
            activeTab={activeTab}
            onTabChange={setActiveTab}
            aligned={alignedSteps}
            focusNutrient={focus?.row?.nutrient}
          />

          {/* The rewrite sits under the panel that explains the recipe rather
              than above the steps. Opened it is the longest thing on the page,
              and the steps are what somebody came to read. */}
          <div style={{ display: "grid", gap: 18, alignContent: "start" }}>
            <AiPanel
              recipeId={recipe.recipe_id}
              memberId={member?.member_id || "maya"}
              payload={suggestions}
              loading={!suggestions}
              onRegenerate={regenerate}
              regenerating={regenerating}
            />
            <AdjustedRecipe
              id="adjusted-recipe"
              adjusted={adjusted}
              open={showAdjusted}
              onToggle={() => setShowAdjusted((value) => !value)}
              stepsShown={Boolean(alignedSteps)}
            />
          </div>
        </div>

        <Card
          style={{
            display: "flex",
            alignItems: "center",
            gap: 16,
            flexWrap: "wrap",
            justifyContent: "space-between",
          }}
        >
          <span style={{ fontSize: 13, color: C.subtext }}>
            {recipe.steps.length} steps · {recipe.time_min} min · {servings} servings
          </span>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <button
              type="button"
              onClick={() => setFavorite((v) => !v)}
              style={{
                padding: "9px 14px",
                borderRadius: 10,
                border: `1px solid ${favorite ? C.coral : C.border}`,
                background: favorite ? C.coralLight : C.white,
                color: favorite ? C.coral : C.subtext,
                fontSize: 12.5,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              {favorite ? "♥ Saved" : "♡ Add to favorites"}
            </button>
          </div>
        </Card>
      </main>
    </div>
  );
}
