"""Homework 3 controller: 200 orders in groups, one interruption, limits, reviews, summary.json.

Built on the course's own helpers, so every step is the one the lessons teach:

- `batch_jobs.SpotBatch.submit`: one Spot Job per group, with a Job receipt so rerunning a
  cell (or restarting the kernel) reuses the Job instead of paying for a second one (3.1).
- `spot_resume`: the pausing worker for the interrupted group, cancel-and-wait, the
  fingerprint snapshot, and the IDs the replacement actually drew (3.2).
- `batch_costs.review_picture`: the picture judge, with my own brief (3.3).
- Limits checked before every wave: budget, deadline, minimum pass rate (3.4).

The plan, with `group_size=50` and `parallel=2` (my quota: 2 preemptible VMs):

    wave 1:  group-1 (pauses after 5 pictures) + group-2
             cancel group-1 -> snapshot its complete PNGs -> group-1-resume gets only the rest
    reviews of everything wave 1 saved, then the limit check
    wave 2:  group-3 + group-4, then their reviews
    summary.json in the homework's template

All state lives in the bucket and in the run's local folder (`<repo>/runs/hw3/<run_id>`, see
`use_short_folder`), so after a kernel restart the same cells continue the same run.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import batch_jobs
from batch_costs import review_picture
from batch_jobs import Order, SpotBatch, wait_for_jobs
from hw3_orders import judge_brief
from module2 import LLMPrice
from spot_resume import (
    cancel_and_wait,
    drawn_order_ids,
    fingerprints,
    finished_time,
    first_snapshot,
    job_info,
    save_json,
    submit_pausing_worker,
    wait_for_pictures,
)

INTERRUPTED = "group-1"
REPLACEMENT = "group-1-resume"
JUDGE_PRICE = LLMPrice(input_per_m=0.10, output_per_m=0.30)  # the lessons' Gemma 3 27B price


@dataclass(frozen=True)
class Limits:
    """Chosen before launch (lesson 3.4). Checked before each wave of Jobs."""

    budget_usd: float = 2.00  # stop before a wave that could take total spend above this
    deadline_min: float = 60.0  # from the first submission; no new wave after it
    min_pass_rate: float = 0.30  # cumulative PASS / reviewed; no new wave below it
    job_timeout: str = "30m"  # every Job, the replacement included (Nebius stops it)
    est_job_min: float = 12.0  # planning allowance per Job: startup + load + 50 pictures
    est_review_usd: float = 0.0005  # planning allowance per review


@dataclass(frozen=True)
class Rates:
    """USD per H100-hour. Read them from the Nebius price pages on the run day."""

    spot: float
    on_demand: float
    read_on: str  # the date I read them


# --- the plan ----------------------------------------------------------------------------------


def split_groups(orders: list[Order], size: int) -> dict[str, list[Order]]:
    """group-1, group-2, ... of at most `size` orders, in CSV order."""
    return {
        f"group-{n}": orders[start : start + size]
        for n, start in enumerate(range(0, len(orders), size), start=1)
    }


def waves(groups: dict[str, list[Order]], parallel: int) -> list[list[str]]:
    """Wave 1 = the interrupted group + (parallel - 1) others; then `parallel` at a time."""
    others = [label for label in groups if label != INTERRUPTED]
    first = [INTERRUPTED, *others[: parallel - 1]]
    rest = others[parallel - 1 :]
    return [first, *[rest[i : i + parallel] for i in range(0, len(rest), parallel)]]


def predict(groups: dict[str, list[Order]], parallel: int, limits: Limits, rates: Rates) -> dict:
    """Rough wall time and cost before launch, from the 3.3 recording: startup + load
    6.6 min per Job, about 1 s per picture."""
    startup_min, picture_min = 6.6, 1 / 60
    plan = waves(groups, parallel)
    job_minutes = [startup_min + len(groups[g]) * picture_min for g in groups]
    # The interrupted group pays a second startup for its replacement.
    job_minutes.append(startup_min + len(groups[INTERRUPTED]) * picture_min)
    wall = sum(max(startup_min + len(groups[g]) * picture_min for g in wave) for wave in plan)
    wall += startup_min + 1.0  # cancel, then the replacement's startup
    gpu_usd = sum(job_minutes) / 60 * rates.spot
    reviews = sum(len(g) for g in groups.values())
    return {
        "jobs": len(groups) + 1,
        "gpu_minutes": round(sum(job_minutes), 1),
        "predicted_wall_min": round(wall, 1),
        "predicted_gpu_usd": round(gpu_usd, 3),
        "predicted_review_usd": round(reviews * limits.est_review_usd, 3),
        "predicted_total_usd": round(gpu_usd + reviews * limits.est_review_usd, 3),
        "budget_check_usd": round(
            len(job_minutes) * limits.est_job_min / 60 * rates.spot
            + reviews * limits.est_review_usd,
            3,
        ),
    }


# --- local run state ---------------------------------------------------------------------------


def _state_path(batch: SpotBatch):
    return batch.folder / "hw3-state.json"


def load_state(batch: SpotBatch) -> dict[str, Any]:
    path = _state_path(batch)
    if path.exists():
        return json.loads(path.read_text())
    return {"jobs": {}, "first_submit": None, "stop_reason": None, "waves_done": []}


def save_state(batch: SpotBatch, state: dict[str, Any]) -> None:
    path = _state_path(batch)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    tmp.replace(path)


def record_job(batch: SpotBatch, label: str, job_id: str) -> None:
    state = load_state(batch)
    state["jobs"][label] = job_id
    state["first_submit"] = state["first_submit"] or datetime.now(UTC).isoformat()
    save_state(batch, state)


# --- running the groups ------------------------------------------------------------------------


LOCAL_RUNS = Path(__file__).resolve().parents[2] / "runs" / "hw3"  # git ignores runs/


def use_short_folder(batch: SpotBatch) -> None:
    """Keep this run's local files in <repo>/runs/hw3/<run_id>.

    SpotBatch puts them in code/runs/<project>/<bucket>/<run_id>, and review_picture adds
    reviews/<group>/<order>/<64-character hash>.tmp. With my project and bucket names that
    path is over Windows' 260-character limit, so saving a review would fail. The bucket
    keys don't change. Call it right after creating the SpotBatch, before any submit.
    """
    batch.folder = LOCAL_RUNS / batch.run_id
    batch.folder.mkdir(parents=True, exist_ok=True)


def use_timeout(limits: Limits) -> None:
    """Every Job this kernel submits gets the homework's timeout."""
    batch_jobs.JOB_TIMEOUT = limits.job_timeout


def submit_group(batch: SpotBatch, label: str, orders: list[Order]) -> str:
    job_id = batch.submit(label, orders)
    record_job(batch, label, job_id)
    print(f"{label}: {len(orders)} orders -> Job {job_id}")
    return job_id


def start_interrupted_group(batch: SpotBatch, orders: list[Order], pause_after: int) -> str:
    """The course's pausing worker: draws `pause_after` pictures, then waits to be cancelled."""
    job_id = submit_pausing_worker(batch, INTERRUPTED, orders, pause_after)
    record_job(batch, INTERRUPTED, job_id)
    print(f"{INTERRUPTED}: {len(orders)} orders -> Job {job_id} (pauses after {pause_after})")
    return job_id


def interrupt(batch: SpotBatch, job_id: str, orders: list[Order], pause_after: int):
    """Wait for a few pictures, cancel the Job, snapshot the complete PNGs.

    Returns (before, remaining): fingerprints of the saved pictures, and the orders the
    replacement must draw.
    """
    wait_for_pictures(batch, job_id, INTERRUPTED, pause_after)
    state = cancel_and_wait(job_id, INTERRUPTED)
    print(f"{INTERRUPTED} stopped: {state}")
    before = first_snapshot(batch, INTERRUPTED)  # saved once as before-resume.json
    remaining = [order for order in orders if order["id"] not in before]
    print(f"Saved before the interruption: {sorted(before)}")
    print(f"The replacement gets the other {len(remaining)} orders")
    return before, remaining


def wait_for(batch: SpotBatch, labels: list[str]) -> dict[str, str]:
    jobs = {label: load_state(batch)["jobs"][label] for label in labels}
    return wait_for_jobs(jobs)


def prove_resume(batch: SpotBatch, before: dict, remaining: list[Order]) -> dict[str, Any]:
    """Redraws = IDs the replacement drew (its timings) that were already saved."""
    drawn = drawn_order_ids(batch, REPLACEMENT)
    redrawn = sorted(drawn.intersection(before))
    now = fingerprints(batch, INTERRUPTED)
    unchanged = all(now.get(i, {}).get("sha256") == before[i]["sha256"] for i in before)
    expected = {order["id"] for order in remaining}
    print(f"Replacement drew {len(drawn)} orders; assigned {len(expected)}")
    print(f"Redrawn (saved before AND drawn again): {redrawn or 'none'}")
    print(f"Original pictures unchanged (same SHA-256): {unchanged}")
    if drawn != expected:
        print("WARNING: the replacement drew a different set of orders than it was given")
    return {
        "drawn": sorted(drawn),
        "redrawn": redrawn,
        "originals_unchanged": unchanged,
        "drawn_matches_assignment": drawn == expected,
    }


# --- reviews -----------------------------------------------------------------------------------


def gemma_judge():
    """The course's judge (`module2.live_judge`), sending one system message instead of two.

    With pydantic-ai 2.71 the judge's request starts with two system messages: the
    instructions, then the JSON format of the answer (from `PromptedOutput`). Gemma's chat
    format allows only one, at the start, so Token Factory refuses the request: "400 -
    Conversation roles must alternate user/assistant/...". This joins the system messages
    at the start into one, just before the request is sent. Nothing else changes.
    """
    from module2 import live_judge

    judge = live_judge()
    completions = judge.model.client.chat.completions
    create = completions.create

    async def create_with_one_system_message(**kwargs):
        messages = list(kwargs.get("messages") or [])
        merged: list[dict[str, Any]] = []
        for message in messages:
            if (
                merged
                and message.get("role") == "system"
                and merged[-1].get("role") == "system"
                and isinstance(message.get("content"), str)
                and isinstance(merged[-1].get("content"), str)
            ):
                merged[-1] = {**merged[-1], "content": f"{merged[-1]['content']}\n\n{message['content']}"}
            else:
                merged.append(message)
        return await create(**{**kwargs, "messages": merged})

    completions.create = create_with_one_system_message
    return judge


async def review_group(
    batch: SpotBatch, label: str, orders: list[Order], judge, *, only: set[str] | None = None,
    concurrency: int = 6,
) -> list[dict[str, Any]]:
    """Judge every saved picture of one attempt with my brief. Cached per picture, so
    rerunning costs nothing for pictures already reviewed."""
    job_id = load_state(batch)["jobs"][label]
    gate = asyncio.Semaphore(concurrency)

    async def one(order: Order) -> dict[str, Any]:
        async with gate:
            review = await review_picture(
                batch, label, job_id, order, judge, brief=judge_brief(order)
            )
            return {**review, "attempt": label}

    chosen = [o for o in orders if only is None or o["id"] in only]
    reviews = await asyncio.gather(*(one(order) for order in chosen))
    counts: dict[str, int] = {}
    for review in reviews:
        counts[review["verdict"]] = counts.get(review["verdict"], 0) + 1
    print(f"{label}: {counts}")
    return list(reviews)


def save_reviews(batch: SpotBatch, reviews: list[dict[str, Any]]) -> None:
    """Keep one review per order (the attempt that holds its saved picture)."""
    path = batch.folder / "hw3-reviews.json"
    saved = json.loads(path.read_text()) if path.exists() else {}
    for review in reviews:
        saved[review["id"]] = review
    path.write_text(json.dumps(saved, indent=2))


def all_reviews(batch: SpotBatch) -> dict[str, dict[str, Any]]:
    path = batch.folder / "hw3-reviews.json"
    return json.loads(path.read_text()) if path.exists() else {}


# --- money, time and limits --------------------------------------------------------------------


def job_windows(batch: SpotBatch) -> dict[str, dict[str, Any]]:
    """Each Job's state, creation and finish time (a running Job is counted up to now)."""
    windows = {}
    for label, job_id in load_state(batch)["jobs"].items():
        job = job_info(job_id)
        state = job["status"]["state"]
        created = datetime.fromisoformat(job["metadata"]["created_at"])
        if state in batch_jobs.TERMINAL:
            fallback = "before-resume.json" if label == INTERRUPTED else None
            finished = finished_time(batch, label, job, fallback_key=fallback)
        else:
            finished = datetime.now(UTC)
        windows[label] = {"id": job_id, "state": state, "created": created, "finished": finished}
    return windows


def peak_parallel(windows: dict[str, dict[str, Any]]) -> int:
    """The most Job lifetimes (create -> finish) that overlapped at one moment."""
    events = []
    for w in windows.values():
        events += [(w["created"], 1), (w["finished"], -1)]
    peak = running = 0
    for _, step in sorted(events, key=lambda e: (e[0], e[1])):  # a finish before a start
        running += step
        peak = max(peak, running)
    return peak


def spend(batch: SpotBatch, rates: Rates) -> dict[str, float]:
    """GPU: every Job's create-to-finish time at the Spot rate. Judge: tokens at its price."""
    windows = job_windows(batch)
    gpu_hours = sum((w["finished"] - w["created"]).total_seconds() for w in windows.values()) / 3600
    reviews = all_reviews(batch).values()
    judge_usd = sum(JUDGE_PRICE.cost(r.get("tokens_in", 0), r.get("tokens_out", 0)) for r in reviews)
    return {
        "gpu_hours": gpu_hours,
        "gpu_usd": gpu_hours * rates.spot,
        "judge_usd": judge_usd,
        "total_usd": gpu_hours * rates.spot + judge_usd,
        "on_demand_usd": gpu_hours * rates.on_demand,
    }


def pass_rate(batch: SpotBatch) -> tuple[int, int, float | None]:
    reviews = all_reviews(batch).values()
    reviewed = [r for r in reviews if r["verdict"] in {"PASS", "RETRY", "UNPARSEABLE"}]
    accepted = sum(r["verdict"] == "PASS" for r in reviewed)
    return accepted, len(reviewed), (accepted / len(reviewed) if reviewed else None)


def check_limits(
    batch: SpotBatch, limits: Limits, rates: Rates, next_jobs: int, next_reviews: int
) -> str | None:
    """None if the next wave may start; otherwise the stop reason (and it is saved)."""
    state = load_state(batch)
    money = spend(batch, rates)
    allowance = next_jobs * limits.est_job_min / 60 * rates.spot + next_reviews * limits.est_review_usd
    accepted, reviewed, rate = pass_rate(batch)
    elapsed = (
        (datetime.now(UTC) - datetime.fromisoformat(state["first_submit"])).total_seconds() / 60
        if state["first_submit"]
        else 0.0
    )
    print(
        f"Spent ${money['total_usd']:.3f} + next wave allowance ${allowance:.3f} "
        f"(budget ${limits.budget_usd:.2f}) · elapsed {elapsed:.1f} of {limits.deadline_min:.0f} min · "
        f"pass rate {accepted}/{reviewed}"
        + (f" = {rate:.0%} (floor {limits.min_pass_rate:.0%})" if rate is not None else "")
    )
    reason = None
    if money["total_usd"] + allowance > limits.budget_usd:
        reason = "budget_limit"
    elif elapsed > limits.deadline_min:
        reason = "deadline"
    elif rate is not None and rate < limits.min_pass_rate:
        reason = "acceptance_rate_below_minimum"
    if reason:
        state["stop_reason"] = reason
        save_state(batch, state)
        print(f"STOP: {reason}. No more Jobs will be submitted.")
    else:
        print("OK: within all limits")
    return reason


# --- summary.json ------------------------------------------------------------------------------


def build_summary(
    batch: SpotBatch,
    orders: list[Order],
    groups: dict[str, list[Order]],
    before: dict,
    proof: dict[str, Any],
    limits: Limits,
    rates: Rates,
    prediction: dict[str, Any],
) -> dict[str, Any]:
    """The homework's summary.json, plus the details behind each number."""
    state = load_state(batch)
    windows = job_windows(batch)
    money = spend(batch, rates)
    accepted, reviewed, rate = pass_rate(batch)

    # Distinct orders with a complete PNG, over every attempt.
    complete: set[str] = set()
    for label in state["jobs"]:
        complete |= set(fingerprints(batch, label))
    labels_run = set(state["jobs"])
    not_started = [g for g in groups if g not in labels_run]

    first = datetime.fromisoformat(state["first_submit"])
    end = datetime.now(UTC)  # the final outcome: after the last review
    outcome = state["stop_reason"] or (
        "completed" if len(complete) == len(orders) else f"finished with {len(complete)} pictures"
    )

    summary = {
        "records": len(orders),
        "completed_records": len(complete),
        "outcome": outcome,
        "job_ids": [w["id"] for w in windows.values()],
        "peak_parallel_jobs": peak_parallel(windows),
        "actual_wall_min": round((end - first).total_seconds() / 60, 1),
        "total_cost_usd": round(money["total_usd"], 4),
        "accepted_illustrations": accepted,
        "reviewed_illustrations": reviewed,
        "completed_before_interruption": sorted(before),
        "generated_on_resume": proof["drawn"],
        "regenerated_count": len(proof["redrawn"]),
        "details": {
            "run_id": batch.run_id,
            "idea": "each child's wish as a legendary anime RPG item (hw3_orders.py)",
            "groups": {g: len(o) for g, o in groups.items()},
            "groups_not_started": not_started,
            "jobs": {
                label: {
                    "id": w["id"],
                    "state": w["state"],
                    "created": w["created"].isoformat(),
                    "finished": w["finished"].isoformat(),
                    "minutes": round((w["finished"] - w["created"]).total_seconds() / 60, 2),
                }
                for label, w in windows.items()
            },
            "limits": asdict(limits),
            "rates_usd_per_h100_hour": asdict(rates),
            "cost": {
                "gpu_hours": round(money["gpu_hours"], 4),
                "gpu_usd": round(money["gpu_usd"], 4),
                "judge_usd": round(money["judge_usd"], 5),
                "on_demand_usd_same_hours": round(money["on_demand_usd"], 4),
                "saved_vs_on_demand_usd": round(money["on_demand_usd"] - money["gpu_usd"], 4),
                "usd_per_accepted": round(money["total_usd"] / accepted, 4) if accepted else None,
                "basis": "Job create-to-finish time x Spot rate, plus judge tokens; "
                "excludes disk and storage",
            },
            "judge": {"model": "google/gemma-3-27b-it", "pass_rate": rate},
            "resume_proof": proof,
            "prediction": prediction,
            "first_submit": first.isoformat(),
            "final_outcome_at": end.isoformat(),
        },
    }
    save_json(batch, "summary.json", summary)
    return summary
