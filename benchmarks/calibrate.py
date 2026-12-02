"""Measure one saved model's strength on a few benchmark tasks and save the 0-100 score.

Each task in CALIBRATION is sent once, straight to the model (no retries), so a run spends at most five
requests: free-tier accounts allow about 50 a day. Code tasks score 100 when the hidden acceptance tests
pass and 0 otherwise; page tasks score the static page rubric as a percentage. A skill's score is the mean
of its tasks, and the overall score is the mean of the skills. If any request fails, nothing is saved, so
a rate limit never records a model as weak.

Calibration requires a working macOS sandbox for its Python tests.

Only coding and frontend are scored. The design skill isn't: page_rubric checks a page's structure, not
its visual quality, so a "design" score taken from it would be misleading.

    LEO_DATA_DIR=.leo-bench uv run --frozen python -m benchmarks.calibrate gpt-5.6-sol
"""
import argparse
import asyncio
import statistics
import time

from backend.config import Config
from backend.store import Store
from .isolation import IsolationUnavailable, require_isolation, run_isolated
from .run import acceptance, extract_page, find_connection, page_rubric, single
from .tasks import TASKS

CALIBRATION = {"coding": ["roman", "intervals", "ipv4"], "frontend": ["website", "landing"]}


def grade(task: dict, output: str) -> int:
    if task.get("kind") == "page":
        page = extract_page(output)
        # No page (a refusal, or advice instead of a page) is 0, not the rubric's vacuous checks on "".
        return 0 if page is None else round(page_rubric(page)[0] * 100)
    return 100 if acceptance(output, task, isolated_runner=run_isolated)[0] else 0


async def measure(store, connection: dict, prefs: dict, on_task=None) -> dict | None:
    """Score the model and save it; None (and nothing saved) if any request fails.

    on_task(task_id, result, score) is called after each request; score is None for a failed one.
    """
    require_isolation()
    tasks = {t["id"]: t for t in TASKS}
    means = {}
    for skill, ids in CALIBRATION.items():
        scores = []
        for task_id in ids:
            # A raised exception propagates before anything is saved.
            result = await single(store, connection, tasks[task_id]["prompt"], prefs, retries=0)
            if result["status"] != "completed":
                if on_task:
                    on_task(task_id, result, None)
                return None  # Stop here: the remaining requests would be spent for a score we won't save.
            scores.append(grade(tasks[task_id], result["output"]))
            if on_task:
                on_task(task_id, result, scores[-1])
        means[skill] = statistics.mean(scores)
    overall = round(statistics.mean(means.values()))
    skills = {skill: round(mean) for skill, mean in means.items()}
    store.save_measurement(connection["id"], overall, skills, time.time())
    return {"overall": overall, "skills": skills}


def print_task(task_id, result, score):
    if score is None:
        print(f"{task_id:<10} error  {result.get('error') or result['status']}", flush=True)
    else:
        print(f"{task_id:<10} {score:>3}    {result.get('seconds', '')}s", flush=True)


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("model", help="Model ID or name of one saved connection")
    parser.add_argument("--user", help="Account owning the saved model (defaults to the first account)")
    args = parser.parse_args()
    store = Store(Config())
    try:
        connection = find_connection(store, args.model, args.user)
        result = await measure(store, connection, store.preferences(), print_task)
    except IsolationUnavailable as exc:
        raise SystemExit(str(exc)) from exc
    finally:
        store.engine.dispose()
    if result is None:
        raise SystemExit(f"{connection['model']}: a request failed, nothing saved")
    skills = ", ".join(f"{skill} {score}" for skill, score in result["skills"].items())
    print(f"{connection['model']}: {result['overall']} ({skills}) saved")


if __name__ == "__main__":
    asyncio.run(main())
