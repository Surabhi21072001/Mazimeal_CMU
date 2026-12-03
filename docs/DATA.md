# Working with the database

For whoever is changing recipe, ingredient or rule data. It covers the live
database, how to change it without breaking the screens, and where the
highest-value work currently is.

[schema/seed/README.md](../schema/seed/README.md) explains where the data came
from and how to regenerate it. This file is about changing what is already
loaded.

---

## What is running

| | Where | State |
|---|---|---|
| Database | Supabase, project `vvoxzwktnalrodukachl`, region us-west-2 | 400 recipes, loaded and validated |
| Backend | `https://mazimeal-api.onrender.com` | Reads the database live |
| Rules engine | Same service, under `/rules` | The endpoints in the Postman collection |
| Front end | Vercel | Not deployed yet, waiting on repo access |

The backend reads the database on every request. **A change you make is live
within seconds** — there is no deploy step and no cache in front of the recipe
data. That is convenient and it is also the reason for the "after every change"
section below.

Two things worth checking when you want to know if the backend is healthy:

```bash
curl https://mazimeal-api.onrender.com/api/health
# {"status":"ok","repo":"supabase","provider":"template","rules_engine":"/rules","model":null}

curl https://mazimeal-api.onrender.com/api/recipes/falafel-001
```

`repo: supabase` means it is reading the real database. If it says `fixture`,
the connection string is wrong and the screens are showing committed sample
data instead.

The service is on a free plan, so it sleeps after about 15 minutes of no
traffic and the first request after that takes 30-60 seconds. It is not broken.

---

## Getting access

Ask An-Chien to add you to the Supabase project (Dashboard → Project Settings →
Team). You then have the dashboard, which is enough for most work, plus a
connection string under Project Settings → Database.

**Do not put the connection string in git.** It contains the database password
and it grants full write access, including dropping tables. Keep it in a local
`.env`, which this repo already ignores.

---

## Connecting

Through the dashboard: **SQL Editor** runs anything, **Table Editor** is a
spreadsheet view for one-off edits.

From a terminal, use the **pooler** host, not `db.<ref>.supabase.co`:

```bash
psql "postgresql://postgres.vvoxzwktnalrodukachl:<password>@aws-1-us-west-2.pooler.supabase.com:5432/postgres?sslmode=require"
```

Three details that each cost an hour if you get them wrong:

- The direct `db.*.supabase.co` host is **IPv6 only** and unreachable from many
  networks, including campus wifi. It fails as "No route to host". Use the
  pooler.
- The username is `postgres.<project-ref>`, not `postgres`.
- If your password contains `@`, percent-encode it as `%40`, or everything
  after it is parsed as the hostname.

Port 5432 is the session pooler and is what every connection string here
uses, including the backend's. Port 6543, the transaction pooler, also works
with psycopg — that was checked on 2026-11-19, against the claim that it
breaks prepared statements. Stay on 5432 anyway: a session connection is what
the backend's pool expects.

---

## What the app actually reads

Changing a table in the left column changes what appears on screen. The rest
of the schema is upstream data that nothing serves yet.

| Table | Read by | Shows up as |
|---|---|---|
| `recipes` | both | name, meal, servings, prep + cook time, dietary tags |
| `recipe_ingredients` | both | the ingredient list; `quantity_g` also drives derived nutrition |
| `ingredients` | both | ingredient names |
| `recipe_steps` | ours | the numbered method |
| `recipe_nutrition` | ours | per-serving figures labelled `published` |
| `v_ingredient_nutrition` | ours | per-serving figures labelled `derived`, for nutrients Food.com does not publish |
| `business_rules` | both | the rule cards: name, mechanism, evidence tier, source link |
| `rule_codes` | both | the code vocabulary rules and ingredients are matched on |
| `ingredient_rule_tags` | both | **which rules fire on which recipe** |

"ours" is [api/app/supabase_repo.py](../api/app/supabase_repo.py), "both" means
the rules engine reads it too.

Read `v_ingredient_nutrition`, never `ingredient_nutrition` underneath it. The
view picks one value per nutrient by `data_sources.precedence`. The moment a
second source sits beside USDA, the raw table has two rows per nutrient and
anything summing it counts the ingredient twice.

`ingredient_rule_tags` is the highest-leverage table in the database. It is two
columns, and it decides whether a recipe shows four rule cards or none.

---

## Changing data

Three routes. The difference between them is what survives a rebuild.

### 1. Table Editor, for a handful of rows

Fine for fixing one recipe's servings or a misspelt ingredient. Fast, no SQL,
and **not recorded anywhere** — if the database is ever rebuilt from the seed
files, your edit is gone.

### 2. SQL Editor, for anything repeatable

Write the statement, run it, and **paste it into a file under
`schema/seed/`** so it is part of the repo. Anything you would be annoyed to
redo belongs here.

Write statements that can run twice without doing damage:

```sql
INSERT INTO ingredient_rule_tags (ingredient_id, rule_code)
SELECT ingredient_id, 'ING_LEGUME'
FROM ingredients
WHERE ingredient_name ~* '(chickpea|garbanzo|lentil|black bean|kidney bean)'
ON CONFLICT DO NOTHING;
```

The primary key is `(ingredient_id, rule_code)`, so `ON CONFLICT DO NOTHING`
makes that safe to rerun.

### 3. Regenerate a seed file, for derived data

Anything a script produced — USDA matches, gram weights, the Food.com import —
is changed by **editing the script and rerunning it**, not by patching rows.
The scripts have override tables for exactly this: `ALIASES` in
[scripts/match_usda.py](../scripts/match_usda.py) for a wrong USDA match,
`OVERRIDES` in [scripts/ingredient_grams.py](../scripts/ingredient_grams.py)
for a wrong household measure. See
[schema/seed/README.md](../schema/seed/README.md) for each command.

Patch a row by hand and the next regeneration overwrites it, with no warning.

---

## After every change

```sql
SELECT * FROM validate_week1();
```

Defined in [schema/99_validate.sql](../schema/99_validate.sql), safe to run any
time. It reports PASS / FAIL / WARN / PENDING / SKIP per check and catches the
things that are easy to do by accident: duplicate recipe names, duplicate
ingredients after normalising punctuation, recipes with no ingredient lines,
ingredient lines pointing at a recipe that no longer exists, missing servings.

Treat any FAIL as yours to fix before you move on.

Then check a recipe through the API, because `validate_week1()` does not know
what the screens need:

```bash
curl -s https://mazimeal-api.onrender.com/api/recipes/falafel-001 | python3 -m json.tool | head -40
```

---

## Loading in bulk: use COPY

The initial load ran the seed files as line-by-line `INSERT` over the network.
Measured: `usda_nutrition.sql` took **30 minutes**, `foodcom_400.sql` **10
minutes**. The statements are fine; the round trips are what cost.

For anything large, stream it instead:

```bash
psql "$SUPABASE_DB_URL" -c "\copy ingredient_rule_tags (ingredient_id, rule_code) FROM 'tags.csv' WITH (FORMAT csv, HEADER)"
```

Same work, one to two orders of magnitude faster. Worth it the moment you are
loading more than a few hundred rows.

---

## Where the work is, highest value first

### 1. Only 232 of 559 ingredients are tagged

505 tag rows, 232 distinct ingredients, 28 codes in use:

```
NUT_VITC 80          ING_GRAIN_LEGUME 66  ING_GRAIN 51
NUT_VITK 40          ING_VITC_FOLATE_VEG 31  CMP_PHYTATE 29
NUT_NONHEME_IRON 27  NUT_CALCIUM 24       ING_ALLIUM 20
NUT_CAROTENOIDS 18   NUT_PROVITAMIN_A 18  ING_TOMATO 17
ING_LEGUME 15        ING_CRUCIFER 11      ING_PASTA 10
ING_LEAFY_GREEN 8    ING_CORN 6           ING_GARLIC 6
ING_SEED 5           ING_YOGURT 5         ING_MUSHROOM 4
CMP_OXALATE 3        ING_EGG 3            ING_CARROT 2
ING_TURMERIC 2       NUT_VITD 2           BEV_SSB 1
BEV_TEA_COFFEE 1
```

**41 of the 400 recipes** contain no tagged ingredient whatsoever, so they show
no rules at all. That was 130 when this section was first written; the tagging
work since is what moved it. The untagged ingredients appearing in the most
recipes:

| Ingredient | Recipes | Rule-relevant? |
|---|---|---|
| salt | 201 | no |
| butter | 110 | yes — fat, for fat-soluble vitamin absorption |
| sugar | 82 | no |
| olive oil | 66 | yes — fat |
| baking powder | 59 | no |
| water | 58 | no |
| pepper | 55 | yes if it means black pepper — piperine |
| garlic powder | 45 | yes — allium |
| baking soda | 42 | no |
| brown sugar | 33 | no |
| black pepper | 31 | yes — piperine, pairs with turmeric |
| cinnamon | 29 | no |

The "no" rows are worth noting as deliberately skipped, so nobody re-reviews
them later.

### 2. Three rules can never fire

A rule matches a recipe when some ingredient in it carries the rule's
`trigger_code`, either tagged directly or as a **composite** — a code with no
tags of its own that `rule_code_components` satisfies from its parts, so
`ING_ALLIUM_GRAIN_LEGUME` is established by an allium plus a grain-legume
rather than by any single ingredient.

These three have a trigger code that no ingredient carries and no composite
defines, so they are dead weight — written up, citing evidence, and unable to
appear on any screen:

| Rule | Needs the code | |
|---|---|---|
| GLY-006 | `ING_COOKED_STARCH` | Cool cooked starch to form resistant starch |
| GLY-013 | `ING_RIPE_FRUIT` | Choose less-ripe fruit when acceptable |
| INH-005 | `ING_RAW_EGG_WHITE` | Raw egg white with biotin |

This section listed **twelve** rules when it was written. Nine have come to
life since, and the three above are what is left:

| Rule | Code | Now |
|---|---|---|
| BIO-009, BIO-010, GLY-008 | `ING_GRAIN_LEGUME` | tagged on 66 ingredients |
| BIO-015 | `ING_VITC_FOLATE_VEG` | tagged on 31 |
| BIO-008, BIO-012 | `ING_LEGUME` | tagged on 15 |
| BIO-014 | `ING_SEED` | tagged on 5 |
| SYN-009 | `ING_ALLIUM_GRAIN_LEGUME` | composite of `ING_ALLIUM` + `ING_GRAIN_LEGUME`, both tagged — it fires on falafel today |
| SYN-007 | `ING_LEGUME_GRAIN` | composite of `ING_GRAIN` + `ING_LEGUME`, both tagged |

The two composites are why a code with zero tag rows is not proof a rule is
dead. Check `rule_code_components` before concluding one is.

### 3. The code vocabulary is unconfirmed

All **121 of 121** rows in `rule_codes` still have `needs_review = true`, and
their descriptions read "auto-derived; confirm meaning". The codes were
generated from the rules workbook, not written by a person. Until someone
confirms them, every tag is being attached to a label whose meaning is assumed.

`AVOID_OXALATE_CALCIUM_CREDIT` is a good example of one that needs a human to
say what it actually means.

### 4. Ingredient names split the same food into several rows

A tag applies to one `ingredient_id`, so tagging `oats` does not tag
`old fashioned oats`. Existing splits include:

```
oats / old fashioned oats / Old mill oats
beef / ground beef
rice / cooked brown rice
chicken broth / condensed chicken broth / reduced-sodium chicken broth
grapes / red seedless grapes / green seedless grapes
blueberries / frozen blueberries
```

`validate_week1()` does not catch these — it normalises punctuation and case,
not extra words. Decide per case whether to merge the rows or tag both; prefer
tagging both, since merging breaks the recipe lines that point at them.

### 5. Quantities are attached to the wrong ingredient in most recipes

Only **937 of 3063** ingredient lines have `quantity_aligned = true`. In the
Food.com data the quantity list is often longer than the ingredient list, so a
number may belong to a different ingredient than the one it sits next to.

Gram weights are nearly complete (**3058 of 3063** lines have `quantity_g`),
but where `quantity_aligned` is false the grams rest on a misaligned number,
which means the `derived` nutrition figures for that recipe are soft. They are
labelled `derived` with confidence 0.6 on screen for this reason. Published
figures from Food.com cover all 400 recipes and are unaffected.

See the section below for how this fits with the other two unit problems; they
are usually discussed as one and they are not one.

---

## The unit problem is three problems

Asked why a nutrition figure is wrong, it is tempting to answer "the units are
off". Three separate things are off, they fail in different ways, and only one
of them can be fixed from the data we hold. Anyone writing about this - a
report, a handover, a bug - should say which one they mean.

### Layer 1: the source has no units at all

`recipe_ingredients.unit` holds two values across all 3063 rows:

```sql
SELECT unit, count(*) FROM recipe_ingredients GROUP BY 1;
--  unit     | 2927
--  portion  |  136
```

Neither is a unit. The Food.com dataset gives each recipe **two lists** - a
list of bare numbers and a list of ingredient names - and no unit anywhere. So
`'unit'` is a placeholder meaning *this line had a number*, and `'portion'`
means *this line had no number either*. `2 olive oil` could be two teaspoons or
two cups; the dataset does not say and never did.

This is not imprecision. It is a column the source does not have, and no amount
of care with our own data recovers it.

### Layer 2: we choose the measure by rule, from the ingredient's name

`scripts/ingredient_grams.py` picks one household measure per ingredient:
spices `tsp`, oils `tbsp`, flour and liquids `cup`, eggs and produce `each`,
meat `lb`, plus a hand-written override table (`garlic` -> `clove`, `bacon` ->
`slice`, `tomato paste` -> `tbsp`). It then reads that measure's gram weight
out of USDA SR Legacy's `food_portion.csv`, falling back to a constant per USDA
category when USDA has no weight for it.

```sql
SELECT measure, count(*) FROM recipe_ingredients GROUP BY 1 ORDER BY 2 DESC;
--  cup 889 | tsp 857 | each 536 | tbsp 491 | clove 97
--  lb 83   | can 55  | slice 30 | oz 20    | (null) 5
```

Two things to know about this layer. It is a guess, and `grams_source` says how
good a guess: `measure` (2922 lines) matched a measure, `assumed` (136) matched
nothing and took a default weight, `none` (5) got no weight and contributes
nothing to any total. And the measure is chosen **per ingredient name, not per
recipe line**, so olive oil is a tablespoon in all 400 recipes whatever the
dish is doing with it.

**This is the layer that can be fixed.** `schema/seed/ingredient_measures.csv`
exists to be reviewed by a person; correct the odd ones, rerun the script, and
the nutrition figures move with them.

### Layer 3: the number may belong to a different ingredient

Section 5 above. This is the one that is usually meant by "the units are
wrong", and it is not about units:

```sql
SELECT every_aligned, count(*) FROM (
  SELECT recipe_id, bool_and(coalesce(quantity_aligned, false)) AS every_aligned
  FROM recipe_ingredients GROUP BY recipe_id) t GROUP BY 1;
--  false | 286        -- 71% of recipes
--  true  | 114
```

`scripts/import_foodcom.py` marks **every line of a recipe** misaligned as soon
as the two source lists differ in length, because it cannot tell which line the
drift started at. So `17 of 17` on the falafel does not mean seventeen lines
are known wrong; it means no line of that recipe can be vouched for.

**This cannot be fixed from this dataset.** The alignment information is not in
it. Recovering it means re-parsing the original recipe text or doing it by
hand.

### What this costs, measured

Energy is the only nutrient where Food.com publishes a figure *and* we can
compute one, so it is the only check that exists. On the falafel:

| | |
|---|---|
| published | 464.2 kcal |
| computed from ingredients | 183.4 kcal |
| ratio | **0.40x** |

The five nutrients on that recipe which exist only by computation - iron,
vitamin C, calcium, zinc, folate - go through the same three layers, so they
are likely low by roughly as much, and **nothing can catch it**: there is no
published value for them to disagree with. The cook screen says this on each
figure rather than leaving a reader to infer it.

---

## How to tag an ingredient

Find it, tag it, confirm it reached a screen.

```sql
-- 1. what is actually in there, and is it tagged already
SELECT i.ingredient_id, i.ingredient_name,
       (SELECT array_agg(rule_code) FROM ingredient_rule_tags t
         WHERE t.ingredient_id = i.ingredient_id) AS tags,
       count(DISTINCT ri.recipe_id) AS recipes
FROM ingredients i LEFT JOIN recipe_ingredients ri USING (ingredient_id)
WHERE i.ingredient_name ~* 'chickpea|garbanzo'
GROUP BY i.ingredient_id, i.ingredient_name;

-- 2. the code must exist in rule_codes first (foreign key)
SELECT code, code_type, display_name FROM rule_codes WHERE code = 'ING_LEGUME';

-- 3. tag
INSERT INTO ingredient_rule_tags (ingredient_id, rule_code)
SELECT ingredient_id, 'ING_LEGUME' FROM ingredients
WHERE ingredient_name ~* 'chickpea|garbanzo|lentil'
ON CONFLICT DO NOTHING;

-- 4. which rules can now fire, and on how many recipes
SELECT br.rule_id, br.rule_name, count(DISTINCT ri.recipe_id) AS recipes
FROM business_rules br
JOIN ingredient_rule_tags t ON t.rule_code = br.trigger_code
JOIN recipe_ingredients ri USING (ingredient_id)
WHERE br.trigger_code = 'ING_LEGUME'
GROUP BY br.rule_id, br.rule_name;
```

Then look at a recipe that should have changed:

```bash
curl -s https://mazimeal-api.onrender.com/api/recipes/falafel-001 \
  | python3 -c "import sys,json; [print(r['rule_id'], r['status'], r['name']) for r in json.load(sys.stdin)['matched_rules']]"
```

A tag makes a rule a *candidate*. The engine then decides whether the recipe
already satisfies it, so a new tag can legitimately show up as `satisfied`
rather than as advice. That is working correctly, not a missing suggestion.

---

## An approved rewrite's new ingredients do not trigger rules

This is a decision, not an oversight. It is written down because the behaviour
is invisible and somebody will eventually read it as a bug.

A rewrite the pipeline produces can add an ingredient line, and a reviewer can
keep it: falafel's approved rewrite carries a bare `breadcrumbs` line, which
the review screen offered as an unattached addition because no change in its
log cites a rule for it. Keeping it was right — the source recipe's step 3
already says "Add the chickpeas, breadcrumbs, cumin", so our importer simply
never extracted it as an ingredient.

That line lives in `recipe_enhancements.applied_content`, not in
`recipe_ingredients`. A rule becomes a candidate because of the codes tagged on
a `recipe_ingredients` row (see `detect_rules_from_facts`, which reads
`facts.ingredients[].rule_codes`), so a kept addition carries no codes and
**cannot bring a rule into play**. An inhibitor arriving with a new ingredient
would not be detected. The engine does read the rewrite's *steps*, so anything
about method is judged correctly; this gap is only about ingredients.

What it costs today, measured on the one case that exists:

```
falafel's ingredient codes now:  CMP_PHYTATE, ING_ALLIUM, ING_GARLIC,
  ING_GRAIN_LEGUME, ING_LEAFY_GREEN, ING_LEGUME, ING_TOMATO, ING_YOGURT,
  NUT_VITC, NUT_VITK

panko breadcrumbs carries:       ING_GRAIN, ING_GRAIN_LEGUME
it would add:                    ING_GRAIN
rules triggering on ING_GRAIN:   none
```

BIO-009, BIO-010 and GLY-008 are the rules that use breadcrumbs' codes, and all
three trigger on `ING_GRAIN_LEGUME`, which falafel already has from its
chickpeas. So keeping the line changes no verdict at all. The gap is real and
currently worth nothing.

### If it is ever closed, close it by layering

Writing a `recipe_ingredients` row is an INSERT, so no source data is lost
either way. What would be lost is the ability to tell where the row came from —
`recipe_ingredients` is the only one of six comparable tables with no source
column:

```
ingredients.data_source          ingredient_nutrition.source_id
recipes.data_source              ingredient_measures.source_id
recipe_nutrition.source          recipe_ingredients   <- nothing
```

(`recipe_ingredients.grams_source` says how the *weight* was arrived at, not
where the line came from.)

With two columns it is genuinely layered rather than contaminating:

- `source_id` referencing `data_sources`, plus a row there — `mazi_rewrite`,
  precedence 60, between `foodcom` 50 and `mazi_estimate` 90. The ingredients
  panel can then say the line came from an approved rewrite, in the same idiom
  it already uses for weights.
- `from_enhancement_id` referencing `recipe_enhancements`, so withdrawing a
  rewrite deletes exactly the rows it added and nothing else. Without it,
  withdrawal — which costs nothing today — becomes irreversible.

Store it as `quantity = 1, unit = 'portion', quantity_g = NULL,
grams_source = 'none'`. `quantity` is `NOT NULL` with `CHECK (quantity > 0)`,
so "no number" cannot be a NULL; `unit = 'portion'` is the existing encoding
for a line that came with no amount (136 rows use it), and a NULL `quantity_g`
keeps the line out of the nutrition totals, which the panel already explains:
"No weight could be worked out for this line, so it adds nothing to the figures
below."

The payoff is that no engine code changes. `_load_ingredients` already does

```sql
LEFT JOIN ingredient_rule_tags t ON t.ingredient_id = ri.ingredient_id
```

so the codes arrive by construction rather than by a read-time patch.

**The prerequisite is a reviewer, and the schema enforces it.**
`recipe_ingredients.ingredient_id` is `NOT NULL` with a foreign key, so the
line has to be resolved to a row in `ingredients` before it can be stored, and
name matching cannot be trusted to do that:

```
breadcrumbs    -> 1 candidate:  panko breadcrumbs
olive oil      -> 3 candidates: extra virgin olive oil, light olive oil, olive oil
lemon juice    -> 4 candidates: lemon juice concentrate, fresh lemon juice, ...
yogurt         -> 5 candidates
salt           -> 9 candidates, including "unsalted butter"
```

A wrong tag is worse than no tag: it fires a rule on a false premise. So the
reviewer picks the ingredient, with the best name match as the default, and
`ingredient_name_aliases` is the column to search alongside `ingredient_name`.

---

## Things that will break the screens

- **Do not change a `recipe_id`.** Everything joins on it, and the front end
  links to five of them by name. Changing one orphans its ingredients, steps
  and nutrition.
- **Do not rename an ingredient to merge two rows.** The tags and nutrition
  belong to the `ingredient_id`, not the name. Repoint `recipe_ingredients`
  first, or just tag both rows.
- **Do not delete a recipe outright.** `recipes.deleted_at` exists for this and
  `validate_week1()` respects it. A hard delete cascades.
- **Do not drop and recreate a table to reload it.** The foreign keys from
  `ingredient_rule_tags`, `recipe_ingredients` and `ingredient_source_map`
  cascade, so you lose work that was never in a seed file.
- **Watch the two `10_` files.** `schema/` has both `10_business_rules.sql` and
  `10_ingredient_sources.sql`. Applying the directory in filename order makes
  their relative order depend on the shell's sort, which is not a property
  anyone should rely on. Worth renaming one.
- **Adding a nutrition source is not a drop-in.** A second `source_id` in
  `ingredient_nutrition` needs a `data_sources` row with a `precedence` before
  `v_ingredient_nutrition` returns one value per nutrient again.

---

## Open questions for the rules team

- `matched_on.ingredients[].line_id` in the evaluate response, so a rule can
  highlight the exact ingredient line on screen rather than the whole meal.
  The engine returns `matched_on` already, but with no line id in it, so the
  backend guesses the line by matching ingredient names against step text.
- Whether `NEEDS_CONTEXT` is meant to reach a cook. Right now it renders as
  advisory text.
- Nutrient units: `recipe_nutrition.unit` is trusted as-is. Nobody has
  confirmed it is consistent across all 3600 rows.
