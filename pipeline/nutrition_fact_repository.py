"""All database access. No LM. Facts come from the seed JSON files or the remote business_rules table."""
import json
from pathlib import Path

from pipeline.domain_models import EvidenceSource, NutritionFact, Recipe, RecommendedAction

DEFAULT_FACTS_DIRECTORY = Path(__file__).resolve().parent / "seed_facts"
REMOTE_CATEGORIES = {"bioavailability": "bioavailability", "food_synergy": "synergy"}


class NutritionFactRepository:
    def __init__(self, fact_records: list[dict]):
        self._facts_by_rule_id: dict[str, NutritionFact] = {}
        for record in fact_records:
            fact = NutritionFact(**record)
            if fact.rule_id in self._facts_by_rule_id:
                raise ValueError(f"duplicate rule_id {fact.rule_id}")
            self._facts_by_rule_id[fact.rule_id] = fact

    @classmethod
    def from_seed_files(cls, facts_directory: Path = DEFAULT_FACTS_DIRECTORY) -> "NutritionFactRepository":
        return cls([record for facts_file in sorted(facts_directory.glob("*.json"))
                    for record in json.loads(facts_file.read_text())])

    @classmethod
    def from_business_rules(cls, connection) -> "NutritionFactRepository":
        """Active, recipe_safe bioavailability and synergy rules from the remote database (any DB-API connection)."""
        columns = ["rule_id", "rule_name", "rule_category", "action", "action_code", "recipe_engine_instruction",
                   "evidence_tier", "evidence_summary", "source_title", "source_type", "source_url", "review_date"]
        rows = _query(connection, f"""
            SELECT {', '.join(columns)} FROM business_rules
            WHERE is_active = TRUE AND automation_status = 'recipe_safe'
              AND rule_category IN ('bioavailability', 'food_synergy')
            ORDER BY rule_id""")
        return cls([_fact_record(dict(zip(columns, row))) for row in rows])

    def fetch_rule_ids(self, category: str) -> list[str]:
        return [fact.rule_id for fact in self._facts_in(category)]

    def fetch_rule_names(self, category: str) -> dict[str, str]:
        return {fact.rule_id: fact.rule_name for fact in self._facts_in(category)}

    def fetch_fact_summaries(self, category: str) -> list[str]:
        """One 'rule_id (rule name): evidence summary' line per fact. This is all a selector sees."""
        return [
            f"{fact.rule_id} ({fact.rule_name}): {fact.evidence.summary}"
            for fact in self._facts_in(category)
        ]

    def fetch_recommended_actions(self, rule_ids: list[str]) -> dict[str, RecommendedAction]:
        """Raises KeyError for an unknown rule_id."""
        return {rule_id: self._facts_by_rule_id[rule_id].action for rule_id in rule_ids}

    def fetch_evidence_sources(self, rule_ids: list[str]) -> dict[str, list[EvidenceSource]]:
        """Raises KeyError for an unknown rule_id."""
        return {rule_id: self._facts_by_rule_id[rule_id].evidence.sources for rule_id in rule_ids}

    def _facts_in(self, category: str) -> list[NutritionFact]:
        return [fact for fact in self._facts_by_rule_id.values() if fact.category == category]


class RecipeNotUsable(ValueError):
    """The recipe does not exist, or has no ingredients or no steps to enhance."""


def fetch_recipe(connection, recipe_id: str) -> Recipe:
    """A remote recipe as text lines: 'quantity unit ingredient, preparation note' and ordered steps."""
    title_rows = _query(connection, "SELECT recipe_name FROM recipes WHERE recipe_id = ?", (recipe_id,))
    if not title_rows:
        raise RecipeNotUsable(f"recipe {recipe_id} not found")
    ingredient_rows = _query(connection, """
        SELECT ri.quantity, ri.unit, i.ingredient_name, ri.preparation_note
        FROM recipe_ingredients ri JOIN ingredients i ON i.ingredient_id = ri.ingredient_id
        WHERE ri.recipe_id = ? ORDER BY ri.sequence_order, ri.line_id""", (recipe_id,))
    step_rows = _query(connection, "SELECT instruction FROM recipe_steps WHERE recipe_id = ? ORDER BY step_number",
                       (recipe_id,))
    if not ingredient_rows or not step_rows:
        raise RecipeNotUsable(f"recipe {recipe_id} has no {'ingredients' if not ingredient_rows else 'steps'}")
    return Recipe(
        title=title_rows[0][0],
        ingredients=[f"{float(quantity):g} {unit} {name}" + (f", {note}" if note else "")
                     for quantity, unit, name, note in ingredient_rows],
        steps=[instruction for (instruction,) in step_rows],
    )


def _fact_record(row: dict) -> dict:
    """One business_rules row as a fact record. A rule without its action or evidence text is an error."""
    missing = [column for column in ("action", "recipe_engine_instruction", "evidence_tier", "evidence_summary")
               if not row[column]]
    if missing:
        raise ValueError(f"{row['rule_id']} has no {', '.join(missing)}")
    return {
        "rule_id": row["rule_id"],
        "rule_name": row["rule_name"],
        "category": REMOTE_CATEGORIES[row["rule_category"]],
        "action": {"description": row["action"], "code": row["action_code"] or "",
                   "engine_instruction": row["recipe_engine_instruction"]},
        "evidence": {"tier": row["evidence_tier"], "summary": row["evidence_summary"], "sources": [{
            "title": row["source_title"] or "", "type": row["source_type"] or "",
            "url": row["source_url"] or "", "review_date": str(row["review_date"] or "")}]},
    }


def _query(connection, sql: str, parameters: tuple = ()) -> list[tuple]:
    """Runs on sqlite3 ('?') and psycopg ('%s')."""
    if not type(connection).__module__.startswith("sqlite3"):
        sql = sql.replace("?", "%s")
    cursor = connection.cursor()
    cursor.execute(sql, parameters)
    return cursor.fetchall()
