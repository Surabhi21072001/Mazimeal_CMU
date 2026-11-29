import json
import sqlite3

from litellm import RateLimitError

from pipeline.domain_models import RecipeEnhancementResult
from pipeline.enhance_recipes import enhance_recipes


def database_with_recipes(*recipe_ids):
    connection = sqlite3.connect(":memory:")
    connection.executescript("""
        CREATE TABLE recipes (recipe_id, recipe_name);
        CREATE TABLE ingredients (ingredient_id, ingredient_name);
        CREATE TABLE recipe_ingredients (line_id, recipe_id, ingredient_id, quantity, unit, preparation_note,
                                         sequence_order);
        CREATE TABLE recipe_steps (recipe_id, step_number, instruction);
        INSERT INTO ingredients VALUES ('i1', 'garlic');
    """)
    for recipe_id in recipe_ids:
        connection.execute("INSERT INTO recipes VALUES (?, ?)", (recipe_id, f"Recipe {recipe_id}"))
        connection.execute("INSERT INTO recipe_ingredients VALUES (?, ?, 'i1', 1, 'clove', NULL, 1)",
                           (f"line-{recipe_id}", recipe_id))
        connection.execute("INSERT INTO recipe_steps VALUES (?, 1, 'Cook the garlic.')", (recipe_id,))
    return connection


class FakePipeline:
    """Returns the recipe unchanged; raises what `failures` maps the recipe title to."""

    def __init__(self, failures=None):
        self.failures = failures or {}
        self.titles_seen = []

    def __call__(self, recipe):
        self.titles_seen.append(recipe.title)
        if recipe.title in self.failures:
            raise self.failures[recipe.title]
        return RecipeEnhancementResult(recipe=recipe, change_log=[], stage_reports=[])


def test_saves_one_json_per_recipe(tmp_path):
    outcome = enhance_recipes(database_with_recipes("r1", "r2"), FakePipeline(), ["r1", "r2"], tmp_path)
    assert outcome["saved"] == ["r1", "r2"]
    saved = json.loads((tmp_path / "r1.json").read_text())
    assert saved["recipe_id"] == "r1" and saved["recipe"]["ingredients"] == ["1 clove garlic"]


def test_rate_limit_stops_the_batch_and_a_rerun_resumes(tmp_path):
    connection = database_with_recipes("r1", "r2", "r3")
    rate_limit = RateLimitError("daily tokens used up", llm_provider="groq", model="gpt-oss-120b")
    first = enhance_recipes(connection, FakePipeline({"Recipe r2": rate_limit}), ["r1", "r2", "r3"], tmp_path)
    assert first["saved"] == ["r1"]
    assert first["not_started"] == ["r2", "r3"]

    second_pipeline = FakePipeline()
    second = enhance_recipes(connection, second_pipeline, ["r1", "r2", "r3"], tmp_path)
    assert second["already_saved"] == ["r1"]
    assert second["saved"] == ["r2", "r3"]
    assert second_pipeline.titles_seen == ["Recipe r2", "Recipe r3"]


def test_unusable_and_failed_recipes_do_not_stop_the_batch(tmp_path):
    connection = database_with_recipes("r1", "r3")
    pipeline = FakePipeline({"Recipe r1": RuntimeError("provider error")})
    outcome = enhance_recipes(connection, pipeline, ["r1", "missing", "r3"], tmp_path)
    assert outcome["failed"] == ["r1: RuntimeError: provider error"]
    assert outcome["not_usable"] == ["missing: recipe missing not found"]
    assert outcome["saved"] == ["r3"]
    assert not (tmp_path / "r1.json").exists()
