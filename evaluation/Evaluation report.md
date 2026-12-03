# Scoring report: A = AI, B = Engine

## Per recipe 
20 representative randomly selected recipes outside of training set for both engines.
One Bio - availabilities and synergies were scored, based on current agreement with Jessica.

| Recipe id   | Title                                     | Key rules (Jessica's)                                | AI run 1                                                                        | AI run 2                                                      | AI run 3                                                               | Engine run 1 | AI F1  | Engine F1 | d_i     |
| ----------- | ----------------------------------------- | ---------------------------------------------------- | ------------------------------------------------------------------------------- | ------------------------------------------------------------- | ---------------------------------------------------------------------- | ------------ | ------ | --------- | ------- |
| 150384      | Panera Broccoli Cheese Soup               | BIO-004, BIO-006, BIO-007, SYN-001                   | BIO-004, BIO-006, BIO-007, SYN-001, SYN-008                                     | BIO-004, BIO-006, BIO-007, SYN-001, SYN-008, SYN-010          | BIO-004, BIO-006, BIO-007, BIO-015                                     | BIO-007      | 0.8130 | 0.4000    | 0.4130  |
| 51140       | Granny's Slow Cooker Vegetarian Chili     | BIO-002, BIO-003, BIO-008, BIO-012                   | BIO-002, BIO-003, BIO-008, BIO-010, BIO-013, BIO-015, SYN-002, SYN-006, SYN-008 | BIO-002, BIO-003, BIO-008, BIO-013, BIO-015, SYN-008          | BIO-002, BIO-003, BIO-008, BIO-010, BIO-012, BIO-013, SYN-002, SYN-006 | BIO-003      | 0.5761 | 0.4000    | 0.1761  |
| 14684       | Vegetarian Lasagna                        | BIO-004, BIO-005, SYN-001                            | BIO-004, SYN-001, SYN-008                                                       | BIO-003, BIO-004, SYN-001, SYN-008                            | BIO-003, BIO-004, SYN-001, SYN-008                                     | BIO-011      | 0.6032 | 0.0000    | 0.6032  |
| 115929      | Vegan Cornbread                           | BIO-010, BIO-013, SYN-001                            | BIO-010, BIO-013, SYN-001, SYN-008                                              | BIO-013                                                       | BIO-010, BIO-013                                                       | (none)       | 0.7190 | 0.0000    | 0.7190  |
| 14303       | Spicy Chickpeas                           | BIO-008, BIO-012                                     | BIO-008, BIO-012, BIO-014                                                       | BIO-008, BIO-010, BIO-012, BIO-014                            | BIO-008, BIO-014                                                       | (none)       | 0.6556 | 0.0000    | 0.6556  |
| 52253       | Big Thicket Chicken and Dumplings         | BIO-004, BIO-015, SYN-001                            | BIO-004, BIO-015, SYN-010                                                       | BIO-004, BIO-015, SYN-010                                     | BIO-004, BIO-015, SYN-010                                              | BIO-011      | 0.6667 | 0.0000    | 0.6667  |
| 115153      | Cauliflower Popcorn - Roasted Cauliflower | BIO-006, BIO-007                                     | BIO-006, SYN-001, SYN-008                                                       | BIO-006, SYN-001, SYN-008                                     | BIO-006, SYN-001, SYN-008                                              | (none)       | 0.4000 | 0.0000    | 0.4000  |
| 60350       | Easy Stove-Top Macaroni & Cheese          | (none)                                               | BIO-015                                                                         | BIO-010, BIO-015                                              | BIO-010, BIO-015                                                       | (none)       | 0.0000 | 1.0000    | -1.0000 |
| 100464      | Healthy Granola                           | BIO-014, SYN-001                                     | BIO-010, BIO-014, SYN-001, SYN-008                                              | BIO-010, BIO-014, SYN-001, SYN-008                            | BIO-010, BIO-014, SYN-001, SYN-008                                     | (none)       | 0.6667 | 0.0000    | 0.6667  |
| 21084       | Bob's White Chili                         | BIO-002, BIO-008, BIO-012, SYN-001                   | BIO-002, BIO-008, BIO-015, SYN-001, SYN-008                                     | BIO-002, BIO-008, BIO-015, SYN-001, SYN-008                   | BIO-002, BIO-008, BIO-015, SYN-008                                     | (none)       | 0.6111 | 0.0000    | 0.6111  |
| 8486        | Chicken, Broccoli and Rice Casserole      | BIO-006, BIO-007, SYN-001                            | BIO-002, BIO-006, BIO-007, BIO-010, SYN-001, SYN-008, SYN-010                   | BIO-002, BIO-006, BIO-007, BIO-010, SYN-001, SYN-008, SYN-010 | BIO-002, BIO-006, BIO-007, BIO-010, SYN-008                            | BIO-007      | 0.5667 | 0.5000    | 0.0667  |
| 96154       | Chicken Salad for Sandwiches              | BIO-015                                              | BIO-014, BIO-015                                                                | BIO-015                                                       | BIO-014, BIO-015                                                       | (none)       | 0.7778 | 0.0000    | 0.7778  |
| 13467       | Honey Pecan Chicken Cutlets               | (none)                                               | BIO-014                                                                         | BIO-014, SYN-001, SYN-008                                     | BIO-014                                                                | (none)       | 0.0000 | 1.0000    | -1.0000 |
| 519         | Spicy Hash Browns - Homemade              | (none)                                               | SYN-001, SYN-008                                                                | SYN-008                                                       | SYN-008                                                                | (none)       | 0.0000 | 1.0000    | -1.0000 |
| 151785      | Baked Parmesan Fish                       | (none)                                               | (none)                                                                          | (none)                                                        | (none)                                                                 | BIO-011      | 1.0000 | 0.0000    | 1.0000  |
| 27210       | Best Grilled Pork Chops                   | BIO-002                                              | BIO-002                                                                         | BIO-002                                                       | BIO-002                                                                | (none)       | 1.0000 | 0.0000    | 1.0000  |
| 35450       | Best Grape Salad                          | (none)                                               | SYN-008                                                                         | SYN-010                                                       | SYN-010                                                                | (none)       | 0.0000 | 1.0000    | -1.0000 |
| 34881       | Black Bean and Tortilla Bake              | BIO-002, BIO-008, BIO-012, BIO-013, SYN-001, SYN-008 | BIO-002, BIO-003, BIO-008, BIO-012                                              | BIO-002, BIO-008, BIO-010, BIO-012, SYN-010                   | BIO-002, BIO-003, BIO-008, BIO-012                                     | (none)       | 0.5818 | 0.0000    | 0.5818  |
| 110071      | Kale Chips                                | BIO-006, BIO-007                                     | BIO-006                                                                         | BIO-006, SYN-001                                              | BIO-006, SYN-001, SYN-008                                              | (none)       | 0.5222 | 0.0000    | 0.5222  |
| SYNTHETIC-1 | Sourdough Lentil Soup with Lemon          | BIO-008                                              | BIO-008, BIO-015                                                                | BIO-008, BIO-015                                              | BIO-008, BIO-015                                                       | (none)       | 0.6667 | 0.0000    | 0.6667  |
## Scoring

1. For each recipe, code compares a system's (AI or Rule based) rules selection with Jessica's: 
	1. matches -> True Positive (TP)
	2. extras -> False Positive (FP)
	3. missed -> False Negative (FN)
2. Formulas :
	- precision = TP / (TP + FP)
	- recall = TP / (TP + FN)
	- F1 = 2·TP / (2·TP + FP + FN)
		- e.i F1 per recipe = 2 × matches / (2 × matches + extras + missed). If both lists are empty, F1 = 1.
3. Report precision, recall and rules picked per recipe for each system. 
4. AI system has 3 runs result averaged out because selections can change from run to run, so 3 runs average is a good estimate of selection.


**Answer key:** 
- For each recipe, Jessica's rules are the union of her "Bioavailability rules that apply" and "Synergy rules that apply" cells. The scorer takes every id matching BIO-nnn or SYN-nnn from those cells. 
- An empty cell means no rule applies (her instructions say so). 
- We do not score the Already applied" cells are not scored. 
- For the AI, precision and recall pool all 3 runs as well as all 20 recipes.

## Per system

| System | Mean F1 | Precision | Recall | Rules per recipe |
|---|---|---|---|---|
| AI | 0.5413 | 0.5056 | 0.7317 | 2.97 |
| Engine | 0.2650 | 0.5000 | 0.0732 | 0.30 |
**Interpretation** : 
- The AI system outperforms the rule engine across all evaluation metrics achieving more than double the Mean F1 score. - AI engine performance is thus better at comprehnsive rule discovery, capturing over 73% of expected rules without sacrificing accuracy.
	- **Higher Recall.** It avoids skipping recipes and finds up to 10 times more valid rules than the static engine.
	- **Maintained Precision.** It increases output volume while keeping false positives at or below the rule engine's baseline.
- The AI beat the rule based on all recipes excerpt those with no rules applicable.
- The Rule based failed to output "Applicable" Rule for more than half of the recipes with most of the identified rules have the "need context"
- Both systems are right about half the time when they generate a rule (0.5056 for AI vs. 0.5000 for Engine) - meaning half of its generated rules are false positives or extra.
## Per-recipe F1 differences (d_i = F1_A - F1_B)

![Per-recipe F1 differences](f1_differences.png)

## Paired t-test on d_i = F1_A - F1_B

H0: mean d = 0. H1: mean d ≠ 0. Two-tailed, alpha 0.05.

- n = 20
- d̄ = 0.2763
- s_d = 0.6910
- t = 1.7883
- df = 19
- p = 0.0897
- 95% interval for mean d: [-0.0471, 0.5997]
- Reject H0 at alpha 0.05: no

We failed to reject the null hypothesis, mainly because of low power. The low power came from the 5 recipes where Jessica selected no rules. 

On those recipes, F1 can only be 1 or 0 and a system that selects nothing scores 1, but a system that selects even one rule scores 0 per our design. On 4 of them, the AI selected one to three rules, so it scored 0 while the rule-based engine, which selected nothing, scored 1. Each of these recipes gave a difference of -1, which pulled the average F1 difference down and greatly increased its standard deviation (s_d = 0.69). So the test lost much of its power, but it doesn't make the result invalid or biased toward either system by design. It just made the test much less able to detect a difference.

On our own reading, the rules the AI selected on these 4 recipes do not appear harmful but more as false positives, that is, extra rules. These 4 recipes are also the only ones where the rule-based engine outperformed the AI. It did so by selecting nothing. That is its usual behaviour, since it can only repetitively confirm 4 (BIO-002, BIO-003, BIO-007 and BIO-011.) of the 20 scored rules and selected nothing on 13 of the 20 recipes.

An exploratory analysis, after seeing the results, on the 15 recipes where at least one rule applies shows the AI ahead on all 15 (mean F1 difference 0.57, 95% CI [0.44, 0.70]), with - p < 0.0001 making the difference stat significant. See below.

## Exploratory: recipes with at least one rule in the key

Dropped (no rule in the key): Easy Stove-Top Macaroni & Cheese, Honey Pecan Chicken Cutlets, Spicy Hash Browns - Homemade, Baked Parmesan Fish, Best Grape Salad.

| System | Mean F1 |
| ------ | ------- |
| AI     | 0.6551  |
| Engine | 0.0867  |

AI better on 15 of 15 recipes.

- n = 15
- d̄ = 0.5684
- s_d = 0.2319
- t = 9.4932
- df = 14
- p < 0.0001
- 95% interval for mean d: [0.4400, 0.6969]
- p below 0.05 (rejection): yes

## Subset rules (where engine can identify )

The engine can evaluate only 4 of the 20 scored rules, while the other 16 are consistently classified as "needs context." This limits its performance on the full set because it cannot even attempt to identify most of the applicable rules. To make the comparison fairer, we also evaluate both systems on a restricted subset containing only the 4 rules the engine was designed to assess. Importantly, this subset only filters rules - all 20 recipes remain in the evaluation, but the other 16 rules are excluded from both Jessica's reference labels and the systems' predictions before scoring.

On this restricted subset, recipes where both Jessica's reference labels and a system's predictions are empty receive an F1 score of 1, which increases the mean F1 score. However, these cases do not affect precision or recall because there are no positive predictions or actual positives to evaluate.

For example, on Granny's Vegetarian Chili, Jessica identified four applicable rules, but only two fall within the restricted subset. The AI correctly identified both rules in all three runs, achieving a perfect score. The engine identified only one of the two, finding half of the applicable rules.

| System | Mean F1 | Precision | Recall |
|---|---|---|---|
| AI | 0.8389 | 0.7500 | 0.7778 |
| Engine | 0.5833 | 0.5000 | 0.3333 |

So restricted to the rules the engine can decide, the AI found more of the right rules and made fewer wrong picks.