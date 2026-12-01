"""Batch job: enhance remote recipes with approach B and save one JSON result per recipe.

Reads rules and recipes from the remote database (read only). Never writes to it.
Rerunning skips recipes already saved, so a batch stopped by the daily token limit resumes where it stopped.

  MAZIMEAL_DATABASE_URL=postgresql://... python -m pipeline.enhance_recipes --output-directory DIR RECIPE_ID [RECIPE_ID ...]
"""
import argparse
import json
import os
import sys
from pathlib import Path

from litellm import RateLimitError

from pipeline.nutrition_fact_repository import NutritionFactRepository, RecipeNotUsable, fetch_recipe
from pipeline.recipe_enhancement_pipeline import RecipeEnhancementPipeline

DATABASE_URL_ENV_VAR = "MAZIMEAL_DATABASE_URL"


def enhance_recipes(connection, pipeline, recipe_ids: list[str], output_directory: Path) -> dict[str, list]:
    """Returns recipe ids by outcome: saved, already_saved, not_usable, failed, not_started (after a rate limit)."""
    output_directory.mkdir(parents=True, exist_ok=True)
    outcome = {"saved": [], "already_saved": [], "not_usable": [], "failed": [], "not_started": []}
    for position, recipe_id in enumerate(recipe_ids):
        output_path = output_directory / f"{recipe_id}.json"
        if output_path.exists():
            outcome["already_saved"].append(recipe_id)
            continue
        try:
            result = pipeline(recipe=fetch_recipe(connection, recipe_id))
        except RecipeNotUsable as error:
            outcome["not_usable"].append(f"{recipe_id}: {error}")
            continue
        except RateLimitError:
            outcome["not_started"] = recipe_ids[position:]
            break
        except Exception as error:  # one bad recipe must not stop the batch
            outcome["failed"].append(f"{recipe_id}: {type(error).__name__}: {error}")
            continue
        output_path.write_text(json.dumps({"recipe_id": recipe_id, **result.model_dump()}, indent=2))
        outcome["saved"].append(recipe_id)
    return outcome


def main() -> int:
    import psycopg

    from pipeline.language_model_config import configure_language_model

    parser = argparse.ArgumentParser()
    parser.add_argument("recipe_ids", nargs="+")
    parser.add_argument("--output-directory", type=Path, required=True)
    arguments = parser.parse_args()

    configure_language_model()
    with psycopg.connect(os.environ[DATABASE_URL_ENV_VAR]) as connection:
        pipeline = RecipeEnhancementPipeline(NutritionFactRepository.from_business_rules(connection))
        outcome = enhance_recipes(connection, pipeline, arguments.recipe_ids, arguments.output_directory)
    for name, recipe_ids in outcome.items():
        print(f"{name}: {len(recipe_ids)}", *[f"  {line}" for line in recipe_ids], sep="\n")
    if outcome["not_started"]:
        print("Stopped at the rate limit. Rerun the same command later to continue.")
    return 0 if not (outcome["failed"] or outcome["not_started"]) else 1


if __name__ == "__main__":
    sys.exit(main())
