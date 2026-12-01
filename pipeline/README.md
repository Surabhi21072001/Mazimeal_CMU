# AI pipeline (approach B)

Enhances a recipe with the bioavailability and synergy rules in `business_rules`:

```
recipe -> bio selector -> synergy selector -> Chef -> enhanced recipe
```

Each model step is checked by pure-Python governance rules (S1-S4 for the selectors, C1-C5 for the Chef) and
retried with the exact errors up to twice. A Chef that still fails returns the original recipe unchanged.
Model: gpt-oss-120b on Groq.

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
