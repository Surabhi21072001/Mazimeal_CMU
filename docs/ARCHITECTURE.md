# How the system is put together

What the blocks are, which directory each one is, how a request travels through
them, and — in most detail, because it is the part that spans the most files —
**how the AI optimizer works and where its code lives.**

Read this after the [README](../README.md) and before any of the specialist
documents. It names files and line numbers so you can open the code beside it;
every path below was checked against this commit.

---

## Five blocks, and what each one owns

```
browser
  │
  └─▶ web/                     React screens; the hash is the route
        │
        ├─▶ /api/*  ────────▶  api/app/   FastAPI
        │                        · recipes with their rule matches
        │                        · the suggestion text and the review records
        │                        · the rules admin
        │                        · the button that starts a rewrite
        │                        │
        │                        ├─▶ scripts/   the rules engine. Imported
        │                        │              in-process, and also served
        │                        │              under /rules/*
        │                        │
        │                        └─▶ pipeline/  the AI optimizer. Imported
        │                                       lazily, its own virtualenv,
        │                                       gpt-oss-120b on Groq
        │
        └─▶ PostgREST + RPC ─▶ the household tables, the planner, and the
                               recommender's functions

api/app/, scripts/ and pipeline/ all read one Postgres on Supabase — schema/ in
load order, then migrations/, then seed/ — plus recommender/db/, which this
repository defines and the live project has never had installed.
```

| Block | Directory | What it owns | How it is reached | Its own document |
|---|---|---|---|---|
| **The screens** | `web/` | Six tabs in the top bar, the cook screen reached from a recipe, and the inherited app shell at `#/classic`. No router dependency — the hash is the route, dispatched in `web/src/app/App.jsx` | the browser | [RECIPE_DATA.md](RECIPE_DATA.md) for what each element shows |
| **The backend** | `api/app/` | Recipes with their matched rules, the suggestion text, every review record, the rules admin, and the button that starts a rewrite | `/api/*` | [API.md](API.md), [api/README.md](../api/README.md) |
| **The rules engine** | `scripts/` | Which of the 54 rules fire on a recipe, and with what verdict. A separate FastAPI app of its own is mounted beside the backend | `/rules/*`, **and in-process** by the backend | [phase2_business_rules.md](phase2_business_rules.md), [phase2_recipe_facts.md](phase2_recipe_facts.md) |
| **The AI optimizer** | `pipeline/` | Rewrites a recipe so the bioavailability and synergy rules are carried out in its steps. Calls a hosted model. Its output is a **proposal** until a person approves it | only through the backend's run endpoint, or as a batch job by hand | [pipeline/README.md](../pipeline/README.md), and the section below |
| **The data** | `schema/`, `recommender/` | DDL in load order, then `migrations/`, then `seed/`. `recommender/` is a second schema with its own installer, **never installed into the live project** | Postgres; the browser also calls PostgREST directly | [DATA.md](DATA.md) |

`evaluation/` is not a block — it is one report, scoring the AI optimizer's rule
selection against the rules engine's on 20 recipes with a nutritionist's answer
key. It is the measurement of the two middle blocks against each other, and it
is summarised at the end of this document.

### The two things that are not a network hop

Both matter when you change a signature and nothing fails in a test:

1. **`api/app/main.py:51` mounts the rules engine into the same process**
   (`app.mount("/rules", rules_api.app)`), so one cold start serves both. A
   broken import there prints a line and leaves the rest of the API up.
2. **The backend imports the engine's three entry points and calls them with a
   psycopg connection** — `recipe_facts.facts_for`, `detect_rules.detect`,
   `evaluate_rules.evaluate`. Keep their keyword arguments defaulted and new
   return keys additive and nothing in `api/` has to change. See
   [API.md](API.md)'s "Three things serve the browser, not one".

---

## Path A — a cook opens a recipe

No model runs. This is the whole product for everyone who is not a reviewer.

```
GET /api/recipes/{id}                      api/app/main.py:239
  → repo.recipe(id)                        api/app/supabase_repo.py
      reads the recipe, its ingredients, steps and nutrition
      reads the approved rewrite, if any   supabase_repo.py:253 _approved_rewrite
      lays the rewrite's wording over the steps by substitution
      runs the engine on the steps a cook will actually cook
  → cook_scope.for_cook(data)              api/app/cook_scope.py
      drops the categories a cook is not shown
  → matched_rules[], each with status, evidence tier, source
```

Two things in that chain are worth knowing before you change either:

- **The engine judges the recipe a cook will cook, not the published one.** If
  an approved rewrite has already crushed the garlic, the engine reads the
  rewritten step and reports the rule as satisfied instead of asking for the
  change again. The substitution is line for line and refuses when a published
  step is not in the text exactly once (`supabase_repo.py:293`).
- **The suggestion text is not written while anyone waits.** `POST
  /api/recipes/{id}/suggestions` serves reviewed text first, then the cache,
  then the provider — and the default provider is `template`, which rearranges
  the rule's own words with no model involved. Production reports
  `"provider": "template"`. [api/README.md](../api/README.md) has the full order
  and both guards.

On the screen, `web/src/features/cook/` turns that into the cook view:
`ruleStatus.js` maps each verdict to the words on screen, `adjustedSteps.js`
works out which step a rewrite's change landed on, and `AdjustedRecipe.jsx`
shows before and after.

---

## Path B — the AI optimizer

This is the part that spans the most code, so it gets the most space.

### What it is, in one paragraph

A reviewer presses a button on `#/review/enhancements` for one recipe. The
backend starts a background job; the job asks the pipeline to rewrite that
recipe so the bioavailability and synergy rules are carried out **in the steps
themselves** rather than as a tip beside them; the pipeline calls
`gpt-oss-120b` on Groq once per stage — two selectors and a Chef, each checked
by pure-Python rules and retried with its own errors, plus one verifier call per
change whose diff does not speak for itself, which is why a measured run made
nine calls; the result is verified
against our own database rows and lands in `recipe_enhancements` **undecided**;
a reviewer then approves or refuses it change by change, and only an approved
rewrite reaches a cook.

Three boundaries hold the whole design up, and they are deliberate:

- **The model never writes to the database.** The pipeline reads rules and a
  recipe and returns JSON. Every write is `api/app/enhancements.py`.
- **There is no human stage inside the pipeline.** Its governance checks
  accounting and that quoted text is real — not whether a technique is
  adequate. The first real run proposed resting a falafel batter 30 minutes "to
  develop a mild fermentation", which ferments nothing. A person reads every
  rewrite.
- **The pipeline is a separate package with its own environment.** `dspy` needs
  a newer pydantic than `api/requirements.txt` pins, so `pipeline/` sits beside
  `api/` rather than inside it and is imported lazily. **Not having it, or not
  having a model key, is a supported state**: the button disables itself and
  says why, and every stored rewrite still works.

### The pipeline, file by file

```
recipe  ──▶  bio selector  ──▶  synergy selector  ──▶  Chef  ──▶  rewritten recipe
             (S1–S4)            (S1–S4, sees the      (C1–C5)      + change_log
                                 approved bio               ↑       + adaptation_notes
                                 actions as pending)   C4 verifier  + stage_reports
```

| File | Lines | Role |
|---|---|---|
| `pipeline/domain_models.py` | 96 | Pydantic shapes only. `Recipe`, `RecipeChange`, `ApplicableFact`, `StageGovernanceReport` |
| `pipeline/ai_signatures.py` | 158 | **The prompts.** Four DSPy signatures on a shared selector base, and the docstrings *are* the prompts: the two selectors, the Chef (`ApplyRecommendedActions`), and the C4 verifier (`VerifyActionWasApplied`) |
| `pipeline/governance_rules.py` | 204 | **The rules the model is held to**, as pure functions with no I/O. Every error is a sentence written to be handed back to the model |
| `pipeline/governance_retry.py` | 39 | The retry loop. Up to **2** retries, each with the exact error list as `governance_feedback`. An unparseable answer counts as a failed attempt rather than a crash |
| `pipeline/nutrition_fact_repository.py` | 111 | **All database access.** Rules from `business_rules` (or `seed_facts/*.json` offline), and one recipe as text lines |
| `pipeline/recipe_enhancement_pipeline.py` | 198 | Orchestration — the only layer that touches both the model and the repository |
| `pipeline/enhance_recipes.py` | 69 | The batch job, for running recipes from a terminal |
| `pipeline/tests/` | 9 files | Run with `pytest pipeline/tests -q`. No model, no database |

**Which rules it is given.** Not all 54.
`nutrition_fact_repository.py:32` selects `is_active = TRUE AND
automation_status = 'recipe_safe' AND rule_category IN ('bioavailability',
'food_synergy')` — **20 rules**, 13 bioavailability and 7 synergy. Every
inhibitor and glycemic rule is left to the engine, which is why the cook screen
keeps showing the engine's verdicts beside an approved rewrite
(`web/src/features/cook/rewritten.js` explains that in full).

**What a selector actually sees** is one line per rule:
`"BIO-002 (rule name): evidence summary"` (`fetch_fact_summaries`). It never
sees the engine's instruction until its pick has been accepted — the Chef gets
that, as `"BIO-002: action. How to apply it"`.

**The governance rules**, because they are the answer to "how do you know the
model is not making this up":

| Rule | Where | What it refuses |
|---|---|---|
| S1 | `governance_rules.py:32` | A rule left unjudged, judged twice, or skipped with no reason. Full accounting over every rule it was given |
| S2 | `governance_rules.py:48` | A rule id that was not in the list it was given |
| S3 | `governance_rules.py:54` | "Applicable" with no trigger ingredient, or one that is not in the recipe's own wording |
| S4 | `governance_rules.py:72` | "Already applied" whose evidence quote is not really in the recipe |
| C1 | `governance_rules.py:111` | An approved action neither applied nor declined with a reason — or both at once |
| C2 | `governance_rules.py:124` | A change citing no action, or one that was never approved |
| C3 | `governance_rules.py:138` | `text_after` that is not in the new recipe, `text_before` that was not in the old one, or a line it claims to have replaced that is still there |
| C5 | `governance_rules.py:161` | An original line that vanished without a recorded change naming it |
| C4 | `recipe_enhancement_pipeline.py:177` | The model-checked one, and the only one that costs a call: for each change whose diff does not speak for itself, a second model judges it **against the rule's own action, never the Chef's description of what it did** |

A selector that still fails after its retries **contributes no facts**; a Chef
that still fails **returns the original recipe unchanged**, which arrives at the
backend as an empty change log and is refused as `no_changes_proposed`.

### What the backend adds around it

Two files, and they do quite different jobs.

**`api/app/enhancement_runs.py` (339 lines) — the button.**

| Piece | Lines | What it is |
|---|---|---|
| `_pipeline_import_error` | 79 | Imports the pipeline lazily and turns a failure into a sentence, so a deployment without it answers "not installed" instead of dying at startup |
| `capability` | 94 | What the screen prints **before** the press: whether a run is possible and why not, the cost (`TYPICAL_SECONDS = 130`, `TYPICAL_TOKENS = 25_000`), what this recipe has already been rewritten by, which rewrite is waiting, and the two unattended options with the reason they are off |
| `start` | 179 | Refuses first and cheaply: no caller on the token (400), pipeline missing or no `GPT_OSS_120B_API_KEY` (503), another run in flight (409 `already_running`), unknown recipe (404), **a rewrite of this recipe already waiting for review (409 `already_waiting_for_review`)** — that last one refused here rather than 130 seconds and 25k tokens later. Then registers the run under a lock and returns a `run_id` at once |
| `status` | 249 | What the screen polls. A restarted host answers 404 `unknown_run`, because progress is held in memory and nothing is left half written |
| `_work` | 283 | The run. It drives the pipeline's **own three stages one at a time** through its public methods, so the stage a reviewer watches is where the work actually is. Every failure ends as a recorded status, never a crash; a rate limit and "the model proposed nothing" each get their own wording |

The five stage names a reviewer reads are `STAGES` at line 67. The job runs on
a thread, **one at a time on purpose** — the free host has a tenth of a CPU and
the token budget is shared.

**`api/app/enhancements.py` (817 lines) — the gate and the store.**
A run's result goes through exactly the same door as a JSON file somebody
uploads by hand, because a rewrite the pipeline produced is not more
trustworthy than one that arrived by mail.

| Piece | Lines | What it is |
|---|---|---|
| `read_shape` | 129 | The upload contract. `NO_CHANGES` (line 123) is named here so the run module can recognise "nothing proposed" without matching prose |
| `verify` | 219 | Against **our own rows**, not against the file's claims: every original line survives or is named as the text a change replaced, every `text_after` is really in the rewrite, every `text_before` really was in ours, every cited rule exists. A refusal lists **every** problem at once |
| `_numbers_lost` | 193 | Feeds `checks.numbers_changed`: every change that dropped a quantity or a timing. The pipeline forbids the Chef from touching either but nothing enforces it, so this is **reported, not refused** |
| `build_applied` | 360 | What a person approved, rebuilt server-side from the original plus the changes they ticked. Never taken from the request — a browser that could post the approved text could post any text and call it approved |
| `unattached_additions` | 335 | Lines the rewrite added that no change cites. Offered rather than dropped: the first real run added a bare `breadcrumbs` ingredient, and that was right |
| `upload` | 516 | One rewrite waiting per recipe (409 `already_waiting_for_review`); stores it undecided |
| `withdraw` | 610 | Takes an approved rewrite off the cook screen without pretending the approval never happened |
| `applied_for` | 663 | The trimmed, account-free record the cook screen reads |

### The endpoints, and the handler for each

All of them are **reviewer**-only except the last, which is open because it is
the only one meant for a cook. Full input and output shapes are in
[API.md](API.md)'s "Rewritten recipes" section.

| Endpoint | Handler | What it does |
|---|---|---|
| `GET /api/review/enhancements/capability` | `main.py:616` | Can a run happen, what will it cost, what is already here |
| `POST /api/review/enhancements/{recipe_id}/run` | `main.py:625` | Starts one run, returns a `run_id` immediately |
| `GET /api/review/enhancements/runs/{run_id}` | `main.py:631` | The poll. Status, stage, elapsed seconds, and the finished rewrite's id |
| `POST /api/review/enhancements/{recipe_id}` | `main.py:592` | Upload a pipeline JSON file by hand — the same gate a run's result passes |
| `GET /api/review/enhancements` | `main.py:606` | Everything undecided, oldest first |
| `GET /api/review/enhancements/{recipe_id}` | `main.py:636` | Every rewrite of one recipe, decided or not |
| `POST /api/review/enhancements/{id}/decision` | `main.py:641` | `applied` or `rejected`, with the change positions to keep |
| `POST /api/review/enhancements/{id}/withdrawal` | `main.py:654` | Off the cook screen, approval still on record |
| `GET /api/recipes/{recipe_id}/enhancement` | `main.py:669` | **Open.** The one approved rewrite, trimmed |

`capability` and `runs/{run_id}` are declared **before** `/{recipe_id}`
(`main.py:614` says so) or FastAPI would read "capability" as a recipe id.

### The screens

| File | What it is |
|---|---|
| `web/src/shared/services/api/enhancements.js` | The client. One function per endpoint above |
| `web/src/features/review/EnhancementReview.jsx` | The reviewer screen: the Run card with the cost on it, the poll (`setInterval`, line 773), the diff, a tick box per change, the checks table, and the rules the AI changed nothing for |
| `web/src/features/review/runOutcome.js` | Turns the server's two endings into the three a reviewer needs — a breakage and "no rewrite to review" must not look the same |
| `web/src/features/cook/adjustedSteps.js` | Which step each approved change landed on, derived from the text because the pipeline records no positions. Both of its rules refuse rather than guess; 20 `node --test` tests cover it in CI |
| `web/src/features/cook/AdjustedRecipe.jsx`, `rewritten.js` | Before and after on the cook screen, and the one question of whether there is a rewrite to show |

### Where it lands in the database

`recipe_enhancements`, created in `schema/migrations/015_recipe_enhancements.sql`
and extended by three more: `016_enhancement_partial_approval.sql`,
`017_enhancement_supersede.sql`, `018_enhancement_withdrawal.sql`.

**Three recipes sit on every row and they are not interchangeable.**
`source_content` is the recipe as it was when the rewrite was made, stored
rather than re-read so that a recipe edited afterwards cannot make the model
look as if it had changed something it never touched. `content` is what the
model proposed, and is never edited. `applied_content` is what a person
approved — `source_content` plus the changes they ticked, rebuilt by the API.
`author` is always `model:<name>`, because a model writes a rewrite and a
person decides about it, and those are two different columns; `uploaded_by` is
custody, not authorship.

Alongside them the row keeps `change_log`, `adaptation_notes` (ideas the model
had and did not apply), `evidence_sources`, the pipeline's `stage_reports`
verbatim, and `checks` — what the API verified at upload time. **One approved
rewrite per recipe, enforced by a partial unique index**
(`015_recipe_enhancements.sql:150`); approving a second supersedes the first
rather than being refused.

### Three things it does not do

Say these out loud before anyone assumes otherwise:

1. **Nutrition is not recomputed.** An added ingredient changes the figures and
   nothing recalculates `recipe_nutrition`, so the numbers beside a rewrite are
   the original recipe's. The stored `checks` say so.
2. **A rewrite's new ingredients do not trigger rules.** Rule matching runs off
   `ingredient_rule_tags`, and a line the model added is text, not a tagged
   ingredient. [DATA.md](DATA.md)'s "An approved rewrite's new ingredients do
   not trigger rules" has the detail.
3. **It touches 20 of 54 rules.** Inhibitor and glycemic rules are the engine's
   alone, in both directions: the pipeline never proposes them, and the engine
   keeps reporting them over an approved rewrite.

### Running it without spending anything

```bash
# its own environment, because dspy needs a newer pydantic than api/ pins
python -m venv .venv-pipeline
.venv-pipeline/bin/pip install -r pipeline/requirements.txt
.venv-pipeline/bin/python -m pytest pipeline/tests -q     # no model, no database
```

The governance rules are pure functions, so most of the design is testable
without a key at all. With a key and a read-only DSN, one recipe at a time:

```bash
export GPT_OSS_120B_API_KEY=...          # a Groq key; the current one is the pipeline author's
export MAZIMEAL_DATABASE_URL=...         # read-only
.venv-pipeline/bin/python -m pipeline.enhance_recipes --output-directory enhanced RECIPE_ID
```

Rerunning skips recipes already saved, so a batch stopped by the daily token
limit (**roughly 10–20 recipes a day, shared**) continues where it stopped.
Offline, `NutritionFactRepository.from_seed_files()` reads
`pipeline/seed_facts/*.json` instead of the database.

### How well it does, measured

`evaluation/Evaluation report.md` scores rule **selection** — the two selectors,
not the Chef — against a nutritionist's answer key on 20 recipes outside the
training set, with the AI's three runs averaged because its picks vary.

| System | Mean F1 | Precision | Recall | Rules per recipe |
|---|---|---|---|---|
| AI | 0.5413 | 0.5056 | 0.7317 | 2.97 |
| Engine | 0.2650 | 0.5000 | 0.0732 | 0.30 |

The paired t-test over all 20 does **not** reach significance (p = 0.0897), and
the report says why plainly: on the 5 recipes where no rule applies, selecting
nothing scores 1 and selecting anything scores 0, which is where the engine's
wins come from. On the 15 recipes with at least one rule in the key, the AI is
ahead on all 15. Read that as "the AI finds far more of what a nutritionist
would pick, and both are right about half the time when they pick something" —
which is exactly why a person reviews the output.

---

## Where to read next

| If you want | Read |
|---|---|
| What is deployed, who wrote what, what is broken | [HANDOFF.md](HANDOFF.md) |
| Every endpoint's input, output and auth | [API.md](API.md) |
| The pipeline as its own package | [pipeline/README.md](../pipeline/README.md) |
| Running the backend and its switches | [api/README.md](../api/README.md) |
| Reaching the database, and where the data work is | [DATA.md](DATA.md) |
| The rule tables and the code vocabulary | [phase2_business_rules.md](phase2_business_rules.md) |
| Signing in, and who is a reviewer | [accounts.md](accounts.md) |
