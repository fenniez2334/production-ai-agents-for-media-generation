"""Homework 2: Media Agent. Anime RPG character portraits with Sana, checked by a judge.

My Homework 1 idea as an agent (lessons 2.2-2.4):

- media_agent (an LLM on Token Factory) starts a Sana Endpoint on a preemptible L40S,
  writes a prompt for each character record from Homework 1, generates the portrait,
  has it reviewed, regenerates on RETRY, keeps it on PASS, and stops the Endpoint.
- image_judge is a separate agent with its own instructions and one pinned model. It sees
  the portrait and the character record and returns a typed Review: PASS, or RETRY with
  the problems and a fix for the prompt.
- My code, not the agent, decides everything that costs money or carries credentials:
  the container image, the GPU, the disk, the token, at most MAX_ATTEMPTS portraits per
  character, one review per image, no keeping without PASS, and the cleanup: the Endpoint
  is stopped and deleted in `finally`, even when the run breaks.
- NamedCallback prints every tool call (the trace); everything printed also goes to
  runs/hw2/trace.txt.

Two modes, both run from this folder:

    uv run python hw2_media_agent.py --judge-only
        Free (no GPU, a few cents of tokens): the judge reviews my 10 Homework 1 portraits.
        Use it to test the judge before trusting it. Add
        --judge-models zai-org/GLM-5.3-Flash,nvidia/Nemotron-3.5-Super-VL to compare models.

    uv run python hw2_media_agent.py
        The real run: asks for the Cloud Shell token (see nebius_login.py), starts the GPU,
        and writes runs/hw2/ (images/, kept/, summary.json, trace.txt).
"""

import argparse
import asyncio
import base64
import csv
import json
import os
import shutil
import statistics
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")  # skip PydanticAI's big ASCII banner

import requests
from pydantic import BaseModel, model_validator
from pydantic_ai import Agent, BinaryContent, ModelRetry, RunContext
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.usage import UsageLimits

import nebius_login
from agent_utils import NamedCallback, token_factory_model

HERE = Path(__file__).resolve().parent
HW1 = HERE.parent.parent / "01-consistent-media-generation-on-serverless-gpus" / "code" / "hw1"
RECORDS = HW1 / "npcs.csv"  # my 10 characters from Homework 1
HW1_PORTRAITS = HW1 / "results"  # asset-01.png ... asset-10.png, in the order of npcs.csv
OUT = HERE / "runs" / "hw2"  # git ignores runs/. Each real run writes to its own run-<time>/ in it

# --- What costs money: decided here, never by the agent ---------------------------------
SANA_MODEL = "Efficient-Large-Model/Sana_1600M_1024px_diffusers"
SANA_IMAGE = "cr.eu-north1.nebius.cloud/e00gw2b7v3pxetvpy7/sana-serve:d315ae1"  # lesson 2.3
GPU_PLATFORM = "gpu-l40s-a"  # L40S, as in Homework 1: enough for Sana, cheaper than an H100
GPU_PRESET = "1gpu-8vcpu-32gb"
SIZE = "512x512"  # Homework 1's size and settings, so the results compare
STEPS, GUIDANCE, FIRST_SEED = 20, 4.5, 7

# --- The LLMs on Token Factory ----------------------------------------------------------
# The media agent gets a fallback for "System is overloaded" (lesson 2.4). MiniMax-M3.1-Flash,
# the course's other fallback, isn't available on my account, so only these two.
AGENT_MODELS = ("zai-org/GLM-5.3-Flash", "nvidia/Nemotron-3.5-Super-VL")
JUDGE_MODEL = "zai-org/GLM-5.3-Flash"  # one pinned model, no fallback (lesson 2.4)

# LLM requests per run, the media agent's and the judge's together: review_portrait passes
# usage=ctx.usage, so the judge adds to the same counter. PydanticAI's default limit is 50
# *per agent.run call*, and my first real run (13 Dec) broke at character 9 because the judge's
# own run still had that default while the shared counter was already at 50. So both runs get
# this limit. A full run of 10 characters makes about 60-100 requests.
REQUEST_LIMIT = 250

STYLE = (
    "anime style character portrait, clean line art, cel shading, vibrant colors, "
    "head and shoulders, facing the viewer, plain light gray background"
)


# --- Records ----------------------------------------------------------------------------
@dataclass(frozen=True)
class Character:
    id: str
    name: str
    role: str
    description: str

    def record(self) -> str:
        return f"{self.id}: {self.name}, {self.role}. {self.description}"


def load_characters(ids: list[str] | None = None) -> dict[str, Character]:
    with RECORDS.open(encoding="utf-8") as f:
        rows = [Character(**row) for row in csv.DictReader(f)]
    chars = {c.id: c for c in rows}
    if ids:
        unknown = [i for i in ids if i not in chars]
        if unknown:
            raise SystemExit(f"Unknown character ids {unknown}. Known: {', '.join(chars)}")
        chars = {i: chars[i] for i in ids}
    return chars


# --- The judge (lesson 2.4) -------------------------------------------------------------
class Review(BaseModel):
    verdict: Literal["PASS", "RETRY"]
    problems: list[str]
    fix: str

    @model_validator(mode="after")
    def retry_says_what_to_change(self):
        if self.verdict == "RETRY" and not (self.problems and self.fix.strip()):
            raise ValueError("A RETRY needs at least one problem and a fix for the prompt.")
        return self


# These are my Homework 2 Question 3 answer: what the judge checks.
JUDGE_INSTRUCTIONS = """
You review character portraits for an anime-style fantasy RPG. You get the character's
record and one image. Check the image against these criteria:

1. One character: exactly one person (or creature), shown head and shoulders, facing the viewer.
2. Matches the record: every visible feature in the description is there and correct,
   such as hair colour and style, eye colour if the eyes are visible, ears, beard,
   clothes or armour, and accessories or items (scarf, bandana, glasses, staff, lute...).
   The expression roughly matches.
3. Anime style: clean line art and cel shading, not photorealistic and not 3D.
4. Background: plain and light, with no scenery.
5. No text: no letters, words, signature, watermark, logo or frame anywhere, corners included.
6. No visible defects: no deformed or melted face, wrong number of eyes, extra or
   mangled fingers, hands or limbs, or objects merged into the body.

PASS only if all six criteria are met. Small artistic differences are fine; a missing or
wrong feature from the record is not. Otherwise RETRY: list each problem, and say how to
change the image prompt to fix it.
""".strip()


def make_judge(model_name: str = JUDGE_MODEL) -> Agent:
    return Agent(
        model=token_factory_model(model_name),
        name="image_judge",
        output_type=Review,
        instructions=JUDGE_INSTRUCTIONS,
        retries=3,  # a RETRY without a fix is refused by the validator and asked again, 3 times at most
    )


async def judge(agent: Agent, character: Character, image: Path, **kwargs):
    """One judge call on one image. Returns the run: .output is the Review."""
    return await agent.run(
        [
            f"Character record:\n{character.record()}\n\nReview this portrait.",
            BinaryContent(data=image.read_bytes(), media_type="image/png"),
        ],
        **kwargs,
    )


def show_review(name: str, review: Review) -> str:
    text = f"JUDGE (image_judge): {name} -> {review.verdict}"
    if review.verdict == "RETRY":
        text += f" | problems: {'; '.join(review.problems)} | fix: {review.fix}"
    return text


# --- Trace: everything printed also goes to a file -------------------------------------
class Tee:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.file = path.open("a", encoding="utf-8")
        self.stdout = sys.stdout

    def write(self, text):
        self.stdout.write(text)
        self.file.write(text)
        self.file.flush()

    def flush(self):
        self.stdout.flush()


# --- The GPU tools (lesson 2.3, on an L40S) --------------------------------------------
endpoints = {}  # model -> ns.Endpoint, every Endpoint this run created
running_since = {}  # model -> when it was created or last started
billed_s = {"sana": 0.0}  # seconds from create (or start) to stop, for the cost estimate


def start_endpoint(model: Literal["sana"]) -> str:
    """
    Start the GPU endpoint for the model and wait until it's ready.
    sana generates images. It takes several minutes. A running endpoint is reused.
    """
    import nebius_serverless as ns

    endpoint = endpoints.get(model)
    if endpoint is None:
        name = f"agent-sana-{datetime.now():%Y%m%d-%H%M%S}"
        running_since[model] = time.monotonic()  # billing starts around now
        endpoint = ns.Endpoint(
            name=name,
            image=SANA_IMAGE,
            port=8000,
            platform=GPU_PLATFORM,
            preset=GPU_PRESET,
            pricing="spot",  # preemptible: cheaper, but Nebius can take the GPU back
            disk="500Gi",
            shm="16Gi",
        ).create()  # token auth: the library makes the token; the agent never sees it
        endpoints[model] = endpoint
        print(f"Created {name}: {endpoint.id}")
    elif model not in running_since:
        endpoint.start()
        running_since[model] = time.monotonic()

    # RUNNING means the container started; the model is ready when /v1/models answers
    endpoint.wait("30m", probe="/v1/models")
    if endpoint.status != "RUNNING":
        raise RuntimeError(f"The {model} endpoint is {endpoint.status}: check its logs")
    return f"The {model} endpoint is ready"


def stop_endpoint(model: Literal["sana"]) -> str:
    """
    Stop the GPU endpoint for the model. Call it as soon as you don't need it any more.
    """
    if model not in running_since:
        return f"The {model} endpoint isn't running"
    endpoints[model].stop()
    endpoints[model].wait("10m", until="stopped")
    billed_s[model] += time.monotonic() - running_since.pop(model)
    return f"The {model} endpoint is stopped"


def running_endpoint(model: str):
    if model not in running_since:
        raise ModelRetry(f"The {model} endpoint isn't running. Call start_endpoint('{model}') first.")
    return endpoints[model]


def sana_request(endpoint, prompt: str, seed: int, avoid: str = "") -> tuple[bytes, float]:
    """One image from the Endpoint, with Homework 1's settings. Returns the PNG and seconds."""
    start = time.perf_counter()
    response = requests.post(
        f"{endpoint.url}/v1/images/generations",
        headers={"Authorization": f"Bearer {endpoint.token}"},
        json={
            "model": SANA_MODEL,
            "prompt": prompt,
            "size": SIZE,
            "n": 1,
            "response_format": "b64_json",
            "num_inference_steps": STEPS,
            "guidance_scale": GUIDANCE,
            "seed": seed,
            "negative_prompt": avoid,  # what Sana should steer away from ("" = nothing)
        },
        timeout=300,
    )
    response.raise_for_status()
    png = base64.b64decode(response.json()["data"][0]["b64_json"])
    return png, time.perf_counter() - start


# --- The run's memory, shared by the tools through deps (lesson 2.4's Card) -------------
@dataclass
class Run:
    characters: dict[str, Character]
    judge: Agent
    max_attempts: int = 3
    attempts: dict[str, list[str]] = field(default_factory=dict)  # id -> its image names
    reviews: dict[str, Review] = field(default_factory=dict)  # image name -> saved Review
    kept: dict[str, str] = field(default_factory=dict)  # id -> the image that passed
    latencies: list[float] = field(default_factory=list)  # generation seconds per image
    lock: threading.Lock = field(default_factory=threading.Lock)


def character_of(run: Run, character_id: str) -> Character:
    if character_id not in run.characters:
        raise ModelRetry(f"Unknown character_id. Use one of: {', '.join(run.characters)}")
    return run.characters[character_id]


def generate_portrait(ctx: RunContext[Run], character_id: str, prompt: str, avoid: str = "") -> str:
    """
    Generate one portrait of the character with the sana endpoint, and return its file name.
    prompt: what to draw, the character's record in an anime character-portrait style. Only
    describe what should be there: words like "no", "not" or "without" don't work in an image
    prompt, and naming a thing makes the model draw it.
    avoid: a short comma-separated list of things that must NOT appear, e.g.
    "pointed elf ears, dollar sign, text". It's sent as the negative prompt.
    Check the result with review_portrait.
    """
    run = ctx.deps
    character_of(run, character_id)
    if character_id in run.kept:
        return f"{character_id} already has a kept portrait. Move on to the next character."
    endpoint = running_endpoint("sana")  # before an attempt is counted
    with run.lock:  # reserve the attempt number
        tries = run.attempts.setdefault(character_id, [])
        if len(tries) >= run.max_attempts:
            return (
                f"Stop: {character_id} has used all {run.max_attempts} attempts. "
                "Move on to the next character."
            )
        n = len(tries) + 1
        name = f"{character_id}-try{n}.png"
        tries.append(name)
    try:
        png, seconds = sana_request(endpoint, prompt, seed=FIRST_SEED + n - 1, avoid=avoid)
    except Exception:
        with run.lock:  # no image: the attempt doesn't count
            tries.remove(name)
        raise
    (OUT / "images").mkdir(parents=True, exist_ok=True)
    (OUT / "images" / name).write_bytes(png)
    (OUT / "images" / f"{name}.prompt.txt").write_text(
        f"prompt: {prompt}\navoid: {avoid}\n", encoding="utf-8"
    )
    run.latencies.append(seconds)
    print(f"IMAGE: {name} in {seconds:.1f} s")
    return name


async def review_portrait(ctx: RunContext[Run], character_id: str, image: str) -> Review:
    """
    Have the judge check a portrait against the character's record.
    Pass a file name generate_portrait returned for this character.
    Returns PASS, or RETRY with the problems and a fix for the prompt.
    """
    run = ctx.deps
    character = character_of(run, character_id)
    if image not in run.attempts.get(character_id, []):
        raise ModelRetry(f"Pass one of the file names generate_portrait returned for {character_id}.")
    if image not in run.reviews:  # one review per image: asking again is no second vote
        result = await judge(
            run.judge,
            character,
            OUT / "images" / image,
            usage=ctx.usage,  # count the judge's tokens and requests in the media agent's run
            usage_limits=UsageLimits(request_limit=REQUEST_LIMIT),  # not the default 50
        )
        run.reviews[image] = result.output
        print(show_review(image, result.output))
    return run.reviews[image]


def gate(run: Run, character_id: str, image: str) -> str | None:
    """Why this image can't be kept as the character's portrait, or None if it can."""
    if character_id in run.kept:
        return f"{character_id} already has its portrait ({run.kept[character_id]}). Move on."
    if image not in run.attempts.get(character_id, []):
        return f"{image} isn't one of {character_id}'s portraits."
    review = run.reviews.get(image)
    if review is None:
        return f"{image} hasn't been reviewed. Check it with review_portrait first."
    if review.verdict != "PASS":
        return f"{image} got RETRY: {'; '.join(review.problems)}. Fix for the prompt: {review.fix}"
    return None


def keep_portrait(ctx: RunContext[Run], character_id: str, image: str) -> str:
    """
    Keep a portrait that got PASS from review_portrait as the character's final portrait.
    """
    run = ctx.deps
    refusal = gate(run, character_id, image)
    if refusal:
        raise ModelRetry(refusal)
    (OUT / "kept").mkdir(parents=True, exist_ok=True)
    shutil.copy(OUT / "images" / image, OUT / "kept" / f"{character_id}.png")
    run.kept[character_id] = image
    return f"Kept {image} as {character_id}'s portrait."


MEDIA_INSTRUCTIONS = f"""
You make character portraits for an anime-style fantasy RPG from the character records
the user gives you. The image model runs on a GPU endpoint that costs money while it runs.

1. Start the sana endpoint once.
2. Then for each character, one at a time:
   a. Write a prompt from the record: the name, role and every feature in the description,
      in this style: {STYLE}.
   b. generate_portrait, then review_portrait with the file name it returned.
   c. On PASS, keep_portrait with that file name, and go to the next character.
   d. On RETRY, use the review's fix: describe what should be there in the prompt (keep the
      whole description), and put what must disappear in `avoid`, never as "no ..." in the
      prompt. Then go back to b. When a tool says a character has no attempts left, move on.
3. When every character is done, stop the sana endpoint.
4. Answer with one line per character: kept file name, or why there is no portrait.
""".strip()


def make_media_agent() -> Agent:
    return Agent(
        name="media_agent",
        model=FallbackModel(*(token_factory_model(m) for m in AGENT_MODELS)),
        deps_type=Run,
        tools=[start_endpoint, stop_endpoint, generate_portrait, review_portrait, keep_portrait],
        instructions=MEDIA_INSTRUCTIONS,
        # PydanticAI ends the run when a tool refuses (ModelRetry) more than `retries` times in a
        # row. The default is 1, but the gate is meant to refuse and explain, so allow more.
        retries=5,
    )


# --- Cleanup in code (lesson 2.3) -------------------------------------------------------
def cleanup(project: str) -> None:
    """Stop and delete every Endpoint this run created, then wait until they're gone."""
    for model in list(running_since):
        try:
            stop_endpoint(model)
        except Exception as exc:  # keep going: deleting it stops the billing too
            print(f"Stopping {model} failed ({exc}); deleting it anyway")
            billed_s[model] += time.monotonic() - running_since.pop(model)
    ids = {e.id for e in endpoints.values()}
    for model in list(endpoints):
        endpoints.pop(model).delete()
    deadline = time.monotonic() + 600
    while ids and time.monotonic() < deadline:
        left = [row for row in nebius_login.list_endpoints(project) if row[0] in ids]
        if not left:
            print("Deleted this run's Endpoint.")
            break
        print("Waiting for the delete:", ", ".join(f"{name} {state}" for _, name, state in left))
        time.sleep(15)
    else:
        if ids:
            print("WARNING: the Endpoint is still there after 10 min. Run nebius_login.py later.")


# --- The two modes ----------------------------------------------------------------------
async def judge_only(models: list[str], characters: dict[str, Character]) -> None:
    """Review the Homework 1 portraits with each model: no GPU, tokens only."""
    order = list(load_characters())  # asset-NN.png is the NN-th row of npcs.csv
    results = {}
    for model_name in models:
        agent = make_judge(model_name)

        async def one(c: Character):
            image = HW1_PORTRAITS / f"asset-{order.index(c.id) + 1:02d}.png"
            try:
                return c.id, image.name, (await judge(agent, c, image)).output, None
            except Exception as exc:  # no image input, a timeout, an answer that isn't a Review
                return c.id, image.name, None, str(exc)[:120]

        print(f"\n=== Judge model: {model_name}")
        rows = await asyncio.gather(*(one(c) for c in characters.values()))
        for cid, image_name, review, error in rows:
            label = f"{cid} {characters[cid].name} ({image_name})"
            print(show_review(label, review) if review else f"ERROR on {label}: {error}")
        verdicts = [r for _, _, r, _ in rows if r]
        print(f"{sum(r.verdict == 'PASS' for r in verdicts)} PASS, "
              f"{sum(r.verdict == 'RETRY' for r in verdicts)} RETRY, "
              f"{len(rows) - len(verdicts)} errors")
        results[model_name] = {
            cid: (review.model_dump() if review else {"error": error})
            for cid, _, review, error in rows
        }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "judge_test.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nSaved {OUT / 'judge_test.json'}. Look at each portrait: do you agree with the judge?")


def real_run(args, characters: dict[str, Character]) -> None:
    global OUT
    project = nebius_login.login()
    OUT = OUT / f"run-{datetime.now():%Y%m%d-%H%M%S}"  # a rerun never overwrites an earlier run
    sys.stdout = Tee(OUT / "trace.txt")
    print(f"\n=== Homework 2 run {datetime.now():%Y-%m-%d %H:%M:%S}: {len(characters)} characters, "
          f"max {args.max_attempts} attempts each, judge {args.judge_model}")
    nebius_login.print_resources(project)

    run = Run(characters=characters, judge=make_judge(args.judge_model), max_attempts=args.max_attempts)
    agent = make_media_agent()
    prompt = "Make portraits for these characters:\n" + "\n".join(c.record() for c in characters.values())
    started = time.monotonic()
    result, error = None, None
    try:
        result = asyncio.run(
            agent.run(
                prompt,
                deps=run,
                event_stream_handler=NamedCallback(agent),
                usage_limits=UsageLimits(request_limit=REQUEST_LIMIT),
            )
        )
        print("\n" + result.output)
    except BaseException as exc:  # Ctrl+C too: report it, clean up, then re-raise
        error = exc
        print(f"\nThe run broke: {type(exc).__name__}: {exc}")
    finally:
        print("\nCleanup: stopping and deleting this run's Endpoint")
        cleanup(project)

    seconds = billed_s["sana"]
    summary = {
        "run_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "model": SANA_MODEL,
        "gpu": f"{GPU_PLATFORM} {GPU_PRESET} (preemptible)",
        "size": SIZE,
        "judge_model": args.judge_model,
        "agent_models": AGENT_MODELS,
        "max_attempts": args.max_attempts,
        "wall_s": round(time.monotonic() - started, 1),
        "endpoint_billed_s": round(seconds, 1),
        "price_per_hour_usd": args.price_per_hour,
        "endpoint_cost_usd": round(seconds * args.price_per_hour / 3600, 4),
        "median_generation_s": round(statistics.median(run.latencies), 2) if run.latencies else None,
        "llm_usage": str(result.usage) if result else None,
        "error": f"{type(error).__name__}: {error}" if error else None,
        "characters": {
            cid: {
                "name": c.name,
                "attempts": [
                    {"image": img, **(run.reviews[img].model_dump() if img in run.reviews else {})}
                    for img in run.attempts.get(cid, [])
                ],
                "kept": run.kept.get(cid),
            }
            for cid, c in characters.items()
        },
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"\nKept {len(run.kept)}/{len(characters)} portraits in {OUT / 'kept'}")
    tries = sum(len(v) for v in run.attempts.values())
    print(f"{tries} images generated, {sum(r.verdict == 'RETRY' for r in run.reviews.values())} RETRY")
    print(f"Endpoint billed about {seconds:.0f} s = ${summary['endpoint_cost_usd']:.3f} "
          f"at ${args.price_per_hour}/h (estimate)")
    print("\nCheck that nothing is left running:")
    nebius_login.print_resources(project)
    if error:
        raise error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--judge-only", action="store_true", help="Judge my HW1 portraits: no GPU")
    parser.add_argument("--judge-models", default=JUDGE_MODEL, help="Comma-separated, for --judge-only")
    parser.add_argument("--judge-model", default=JUDGE_MODEL, help="The pinned judge for the real run")
    parser.add_argument("--characters", help="Comma-separated ids (default: all 10), e.g. npc01,npc02")
    parser.add_argument("--max-attempts", type=int, default=3, help="Portraits per character, at most")
    parser.add_argument("--price-per-hour", type=float, default=0.81, help="L40S preemptible + disk, USD")
    args = parser.parse_args()

    nebius_login.load_env()
    characters = load_characters(args.characters.split(",") if args.characters else None)
    if args.judge_only:
        asyncio.run(judge_only(args.judge_models.split(","), characters))
    else:
        real_run(args, characters)


if __name__ == "__main__":
    main()
