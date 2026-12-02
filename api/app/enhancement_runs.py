"""Running the rewrite pipeline from the review screen, and watching it run.

The client's requirement was a button: press it for a recipe, the pipeline does
its job, and the selected rules and the rewrite appear beside the original. This
is that button's back end.

Why a job and not a request
---------------------------
One real run measured 123 seconds and nine model calls against gpt-oss-120b. A
request held open that long dies in the browser long before the platform minds,
so the POST starts the work and returns an id, and the screen polls. The stages
reported are the pipeline's own three, driven here one at a time through its
public methods, so the progress a reviewer watches is where the work actually is
rather than a timer pretending.

Why in memory
-------------
A run's RESULT is durable - it lands in recipe_enhancements through the same
upload path a file takes, with the same verification - so the only thing held
here is the progress of work still happening. If the process restarts mid-run
(a deploy, or a free instance spinning down) that progress is lost and the poll
answers "unknown run": the screen then says the run was interrupted and points
at the queue, where the rewrite either arrived or did not. Nothing is left half
written, so a table to survive the restart would buy only a nicer sentence.

One run at a time, on purpose. The free host has a tenth of a CPU and the model
has a daily token budget that two runs would race through twice as fast.
"""
from __future__ import annotations

import os
import sys
import threading
import time
import uuid
from pathlib import Path

from fastapi import HTTPException

from . import enhancements
from .supabase_repo import _connect, _resolve

# The pipeline is a top-level package in this repository, beside api/ rather
# than inside it, and the server is started with `uvicorn --app-dir api`, which
# puts api/ on the path and not the repository root. So `import pipeline` fails
# unless the root is added, and it is added here rather than through PYTHONPATH
# in render.yaml: an env var that has to be right for an import to work is an
# env var somebody will one day forget, and the failure reads as "the pipeline
# is not installed" when it is sitting right there.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.append(str(_REPO_ROOT))

KEY_ENV = "GPT_OSS_120B_API_KEY"
MODEL_NAME = "gpt-oss-120b"

# Rough, from the one measured run: 123s and ~25k tokens. Shown before the
# button is pressed, because the budget is shared and a press is not free.
TYPICAL_SECONDS = 130
TYPICAL_TOKENS = 25_000

# A run that ended because the model proposed nothing, rather than because
# anything went wrong. `status` stays "failed" - nothing was stored, and the
# polling and the button both key off that - but the screen reads this instead.
NO_CHANGES_PROPOSED = "no_changes_proposed"

STAGES = (
    "reading the rules",
    "judging the bioavailability rules",
    "judging the synergy rules",
    "rewriting the recipe",
    "checking the rewrite",
)

_runs: dict[str, dict] = {}
_lock = threading.Lock()


def _pipeline_import_error() -> str | None:
    """None when the pipeline package is importable, else why it is not.

    It lives outside this app (pipeline/, its own requirements) and is imported
    lazily so the API starts and serves every other endpoint whether or not it
    is present. A deployment without it answers "not installed" instead of
    failing at startup.
    """
    try:
        import pipeline.recipe_enhancement_pipeline  # noqa: F401
    except Exception as error:
        return f"{type(error).__name__}: {error}"
    return None


def capability(recipe_id: str | None = None) -> dict:
    """Whether a run is possible, why not, and what it would cost.

    Also what has already been run for this recipe. Pressing the button twice
    spends another ~25k tokens of a shared daily budget to answer a question
    already answered, so the screen needs to be able to say so.
    """
    missing = _pipeline_import_error()
    state = {
        "can_run": bool(not missing and os.environ.get(KEY_ENV)),
        "pipeline_installed": missing is None,
        "pipeline_error": missing,
        "model_key_configured": bool(os.environ.get(KEY_ENV)),
        "model": MODEL_NAME,
        "typical_seconds": TYPICAL_SECONDS,
        "typical_tokens": TYPICAL_TOKENS,
        "busy_with": _busy_recipe(),
        # Parked, not forgotten. Both of these mean work nobody watches, and the
        # one real run produced a change that needed refusing, so neither is on.
        "batch_enabled": False,
        "skip_review_enabled": False,
        "parked_reason": (
            "A batch runs unwatched, and the first real rewrite contained a change a reviewer "
            "had to refuse. It would also spend the whole daily token budget in one press."
        ),
    }
    if recipe_id:
        state["recipe_id"] = recipe_id
        history = enhancements.for_recipe(recipe_id)
        # A rewrite still waiting for review is the one thing that stops a run,
        # so the screen gets it as its own field rather than having to work it
        # out of the history.
        waiting = next((r for r in history if r["review"]["outcome"] is None), None)
        state["waiting_for_review"] = None if waiting is None else {
            "enhancement_id": waiting["enhancement_id"],
            "author": waiting["author"],
            "created_at": waiting["created_at"],
            "changes": len(waiting["change_log"]),
        }
        state["already_run"] = [
            {
                "enhancement_id": record["enhancement_id"],
                "author": record["author"],
                "created_at": record["created_at"],
                "outcome": record["review"]["outcome"],
                "changes": len(record["change_log"]),
                # Whether a cook reads it right now, which is not the same as
                # whether it was approved: an approved rewrite can have been
                # replaced by a later one or withdrawn.
                "live": record["review"]["outcome"] == "applied"
                        and record["superseded"] is None and record["withdrawn"] is None,
                "withdrawn": record["withdrawn"] is not None,
            }
            for record in history
        ]
    return state


def _busy_recipe() -> str | None:
    with _lock:
        for run in _runs.values():
            if run["status"] in ("queued", "running"):
                return run["recipe_id"]
    return None


def _refuse_if_busy(held: bool = False) -> None:
    """Raise 409 when a run is already in flight. `held` when _lock is ours."""
    def look():
        return next((r for r in _runs.values() if r["status"] in ("queued", "running")), None)

    busy = look() if held else None
    if not held:
        with _lock:
            busy = look()
    if busy:
        raise HTTPException(
            status_code=409,
            detail={"error": "already_running", "recipe_id": busy["recipe_id"],
                    "run_id": busy["run_id"],
                    "hint": "One run at a time: the host has a tenth of a CPU and the "
                            "token budget is shared."},
        )


def start(recipe_id: str, requested_by: str) -> dict:
    """Begin one run. Raises rather than queueing when another is in flight."""
    if not requested_by:
        raise HTTPException(status_code=400, detail={"error": "no_caller_on_token"})
    missing = _pipeline_import_error()
    if missing:
        raise HTTPException(
            status_code=503,
            detail={"error": "pipeline_not_installed", "detail": missing,
                    "hint": "The rewrite pipeline is not part of this deployment."},
        )
    if not os.environ.get(KEY_ENV):
        raise HTTPException(
            status_code=503,
            detail={"error": "no_model_key",
                    "hint": f"Set {KEY_ENV} on the API host. Rewrites already stored still work without it."},
        )
    # A clash with another run is decided in memory, so it is decided first: a
    # 409 for it should not cost a database round trip.
    _refuse_if_busy()

    db_id = _resolve(recipe_id)
    if not db_id:
        raise HTTPException(status_code=404, detail={"error": "unknown_recipe", "recipe_id": recipe_id})

    # Refused here rather than two minutes and 25k tokens later, when the
    # result would hit the same gate on its way into the queue. A recipe whose
    # rewrite has been decided - approved or rejected - can be run again; what
    # cannot happen is two rewrites waiting with nothing to say which is meant.
    waiting = next(
        (r for r in enhancements.for_recipe(recipe_id) if r["review"]["outcome"] is None), None
    )
    if waiting:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "already_waiting_for_review",
                "recipe_id": recipe_id,
                "enhancement_id": waiting["enhancement_id"],
                "changes": len(waiting["change_log"]),
                "hint": "This recipe already has a rewrite waiting for review. Decide that one "
                        "first; approving the next rewrite replaces it rather than competing.",
            },
        )

    with _lock:
        # Again, and this time holding the lock through the registration: the
        # read above is not inside it, so another request could have started
        # one in between.
        _refuse_if_busy(held=True)
        run_id = str(uuid.uuid4())
        _runs[run_id] = {
            "run_id": run_id,
            "recipe_id": recipe_id,
            "requested_by": requested_by,
            "status": "queued",
            "stage": STAGES[0],
            "stage_number": 1,
            "stages": list(STAGES),
            "started_at": time.time(),
            "finished_at": None,
            "enhancement_id": None,
            "error": None,
            "problems": [],
        }

    threading.Thread(target=_work, args=(run_id, recipe_id, db_id, requested_by), daemon=True).start()
    return status(run_id)


def status(run_id: str) -> dict:
    with _lock:
        run = _runs.get(run_id)
        if run is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "unknown_run",
                        "hint": "Progress is only kept while the run is happening, so a restart "
                                "loses it. The rewrite itself either reached the queue or did not."},
            )
        state = dict(run)
    state["elapsed_seconds"] = round((state["finished_at"] or time.time()) - state["started_at"])
    state.pop("started_at", None)
    state.pop("finished_at", None)
    return state


def _advance(run_id: str, stage_number: int) -> None:
    with _lock:
        run = _runs.get(run_id)
        if run:
            run["status"] = "running"
            run["stage_number"] = stage_number
            run["stage"] = STAGES[stage_number - 1]


def _finish(run_id: str, **fields) -> None:
    with _lock:
        run = _runs.get(run_id)
        if run:
            run.update(fields)
            run["finished_at"] = time.time()


def _work(run_id: str, recipe_id: str, db_id: str, requested_by: str) -> None:
    """The run itself. Every failure ends as a recorded status, never a crash.

    The result goes through enhancements.upload, the same gate a hand-uploaded
    file passes: it is verified against this recipe's own rows and it arrives
    undecided. A rewrite the pipeline produced is not more trustworthy than one
    somebody mailed us, and its governance says nothing about whether a
    technique is adequate - the run that proved this out proposed resting a
    batter 30 minutes "to develop a mild fermentation".
    """
    try:
        from pipeline.language_model_config import configure_language_model
        from pipeline.nutrition_fact_repository import NutritionFactRepository, fetch_recipe
        from pipeline.recipe_enhancement_pipeline import RecipeEnhancementPipeline

        configure_language_model()
        _advance(run_id, 1)
        with _connect() as conn:
            repository = NutritionFactRepository.from_business_rules(conn)
            recipe = fetch_recipe(conn, db_id)

        pipeline = RecipeEnhancementPipeline(repository)

        # The pipeline's own forward() does these three in order. Driving them
        # here instead reports which one is happening, using its public methods
        # and changing nothing about what it does.
        _advance(run_id, 2)
        bio_facts, bio_report = pipeline.select_bioavailability_facts(recipe)
        _advance(run_id, 3)
        synergy_facts, synergy_report = pipeline.select_synergy_facts(recipe, bio_facts)
        _advance(run_id, 4)
        result = pipeline.apply_recommended_actions(recipe, bio_facts + synergy_facts)
        result.stage_reports = [bio_report, synergy_report] + result.stage_reports

        _advance(run_id, 5)
        payload = {"recipe_id": recipe_id, "model": MODEL_NAME, **result.model_dump()}
        record = enhancements.upload(recipe_id, payload, uploaded_by=requested_by, model=MODEL_NAME)
        _finish(run_id, status="done", enhancement_id=record["enhancement_id"],
                stage="done", stage_number=len(STAGES))
    except HTTPException as refused:
        # The commonest one: the Chef's governance refused every attempt, so the
        # pipeline returned the original recipe with an empty change log and
        # upload declined it. That is a real outcome, not an error, and it gets
        # its own key so the screen can show it as one instead of as a breakage.
        detail = refused.detail if isinstance(refused.detail, dict) else {"error": str(refused.detail)}
        problems = detail.get("problems") or []
        error = detail.get("error") or "refused"
        if enhancements.NO_CHANGES in problems:
            error, problems = NO_CHANGES_PROPOSED, []
        _finish(run_id, status="failed", error=error, problems=problems)
    except Exception as error:
        name = type(error).__name__
        if "RateLimit" in name:
            _finish(run_id, status="failed", error="rate_limited",
                    problems=["The model's daily budget is used up. Rewrites already stored still work."])
        else:
            _finish(run_id, status="failed", error=f"{name}: {error}"[:300])
