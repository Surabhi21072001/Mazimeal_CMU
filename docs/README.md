# Documents, in reading order

The [repository README](../README.md) is the front door. This folder is what it
points into.

## Start here

| # | Document | What it answers |
|---|---|---|
| 1 | [ARCHITECTURE.md](ARCHITECTURE.md) | **How the system is put together.** The five blocks, what each owns, how a request travels through them, and the AI optimizer file by file: its model stages, the governance rules around them, its endpoints and its screens |
| 2 | [HANDOFF.md](HANDOFF.md) | **What state it is in.** What is deployed where, who wrote what, what is broken or unfinished, and a first week in order |
| 3 | [API.md](API.md) | **Every endpoint**, its input, its output, and what an account is needed for. The only endpoint document |
| 4 | [DATA.md](DATA.md) | Reaching the database, changing it safely, and where the highest-value data work is |

## When the job calls for it

| Document | What it answers |
|---|---|
| [deploy.md](deploy.md) | Deploying the screens and the API, and the two settings that cost half a day each |
| [accounts.md](accounts.md) | Signing in, and how someone becomes a reviewer |
| [BRANCHING.md](BRANCHING.md) | Branches, PRs, and who owns which file |
| [RECIPE_DATA.md](RECIPE_DATA.md) | Element by element: what the recipe screens show, where it comes from, what is missing |
| [Testing_Plan.md](Testing_Plan.md) | A QA plan, proposed and **never executed** |

## Other workstreams' own reference

Kept because they describe live code, but each is reference for its own area.

| Document | Whose |
|---|---|
| [phase2_business_rules.md](phase2_business_rules.md), [phase2_recipe_facts.md](phase2_recipe_facts.md), [phase2_user_nutrition.md](phase2_user_nutrition.md) | The rules work: the rule tables, the code vocabulary, and the `RecipeFacts` snapshot the engine evaluates |
| [../pipeline/README.md](../pipeline/README.md) | The AI optimizer as its own package |
| [../evaluation/Evaluation report.md](../evaluation/Evaluation%20report.md) | The AI optimizer's rule picks scored against the engine's |
| [../recommender/README.md](../recommender/README.md) | The recommendation work: scoring and its own schema |
| [../schema/seed/README.md](../schema/seed/README.md) | Where the 400 recipes and the USDA nutrition came from |
| [../api/README.md](../api/README.md) | Running the backend and its environment switches |

## Not documents

Four of the files here are source material, not reading:

- `IN WORK - MaziMeal Recipe Optimization Rules.xlsx` — the client's own rules
  workbook, which `business_rules` was loaded from. Note the loader
  (`scripts/import_rules.py`) expects a file named
  `IN WORK - MaziMeal Recipe Optimization Rules (1).xlsx` at the **repository
  root**, and that file is not committed; this is a copy under a different
  name, so check the version before trusting it against the database.
- `MaziMeal_50_Recipes_Culture_Optimized.csv` — the team's list of the 50
  recipes to build and test against. **Read at runtime**, not copied:
  `api/app/seed_list.py` serves `GET /api/seed-recipes` straight out of it.
- `Synergia_Unified_DB_Schema.xlsx` — the inherited schema sheet, named as the
  source of truth by `recommender/db/`.
- `MaziMeal Capstone final report.docx` — the report submitted to the school.
