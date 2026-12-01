import json
import sqlite3

import pytest

from pipeline.nutrition_fact_repository import (
    DEFAULT_FACTS_DIRECTORY, NutritionFactRepository, RecipeNotUsable, fetch_recipe,
)

repository = NutritionFactRepository.from_seed_files()


def test_seed_counts_per_category():
    assert len(repository.fetch_rule_ids("bioavailability")) == 13
    assert len(repository.fetch_rule_ids("synergy")) == 7


def test_summaries_are_rule_id_name_and_summary_only():
    summaries = repository.fetch_fact_summaries("synergy")
    assert summaries[0].startswith("SYN-001 (Vitamin C with nonheme iron): Human absorption research")
    assert all(line.startswith("SYN-") for line in summaries)


def test_recommended_actions_for_selected_ids_only():
    actions = repository.fetch_recommended_actions(["BIO-002"])
    assert list(actions) == ["BIO-002"]
    assert actions["BIO-002"].code == "PROC_CRUSH_REST"


def test_evidence_sources():
    sources = repository.fetch_evidence_sources(["SYN-001"])
    assert sources["SYN-001"][0].url.startswith("https://ods.od.nih.gov")


def test_unknown_rule_id_raises():
    with pytest.raises(KeyError):
        repository.fetch_recommended_actions(["BIO-999"])


def test_duplicate_rule_id_across_files_raises(tmp_path):
    seed = json.loads((DEFAULT_FACTS_DIRECTORY / "synergy.json").read_text())[0]
    (tmp_path / "a.json").write_text(json.dumps([seed]))
    (tmp_path / "b.json").write_text(json.dumps([seed]))
    with pytest.raises(ValueError):
        NutritionFactRepository.from_seed_files(tmp_path)


BUSINESS_RULE_COLUMNS = ["rule_id", "rule_name", "rule_category", "action", "action_code",
                         "recipe_engine_instruction", "evidence_tier", "evidence_summary", "source_title",
                         "source_type", "source_url", "review_date", "is_active", "automation_status"]


def business_rule(rule_id, category="bioavailability", status="recipe_safe", active=True, summary="Summary."):
    return (rule_id, f"Name {rule_id}", category, "Do it", "CODE", "Instruction.", "A", summary,
            "Title", "review", "https://example.org", "2026-09-17", active, status)


def remote_database(*rules):
    connection = sqlite3.connect(":memory:")
    connection.execute(f"CREATE TABLE business_rules ({', '.join(BUSINESS_RULE_COLUMNS)})")
    connection.executemany(f"INSERT INTO business_rules VALUES ({', '.join('?' * len(BUSINESS_RULE_COLUMNS))})", rules)
    return connection


def test_business_rules_keep_only_active_recipe_safe_bio_and_synergy():
    connection = remote_database(
        business_rule("BIO-001"), business_rule("SYN-001", category="food_synergy"),
        business_rule("BIO-002", status="conditional"), business_rule("BIO-003", active=False),
        business_rule("INH-001", category="inhibitor"))
    remote = NutritionFactRepository.from_business_rules(connection)
    assert remote.fetch_rule_ids("bioavailability") == ["BIO-001"]
    assert remote.fetch_rule_ids("synergy") == ["SYN-001"]
    assert remote.fetch_fact_summaries("bioavailability") == ["BIO-001 (Name BIO-001): Summary."]
    assert remote.fetch_recommended_actions(["BIO-001"])["BIO-001"].engine_instruction == "Instruction."
    assert remote.fetch_evidence_sources(["SYN-001"])["SYN-001"][0].url == "https://example.org"


def test_business_rule_without_evidence_summary_raises():
    with pytest.raises(ValueError, match="BIO-001 has no evidence_summary"):
        NutritionFactRepository.from_business_rules(remote_database(business_rule("BIO-001", summary=None)))


def test_fetch_recipe_builds_text_lines_in_order():
    connection = sqlite3.connect(":memory:")
    connection.executescript("""
        CREATE TABLE recipes (recipe_id, recipe_name);
        CREATE TABLE ingredients (ingredient_id, ingredient_name);
        CREATE TABLE recipe_ingredients (line_id, recipe_id, ingredient_id, quantity, unit, preparation_note,
                                         sequence_order);
        CREATE TABLE recipe_steps (recipe_id, step_number, instruction);
        INSERT INTO recipes VALUES ('r1', 'Garlic Beans'), ('r2', 'Other');
        INSERT INTO ingredients VALUES ('i1', 'garlic'), ('i2', 'black beans');
        INSERT INTO recipe_ingredients VALUES ('l2', 'r1', 'i2', 1.5, 'cup', NULL, 2),
                                              ('l1', 'r1', 'i1', 4, 'clove', 'minced', 1),
                                              ('l3', 'r2', 'i1', 1, 'clove', NULL, 1);
        INSERT INTO recipe_steps VALUES ('r1', 2, 'Add the beans.'), ('r1', 1, 'Cook the garlic.');
    """)
    recipe = fetch_recipe(connection, "r1")
    assert recipe.title == "Garlic Beans"
    assert recipe.ingredients == ["4 clove garlic, minced", "1.5 cup black beans"]
    assert recipe.steps == ["Cook the garlic.", "Add the beans."]


def recipe_database():
    connection = sqlite3.connect(":memory:")
    connection.executescript("""
        CREATE TABLE recipes (recipe_id, recipe_name);
        CREATE TABLE ingredients (ingredient_id, ingredient_name);
        CREATE TABLE recipe_ingredients (line_id, recipe_id, ingredient_id, quantity, unit, preparation_note,
                                         sequence_order);
        CREATE TABLE recipe_steps (recipe_id, step_number, instruction);
        INSERT INTO recipes VALUES ('no-steps', 'No Steps'), ('no-ingredients', 'No Ingredients');
        INSERT INTO ingredients VALUES ('i1', 'garlic');
        INSERT INTO recipe_ingredients VALUES ('l1', 'no-steps', 'i1', 1, 'clove', NULL, 1);
        INSERT INTO recipe_steps VALUES ('no-ingredients', 1, 'Boil water.');
    """)
    return connection


@pytest.mark.parametrize("recipe_id, message", [
    ("missing", "recipe missing not found"),
    ("no-steps", "recipe no-steps has no steps"),
    ("no-ingredients", "recipe no-ingredients has no ingredients"),
])
def test_unusable_recipe_raises(recipe_id, message):
    with pytest.raises(RecipeNotUsable, match=message):
        fetch_recipe(recipe_database(), recipe_id)
