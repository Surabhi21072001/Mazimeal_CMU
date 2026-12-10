# API reference

Every HTTP surface this product has, what it takes, what it returns, and what
an account is needed for. Written for whoever changes one of them next — in
particular the recipe-optimizer work, which owns the rules engine mounted at
`/rules`.

Production: `https://mazimeal-api.onrender.com` (Render, free plan, so the
first request after idle takes ~30 s to wake).
Health: `GET /api/health` → `{"status":"ok","repo":"supabase","provider":"template","rules_engine":"/rules","model":null}`

This is the only endpoint document. **Payload shapes** follow the endpoint
tables, with a real response for each.

---

## Three things serve the browser, not one

| Who | How it is reached | What it owns |
|---|---|---|
| `api/app/` | `https://mazimeal-api.onrender.com/api/*` | Recipes with their matched rules, the suggestion text, the review records, the rules admin |
| `scripts/api.py` | the same host, under `/rules/*` | The rules engine's own API. A separate FastAPI app mounted into the same process |
| Supabase | the browser calls PostgREST directly with the publishable key | The household tables, the planner, and the recommender's functions |

One process serves the first two. `api/app/main.py` mounts the second with
`app.mount("/rules", rules_api.app)`, which means one cold start instead of two
and no network hop when this app asks the engine a question — it imports
`recipe_facts`, `detect_rules` and `evaluate_rules` and calls them with a
psycopg connection.

**If you change the engine's function signatures, the backend breaks silently
at import time, not in a test.** The three it calls in-process are:

```python
recipe_facts.facts_for(conn, recipe_id, ...)
detect_rules.detect(conn, facts, ...)
evaluate_rules.evaluate(conn, ...)
```

Keep their keyword arguments defaulted and new return keys additive, and
nothing here has to change.

---

## `/api/*` — this repository's backend

**Auth** is one of three:

- **open** — no token. Reading the rules and the recipes needs no account:
  they are published research with their sources, already on every screen.
- **signed-in** — a verified Supabase access token in `Authorization: Bearer`.
  Fails with 401 and `{"error":"no_token"}` or a signature/expiry error.
- **reviewer** — signed in *and* on the reviewer list. A signed-in non-reviewer
  gets **403** `{"error":"not_an_admin","email":…}`, not 401, so retrying with
  a fresh login is pointless. The list is `MAZI_ADMIN_EMAILS` (environment,
  which no request can change) ∪ the `app_admins` table (which the admin
  screen edits). It is keyed by email and checked per request, so a grant can
  precede the person's signup.

🍽 marks the endpoints whose output changes when the rules engine changes.

### Recipes and generated text

| | Endpoint | Auth | Input | Returns |
|---|---|---|---|---|
| 🍽 | `GET /api/recipes/{recipe_id}` | open | `?all` | The recipe: ingredients, `nutrition_per_serving`, steps, and `matched_rules` — each with `rule_id`, `rule_category`, `status`, `applies_to`, evidence tier and source. Plus `source` (`supabase` or `fixtures`). `matched_rules` is the cook-facing set; `?all=true` adds the hidden categories. 404 `recipe_not_found` |
| 🍽 | `POST /api/recipes/{recipe_id}/suggestions` | open | `{member_id?, rule_ids?}`, `?refresh=true` to rewrite | `{suggestions[], summary, source, model, generated_in_ms, disclaimer}`. `source` is `reviewed`, `cache`, `local` or `template`. Reviewed text wins over anything a model would write now |
| 🍽 | `GET /api/recipes/{recipe_id}/review` | open | — | `{recipe_id, version}` — the reviewed version a cook should see, or `version: null`. Open on purpose: a correction only its author can see is the thing this replaced |
| 🍽 | `POST /api/recipes/{recipe_id}/evaluate` | signed-in | `EvaluateBody`: `member_id?`, `meal_context?`, `conditions?`, `medications?`, `supplements?`, `goals?`, `activity_level?`, `life_stage?`, `equipment?` | The rules that fire for this recipe *for this person and meal*. All fields optional; an empty body evaluates the recipe alone. `null` and `[]` differ on purpose: `null` is "did not say", `[]` is "there are none" |
| | `POST /api/recipes/{recipe_id}/ask` | open | `{question, member_id?}` | A grounded answer about one recipe, refused when the question strays. Not cached, not reviewed |
| | `GET /api/seed-recipes` | open | — | The recipe list the team works against |
| | `GET /api/household` | open | — | One household and its members with their nutrient targets |
| | `GET /api/recommendations` | open | `?member_id&meal&target_nutrient&limit` | Ranked meals for one member |
| | `GET /api/health` | open | — | Which repo, provider and model are live |
| | `POST /api/cache/clear` | open | — | Drops the suggestion cache. Exists for the model comparison. Unauthenticated, which is worth closing before there is anything expensive behind it |

### Content review — the reviewer's decisions

A decision is an append-only row in `recipe_content_versions`, **including
"confirmed, nothing changed"**, because an absence of rows cannot be told apart
from an absence of reviewers.

| | Endpoint | Auth | Input | Returns |
|---|---|---|---|---|
| 🍽 | `GET /api/review/content/{recipe_id}` | reviewer | — | `{record, payload, fingerprint, reviewer}`. Writes version 1 if the recipe has never been opened, from the same payload the suggestions endpoint serves — the server produces the baseline rather than accepting one, because it is what every later diff is read against |
| 🍽 | `POST /api/review/content/{recipe_id}` | reviewer | `{outcome, suggestions?, summary?, rules_removed?, status_overrides?, position_overrides?, headline_rule_id?, not_optimizable?, tags[], note?}` | `{record, reviewer}`. `outcome` is one of `confirmed_unchanged`, `edited`, `rejected`, `reverted_to_original`. **Every other field is optional and a field left out is inherited from the current version, not cleared** — two reviewers on one recipe must not undo each other by omission. No `reviewer` field: it comes from the token |
| | `GET /api/review/content-stats` | reviewer | — | How many recipes have been reviewed, and the unchanged rate |

`rules_removed` means "this rule does not apply to **this** recipe". It never
touches the rule itself, which belongs to the research database and applies to
400 other recipes.

### Rewritten recipes — the pipeline's output, and what a person did with it

A rewrite changes the recipe itself rather than adding a tip beside it: the
garlic crushed before the heat, the lemon juice added and worked into a step.
It is produced by `pipeline/`, which calls a hosted model, and it is a
**proposal** until a reviewer approves it — the pipeline has no human stage and
its governance checks accounting and that quoted text is real, not whether a
technique is adequate. For how that pipeline works and which file does what,
read [ARCHITECTURE.md](ARCHITECTURE.md#path-b--the-ai-optimizer); this section
is the HTTP surface over it.

Two recipes are kept apart on every row. `recipe` is what the model proposed
and is never edited; `applied` is what a person approved, rebuilt server-side
from the original and the changes they ticked. A rule in `rule_ids` but not in
`applied_rule_ids` was proposed and refused.

| | Endpoint | Auth | Input | Returns |
|---|---|---|---|---|
| | `GET /api/recipes/{recipe_id}/enhancement` | open | — | The one approved rewrite, or `null`. **Trimmed**: no email addresses, no unapproved proposal, no governance reports — this route needs no account, and the full record names who uploaded and who approved. Returns the approved rewrite that has not been superseded. Read by the cook screen, which shows the approved changes before and after with the rules behind them |
| 🍽 | `GET /api/review/enhancements` | reviewer | — | `{pending[], reviewer}` — everything still undecided, oldest first |
| 🍽 | `GET /api/review/enhancements/capability` | reviewer | `?recipe_id=` | `waiting_for_review` is the undecided rewrite blocking a run, or `null`. Whether a run is possible and why not, what a press costs (~130s, ~25k tokens), what this recipe has already been rewritten by, and the two unattended options with the reason they are off |
| 🍽 | `POST /api/review/enhancements/{recipe_id}` | reviewer | the pipeline's JSON file | `{enhancement, uploaded_by}`. **409 `already_waiting_for_review`** when this recipe already has an undecided rewrite: one waits per recipe, and deciding it either way clears the way. Otherwise verified against this recipe's own rows first: every original line must survive or be named as the text a change replaced, every `text_after` must really be in the rewrite, every `text_before` must really have been in ours, every cited rule must exist. A refusal lists **every** problem, because whoever uploads a file did not write it |
| 🍽 | `POST /api/review/enhancements/{recipe_id}/run` | reviewer | — | **409 `already_waiting_for_review`** before anything is spent when this recipe has an undecided rewrite. Starts a run and returns a `run_id` at once. One measured run took 123 seconds and another 69, so the screen polls rather than holding a request open. One run at a time |
| 🍽 | `GET /api/review/enhancements/runs/{run_id}` | reviewer | — | `{status, stage, stage_number, stages[], elapsed_seconds, enhancement_id, error, problems[]}`. The stages are the pipeline's own three, driven one at a time. Progress is kept only while the run happens, so a restarted host answers `unknown_run` — the rewrite itself either reached the queue or did not. `status` is `failed` for two different endings: a breakage, and **`error: "no_changes_proposed"`**, which means the model proposed nothing — the rules it was given are already satisfied, or the pipeline's governance refused every draft. Nothing is stored either way, and the screen shows the second as an outcome, not a breakage |
| 🍽 | `GET /api/review/enhancements/{recipe_id}` | reviewer | — | Every rewrite of one recipe, newest first, decided or not. Each carries `superseded` and `withdrawn`: approved is not the same as read by a cook |
| 🍽 | `POST /api/review/enhancements/{enhancement_id}/withdrawal` | reviewer | `{note?}` | Takes the approved rewrite off the cook screen, so cooks read the original recipe again and the recipe can be rewritten afresh. **Not an undo**: `outcome`, `reviewer` and `decided_at` stay as decided and the row gains `withdrawn_at`/`withdrawn_by` from the token. The `note` is appended to the reviewer's own, never replacing it. 409 `not_a_live_approved_rewrite` for anything else - rejected, undecided, already withdrawn, already replaced |
| 🍽 | `POST /api/review/enhancements/{enhancement_id}/decision` | reviewer | `{outcome, note?, accepted?, extras?}` | `outcome` is `applied` or `rejected`. `accepted` is the change positions to apply and `extras` the unattached additions to keep; **left out means all of them**. Approving none of the changes is refused — that is a rejection. No `reviewer` field: an approval is what lets a rewrite reach a cook, so the browser must not name who gave it. An approval **replaces** this recipe's currently approved rewrite rather than being refused: the old row keeps its own `outcome`, `reviewer` and `decided_at` and gains `superseded_at`/`superseded_by`, and the response's `replaced` lists what stepped aside. A decision is still written once - changing your mind means running again, or withdrawing |

One recipe has at most one approved rewrite, enforced by a partial unique
index. Approving a second needs the first rejected.

`extras` are lines the rewrite added that no change cites. They are offered
rather than dropped: the first real run added a bare `breadcrumbs` ingredient,
and that was right — the source recipe's step 3 used breadcrumbs its ingredient
list never had.

Nutrition is deliberately **not** verified and the stored `checks` say so. An
added ingredient changes the figures and nothing recomputes `recipe_nutrition`,
so the numbers beside a rewrite are the original recipe's.

`checks.numbers_changed` names every change that dropped a quantity or a
timing. The pipeline forbids the Chef from touching either — its own ideas go
in `adaptation_notes`, which are never applied — but nothing in the pipeline
enforces that, and a lost number is invisible in a diff of two long steps. It
is **reported, not refused**: the rest of the rewrite is still worth reviewing,
and a refusal would throw it away. Each entry carries the cited rules, both
lines, and the numbers the rewrite does not carry. Records uploaded before this
check existed have no key at all, which the screen shows as a missing row
rather than a clean one.

### Nutrition review — whether the numbers can be right

| Endpoint | Auth | Input | Returns |
|---|---|---|---|
| `GET /api/review/nutrition` | open | — | The queue, with each recipe's disagreement between stored and computed values |
| `GET /api/review/nutrition/{recipe_id}/history` | open | — | Every verdict recorded for one recipe |
| `POST /api/review/nutrition/{recipe_id}` | signed-in | `{verdict, reason?}` | The row written. Neither the ratio nor the reviewer comes from the body: both are taken from the database and the token, so a verdict always records what was actually on screen and who actually decided |

### Rules admin

Reading is open — published research. Proposing a change needs an account.
Approving one needs to be a reviewer.

| | Endpoint | Auth | Input | Returns |
|---|---|---|---|---|
| 🍽 | `GET /api/admin/rules` | open | `?q&category&status&reach=reachable\|unreachable&active&limit` | `{count, items, categories}`. `reach` is the useful one: `unreachable` lists the rules that can never fire because no ingredient carries their trigger code |
| 🍽 | `GET /api/admin/rules/{rule_id}` | open | — | One rule in full. 404 `no_such_rule` |
| | `GET /api/admin/rules/summary` | open | — | Counts by category, status and reach |
| | `GET /api/admin/rules/next-id` | open | `?category` | The next free `rule_id`; the prefix follows the category |
| 🍽 | `GET /api/admin/codes` | open | `?field=trigger_code\|target_code\|action_code&q` | The code vocabulary with what each code reaches |
| 🍽 | `POST /api/admin/codes` | signed-in | `{code, code_type?, display_name, description?}` | A new word for the vocabulary. Safe to be unreviewed: no ingredient carries the new code yet, so no rule naming it can fire |
| | `GET /api/admin/rule-requests` | reviewer | `?status&limit` | The queue of proposed rule changes |
| | `POST /api/admin/rule-requests` | signed-in | `{kind, rule_id, proposed, note?}` | A proposal. No `submitted_by`: the author comes from the token. A client-supplied author on an audit record is not an author |
| 🍽 | `POST /api/admin/rule-requests/{request_id}/decide` | reviewer | `{approve, note?}` | Approving writes the change to `business_rules`, which changes what fires on every recipe |

### Accounts

| Endpoint | Auth | Input | Returns |
|---|---|---|---|
| `GET /api/admin/me` | signed-in | — | Who the server thinks is calling, and whether they are a reviewer. The admin page asks before it renders |
| `GET /api/profile/me` | signed-in | — | The signed-in person's own profile, keyed on the token rather than a uuid in a query string |
| `GET /api/admin/people` | reviewer | — | The reviewer list, both sources, and which entries can be revoked |
| `POST /api/admin/people` | reviewer | `{email, note?}` | Grants review access. No `granted_by`: it comes from the token |
| `DELETE /api/admin/people/{email}` | reviewer | — | Revokes it. An address in `MAZI_ADMIN_EMAILS` cannot be revoked by a request |

---

## Payload shapes

Four shapes carry almost everything. Every example below is a real response,
trimmed; `api/fixtures/*.json` holds complete ones you can read offline.

### A matched rule

**Which recipe these are about.** Where a recipe has an approved rewrite, the
rules are evaluated against *that* text, not the published steps. This is not a
nicety: the AI pipeline loads only

```sql
WHERE is_active = TRUE AND automation_status = 'recipe_safe'
  AND rule_category IN ('bioavailability', 'food_synergy')
```

which is **20 of the 54 active rules**. Every `inhibitor` rule (12) and every
`glycemic` rule (15) is invisible to it, as are the `conditional` and
`instruction_only` bio and synergy rules, so after a rewrite the engine is
still the only thing that has judged them — the pipeline's evaluation scored
exactly those 20. Four inhibitor rules are marked `do_not_automate`, which the
engine turns into `needs_review`: a reviewer sees them and a cook never does.

**Which of them a cook is shown.** Narrower again, and for a product reason
rather than a technical one. The agreement with the client scores a recipe on
its bioavailability and synergy rules — the two columns in the answer key the
pipeline's evaluation is marked against — so `glycemic` rules do not reach the
cook screen. They are a different job: portion and blood-sugar management
belong to planning a day's meals, not to rewriting one recipe. They were also
the loudest thing on the screen, and the least informative: across 24 live
recipes GLY-002 alone was `not_satisfied` on 18, always asking for the same
change. Inhibitor rules stay, because they are the one category the AI never
loads and their job is to say what a rewrite costs.

The filter is `app/cook_scope.py`, applied at the three endpoints that produce
cook-facing text — the recipe, its suggestions, and the content-review record
that has to be the same words. `MAZI_COOK_HIDDEN_CATEGORIES` changes the list
without a deploy (default `glycemic`, empty shows everything), and
`GET /api/recipes/{id}?all=true` serves every rule the engine decided, so what
the scope hides can still be read. Measured: falafel 19 rules → 13, Japanese
Mum's Chicken 8 → 3, and across 24 recipes the `not_satisfied` count falls from
20 to 2 — which is the honest number, because on the categories the client
cares about the engine can decide only BIO-002, BIO-003 and BIO-011 and returns
`advisory` for the other 22 it meets.

Reading the published steps instead made the engine judge a recipe nobody was
cooking. On falafel it went on reporting BIO-002 as `not_satisfied` — "crush
the garlic and rest it" — above an approved rewrite whose first change does
exactly that. Evaluated against the rewrite, it reports `satisfied` and the
contradiction is gone without silencing either side. Measured: on six recipes
with no rewrite the rule list and every status are byte-identical either way;
on falafel exactly one status moves and no rule appears or disappears.

**What this does not catch.** Which rules are candidates at all comes from the
rule codes tagged on each `recipe_ingredients` row. A rewrite's own ingredient
lines are not tagged, so a rule that only a *new* ingredient would trigger
cannot be detected here — an inhibitor arriving with an added ingredient would
be missed. That is a recorded decision rather than an oversight, with what it
costs measured and the layered fix designed, under "An approved rewrite's new
ingredients do not trigger rules" in [DATA.md](DATA.md). The reviewer is what
stands in for it, which is why the review screen offers each unattached
addition as its own item to accept or refuse.

The important field is `applies_to`. A rule list alone is not enough: without
it the cook screen cannot highlight the ingredient inside a step, cannot put
the "Key Step" badge on the right row, and cannot show a synergy card against
the pair that caused it.

```json
{
  "rule_id": "BIO-002",
  "name": "Crush garlic and rest before heating",
  "status": "not_satisfied",
  "automation_status": "recipe_safe",
  "evidence_tier": "B",
  "target_code": "CMP_ALLICIN",
  "target_nutrient": "allicin formation",
  "applies_to": {
    "type": "ingredients",
    "line_ids": ["1921a006-3773-4a15-811e-61ef1e077d69"],
    "step_numbers": [2]
  },
  "engine_action": "When garlic is cooked, place crushing/mincing before a short rest, then add later or cook gently.",
  "why": "Tissue disruption lets alliinase convert alliin to allicin; heat can inactivate alliinase",
  "source_url": "https://pubmed.ncbi.nlm.nih.gov/11160543/"
}
```

`status` is what the recipe already does about the rule — `not_satisfied` is a
change worth making, `satisfied` is something already working in the cook's
favour, and the suggestion text orders them that way. `line_ids` are
`recipe_ingredients.line_id` uuids, not positions.

`step_numbers` is **approximate**: a rule marks the steps whose text names the
ingredient it fired on, and marks nothing when the method never names it
("remaining marinade ingredients"). A wrong mark costs more than a missing one.
The exact version needs the engine to say which step it means.

### A nutrition number

Every one of them carries where it came from, because that is this project's
answer to the client's worry about invented numbers:

```json
{
  "nutrient": "Energy",
  "label": "Calories",
  "value": 464.2,
  "unit": "kcal",
  "source": "published",
  "confidence": 1.0,
  "published_value": 464.2,
  "derived_value": 183.4,
  "derived_over_published": 0.4,
  "pct_of_target": null,
  "top_sources": []
}
```

`published` is the value the dataset states for the recipe; `derived` is
computed from ingredient grams times USDA values per 100 g. Both are kept
because disagreement between them is the signal: the 0.4 above says the
ingredients account for well under half the stated calories, which is a
gram-weight problem rather than a calorie one. Energy is the only nutrient with
both values for every recipe, which is why the nutrition review queue is built
on that one ratio.

### A recommendation

```json
{
  "recipe_id": "souvlaki-002",
  "name": "Chicken Souvlaki",
  "meal": "Lunch",
  "kcal_per_serving": 811.8,
  "time_min": 60,
  "tags": ["weeknight"],
  "score": 91.2,
  "nutrient_contribution": {
    "nutrient": "Iron", "per_serving": 11.1, "unit": "mg",
    "pct_of_remaining_need": 46, "source": "derived", "confidence": 0.6
  },
  "matched_rule_ids": ["SYN-002"],
  "why": "Most iron of the lunches that fit her day, and it is already a Mediterranean dish she likes.",
  "blocked_by": null
}
```

`GET /api/recommendations` returns these under `results`, plus a `blocked`
list of the ones the filter removed, each with
`blocked_by: {"reason": "household allergen", "detail": "peanut butter"}`.
The screens show a few on purpose: a recommender that visibly refuses food is
more convincing than one that only shows winners.

**`score` and `why` are not yet produced by a recommender.** The response
carries a `_fixture_note` saying so: the scores assume an iron weighting the
engine does not do. Treat this shape as the contract and the numbers as
illustrative.

### A household member

```json
{
  "member_id": "maya", "name": "Maya", "age": 31, "sex": "F",
  "conditions": ["iron_deficiency"],
  "preferences": {"allergies": ["peanut"], "dislikes": ["mushroom"],
                  "dietary_patterns": [], "cuisines": ["Mediterranean"]},
  "targets": [
    {"nutrient": "Iron", "unit": "mg", "target": 27.0, "baseline": 18.0,
     "consumed": 3.1, "remaining": 23.9, "upper_limit": 45.0,
     "adjusted_by": ["IRON_COND_ANY_C002_001"]}
  ]
}
```

`baseline` is the DRI for the member's age and sex; `target` is that baseline
after the condition rules in `adjusted_by` have been applied, which is why both
are kept. `remaining` is what the recommender ranks on.

### The suggestion response

```json
{
  "recipe_id": "falafel-001",
  "suggestions": [
    {"rule_id": "BIO-002", "headline": "Crush garlic and rest before heating",
     "body": "When garlic is cooked, place crushing/mincing before a short rest …",
     "evidence_tier": "B", "source_url": "https://pubmed.ncbi.nlm.nih.gov/11160543/",
     "status": "not_satisfied"}
  ],
  "summary": {"text": "Worth doing: … Already working in your favour: …"},
  "source": "template", "model": null, "generated_in_ms": 2,
  "disclaimer": "…"
}
```

Every suggestion names the rule it came from and that rule's source, so a cook
can follow any sentence back to the research. `source` is `reviewed`, `cache`,
`local` or `template`.
---

## `/rules/*` — the rules engine's own API

Owned by the recipe-optimizer work (`scripts/api.py`). Mounted into the same
process, keeping its own paths so its Postman collection still works.

| Endpoint | Returns |
|---|---|
| `GET /rules/api/recipes` | The recipe list, with filters |
| `GET /rules/api/recipes/{recipe_id}` | One recipe |
| `GET /rules/api/recipes/{recipe_id}/evaluate` | The rules that fire, evaluated on the recipe alone. `?user_id=` also takes a seeded demo profile into account |
| `POST /rules/api/login` | The engine's own login, predating Supabase auth |
| `GET /rules/health` | Its own health |

Two things worth knowing before changing these:

1. `/rules/api/recipes/{id}/evaluate` is a **GET**; this repository's
   `/api/recipes/{id}/evaluate` is a **POST** that also takes the member and
   the meal. They are different endpoints with the same name, not two versions
   of one.
2. `POST /rules/api/login` issues its own credential and is unrelated to the
   Supabase token every `/api/*` write is checked against. Nothing in the
   frontend calls it.

---

## What the browser reads straight from Supabase

Not everything goes through the API. The frontend holds the publishable key
and calls PostgREST directly for:

| Call | Used by | State in production |
|---|---|---|
| `from("recipes")`, `from("recipe_steps")`, `from("recipe_nutrition")` | the recipe detail screen | works |
| `from("households")`, `from("household_members")`, `from("member_conditions")` | sign-up and the profile screens | works |
| `rpc("fn_home")` | the home dashboard | **404 — not installed.** The page falls back to `homeSnapshot.json` and reports `source: "snapshot"` |
| `rpc("fn_recipe_nutrition")` | the recipe detail nutrition panel | **404 — not installed** |
| `rpc("fn_log_meal")` | logging a meal | **404 — not installed** |
| `from("weekly_plans")` | saving the planner | **404 — the table does not exist** |

Those four come from `recommender/db/`, which has never been installed into the
live project. See [HANDOFF.md](HANDOFF.md).

The publishable key carries no privileges of its own. Row-level security
decides what it can reach, and `app_admins`, `recipe_content_versions`,
`recipe_nutrition_reviews` and `rule_change_requests` all have RLS enabled with
**no policy at all**, so the browser key cannot read them even in principle —
every reviewer write goes through the API with a verified token.

---

## Getting a token to try a closed endpoint

```bash
# sign in and keep the access token
TOKEN=$(curl -s -X POST "$SUPABASE_URL/auth/v1/token?grant_type=password" \
  -H "apikey: $SUPABASE_ANON_KEY" -H "Content-Type: application/json" \
  -d '{"email":"you@example.com","password":"…"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

curl -s https://mazimeal-api.onrender.com/api/admin/me -H "Authorization: Bearer $TOKEN"
```

The API verifies signature, expiry and audience against the project's published
ES256 keys (`<SUPABASE_URL>/auth/v1/.well-known/jwks.json`), so no shared secret
is involved. A token minted for another audience — a service key, say — fails
at `aud`.

---

## Errors

| Status | Body | When |
|---|---|---|
| 400 | `{"error":"empty_question"}` | `/ask` with nothing in it |
| 401 | `{"error":"no_token"}` | a closed endpoint with no `Authorization` header |
| 401 | a signature or expiry error | a token this project did not issue, or an expired one |
| 403 | `{"error":"not_an_admin","email":…}` | signed in, but not on the reviewer list |
| 404 | `{"error":"recipe_not_found","recipe_id":…}` | unknown recipe |
| 404 | `{"error":"no_such_rule","rule_id":…}` | unknown rule |

Every successful payload carries `source`, so the frontend can say whether it
is looking at the live database, a fixture, a cache or reviewed text. The badge
in the top right of each screen is reading that field.
