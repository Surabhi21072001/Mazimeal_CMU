# AI pipeline (approach B)

Enhances a recipe with the bioavailability and synergy rules in `business_rules`:

```
recipe -> bio selector -> synergy selector -> Chef -> enhanced recipe
```

Each model step is checked by pure-Python governance rules (S1-S4 for the selectors, C1-C5 for the Chef) and
retried with the exact errors up to twice. A Chef that still fails returns the original recipe unchanged.
Model: gpt-oss-120b on Groq.

The rules it is given are not all 54: `from_business_rules` takes the active, `recipe_safe` bioavailability
and food_synergy ones, 20 of them. Inhibitor and glycemic rules stay with the rules engine in `scripts/`.

What comes out is a **proposal**. This package has no human stage and no write path — its governance checks
accounting and that quoted text is real, not whether a technique is adequate. Everything that stores,
verifies or approves a rewrite is in `api/`, and
[docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md#path-b--the-ai-optimizer) follows the whole route from the
reviewer's button to the cook's screen.

| File | Role |
| --- | --- |
| `domain_models.py` | Pydantic data only |
| `governance_rules.py` | business rules as pure functions, no I/O |
| `ai_signatures.py` | the prompts (DSPy signatures) |
| `nutrition_fact_repository.py` | all database access: rules from `business_rules` or `seed_facts/`, recipes by id |
| `recipe_enhancement_pipeline.py`, `governance_retry.py` | orchestration |
| `enhance_recipes.py` | batch job |

## Run

Separate environment from the API (dspy needs a newer pydantic than `api/requirements.txt` pins):

```bash
python -m venv .venv-pipeline && .venv-pipeline/bin/pip install -r pipeline/requirements.txt
.venv-pipeline/bin/python -m pytest pipeline/tests -q

export GPT_OSS_120B_API_KEY=...         # Groq key
export MAZIMEAL_DATABASE_URL=...        # read-only connection string
.venv-pipeline/bin/python -m pipeline.enhance_recipes --output-directory enhanced RECIPE_ID [RECIPE_ID ...]
```

The batch job only reads the database and writes one JSON per recipe. Rerunning skips recipes already saved,
so a batch stopped by the daily token limit (about 10-20 recipes a day) continues where it stopped.

`NutritionFactRepository.from_seed_files()` reads `seed_facts/*.json` instead of the database, so the tests
and a dry run need neither a DSN nor a key.

## Run from the review screen instead

`api/app/enhancement_runs.py` is the same thing behind a button, and it is how the product uses this package:

- it imports `pipeline` lazily, so the API starts and serves everything else whether or not this package or
  its key is present (the button then disables itself and says which is missing);
- it drives `select_bioavailability_facts`, `select_synergy_facts` and `apply_recommended_actions` one at a
  time through their public methods, rather than calling `forward()`, so the stage a reviewer watches is
  where the work actually is. It changes nothing about what they do;
- it runs them on a thread and hands the browser a `run_id` to poll, because a measured run took 123 seconds;
- one run at a time, and it refuses before spending anything when the recipe already has a rewrite waiting
  for review;
- the result goes through `enhancements.upload`, the same gate a hand-uploaded JSON file passes.
