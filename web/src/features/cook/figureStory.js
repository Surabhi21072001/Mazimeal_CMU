// The sentences behind a tap on an ingredient line or a nutrition figure.
//
// Their own module, not the panels', for two reasons. A panel that also
// exports a plain function trips react-refresh, and these are the part worth
// testing: the layout can be looked at, but whether a sentence tells the truth
// about a particular row has to be checked against real data.
//
// Every one of them is written for a cook, not for us. "grams_source" and
// "0.40x" are facts about our import pipeline; what a reader needs to know is
// whether to believe the number in front of them.

// 1.5 -> "1.5", 2.0 -> "2", 0.3333 -> "0.33"
export function num(value) {
  if (value == null) return null;
  return String(Math.round(value * 100) / 100);
}

export const ALIGN_STORY =
  "The source stores amounts and ingredient names in two separate lists, and here the lists are "
  + "different lengths - so this amount may belong to another ingredient.";

export function weightStory(item) {
  const perMeasure = item.quantity ? item.grams / item.quantity : null;
  switch (item.grams_source) {
    case "measure":
      return (
        `The source recipe gives a bare ${num(item.quantity)} with no unit. Our import matched this `
        + `ingredient to a ${item.measure}, and weighs one ${item.measure} of it at `
        + `${num(perMeasure)} g.`
      );
    case "assumed":
      return (
        "No measure matched this ingredient, so its weight is a default our import falls back to. "
        + "It is the weakest kind of guess on this list."
      );
    case "none":
      return "No weight could be worked out for this line, so it adds nothing to the figures below.";
    default:
      return null;
  }
}

export function nutrientStory(item) {
  if (item.nutrient_count == null) return null;
  if (item.nutrient_count >= 28) return "All 28 nutrients are known for this food.";
  return (
    `Only ${item.nutrient_count} of 28 nutrients are known for this food, so the totals leave the `
    + "rest of them out."
  );
}

// A line whose own weight is weak enough to mark before anyone taps it. The
// misalignment is deliberately not one of these: it is a property of the whole
// recipe, so marking every line with it would be 17 copies of one fact.
export function weakWeight(item) {
  return item.grams_source === "assumed"
    || item.grams_source === "none"
    || (item.nutrient_count != null && item.nutrient_count < 28);
}

export function ingredientStory(item) {
  const lines = [weightStory(item), nutrientStory(item)];
  if (item.quantity_aligned === false) lines.push(ALIGN_STORY);
  return lines.filter(Boolean);
}

// One nutrition figure: who produced it, and - for the ones we produced - how
// far the only available check says it can be off.
export function figureStory(item, servings, energyRatio) {
  const lines = [];
  const nutrient = item.label.toLowerCase();

  if (item.source === "published") {
    lines.push("The source published this figure with the recipe, so we use it as given.");
    if (item.derived_value != null && item.derived_over_published != null) {
      lines.push(
        `Adding it up from the ingredients ourselves gives ${item.derived_value} ${item.unit} `
        + `instead, which is ${item.derived_over_published.toFixed(2)}x the published figure.`
      );
    }
    return lines;
  }

  lines.push(
    `The source published no ${nutrient} figure, so this one is added up from the ingredients: `
    + `each line's weight in grams times that food's ${nutrient} per 100 g from USDA, divided by `
    + `${servings} servings.`
  );
  if (energyRatio != null) {
    lines.push(
      `On this recipe the calories we add up the same way come out ${energyRatio.toFixed(2)}x what `
      + "the source published, so this figure is likely to be off by roughly as much. Nothing on "
      + "the page can catch it: there is no published value for it to disagree with."
    );
  }
  return lines;
}
