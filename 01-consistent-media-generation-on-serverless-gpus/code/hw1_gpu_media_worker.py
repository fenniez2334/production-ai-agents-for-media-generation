"""Homework 1: GPU Media Worker - 10 images in one run, timed, with cost per asset.

Uses the same Sana Endpoint as lesson 02 (Option A) and the course helpers
(common.setup_endpoint, common.wait_ready, image.ImageGenerator, common.calculate_cost).

Run it from this folder, right after you click Create on the Endpoint:

    cd 01-consistent-media-generation-on-serverless-gpus/code
    uv run python hw1_gpu_media_worker.py --price-per-hour 0.75 --startup-s 180

  --price-per-hour  what your GPU paid per hour (preemptible L40S Sana template: check the
                    price on the day you run, https://docs.nebius.com/compute/resources/pricing)
  --startup-s       seconds from Create to RUNNING, read from the Endpoint page in the console
  --api-price       optional: per-call API price for one image of the same model (USD),
                    to print the self-host breakeven
  --prompts-file    optional: a text file with one prompt per line (10 lines)

The script waits until the model answers (that wait is the model load), then generates
10 images one after another and writes runs/hw1/metrics.json. Stop the Endpoint afterwards!
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path

import common
from image import ImageGenerator
from models import SANA

# Ten variations of one idea. Replace them with your own creative idea.
DEFAULT_PROMPTS = [
    "Storybook watercolor illustration of a small red fox with round spectacles and a green scarf, "
    f"{scene}, soft warm light, gentle colors, children's book style"
    for scene in [
        "reading a map on a snowy hill under the stars",
        "sipping cocoa by a crackling fireplace",
        "building a snowman with a carrot nose",
        "ice skating on a frozen pond",
        "decorating a tiny pine tree with lanterns",
        "wrapping a gift with a red ribbon",
        "sledding down a hill at sunset",
        "looking through a brass telescope at the moon",
        "baking gingerbread cookies in a cozy kitchen",
        "sleeping in a burrow under a quilt of falling snow",
    ]
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--price-per-hour", type=float, required=True, help="USD per hour your GPU paid")
    parser.add_argument("--startup-s", type=float, default=0.0, help="Create -> RUNNING, from the console")
    parser.add_argument("--ready-s", type=float, default=None,
                        help="Override the measured model-load wait (e.g. if the Endpoint was already ready)")
    parser.add_argument("--api-price", type=float, default=None, help="Per-call API price per image, USD")
    parser.add_argument("--prompts-file", type=Path, default=None)
    parser.add_argument("--seed", type=int, default=SANA.seed, help="Seed of the first image; +1 per image")
    parser.add_argument("--size", default=SANA.size)
    parser.add_argument("--gpu", default="L40S")
    parser.add_argument("--out", type=Path, default=Path("runs/hw1"))
    args = parser.parse_args()

    prompts = (
        [line.strip() for line in args.prompts_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        if args.prompts_file
        else DEFAULT_PROMPTS
    )
    if len(prompts) != 10:
        raise SystemExit(f"Homework 1 asks for 10 assets in one run; got {len(prompts)} prompts")
    if args.startup_s == 0:
        print("Note: --startup-s not given; the fixed cost will leave out the startup.")

    base, token = common.setup_endpoint()  # reads code/.env or asks; token never printed

    print("Waiting until the model answers on /v1/models (this is the model load)...")
    t0 = time.perf_counter()
    common.wait_ready(base, token, deadline_s=900)
    measured_ready_s = time.perf_counter() - t0
    ready_s = args.ready_s if args.ready_s is not None else measured_ready_s
    print(f"Ready after {measured_ready_s:.1f} s (using {ready_s:.1f} s as load time)")

    gen = ImageGenerator(base, token)
    args.out.mkdir(parents=True, exist_ok=True)
    assets = []
    for i, prompt in enumerate(prompts, start=1):
        seed = args.seed + i - 1
        path = gen.generate_image(prompt, out=args.out / f"asset-{i:02d}.png", seed=seed, size=args.size)
        assets.append({"i": i, "seed": seed, "prompt": prompt, "latency_s": round(gen.last_s, 3),
                       **common.asset_record(path)})

    latencies = [a["latency_s"] for a in assets]
    cost = common.calculate_cost(
        startup_s=args.startup_s,
        ready_s=ready_s,
        latency_s=latencies,
        price_per_hour=args.price_per_hour,
        counts=(1, 10, 1000),
        api_price=args.api_price,
    )
    metrics = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": SANA.model,
        "model_revision": SANA.model_revision,
        "mode": "endpoint",
        "gpu": args.gpu,
        "size": args.size,
        "price_per_hour_usd": args.price_per_hour,
        "startup_s": args.startup_s,
        "ready_s": round(ready_s, 3),
        "median_latency_s": round(statistics.median(latencies), 3),
        "first_latency_s": latencies[0],
        "api_price_usd": args.api_price,
        "cost": cost,
        "assets": assets,
    }
    common.write_json(args.out / "metrics.json", metrics)

    per_asset = cost["projected_compute_usd_per_asset"]
    print("\n=== Homework 1 numbers ===")
    print(f"Q2 model:                         {SANA.model}")
    print(f"Q5 GPU:                           {args.gpu}")
    print(f"Q6 median generation time:        {metrics['median_latency_s']:.2f} s")
    print(f"Fixed cost per run F:             ${cost['fixed_run_usd']:.4f}")
    print(f"Marginal cost per asset c:        ${cost['marginal_compute_usd']:.6f}")
    for n, usd in per_asset.items():
        print(f"Projected cost per asset, N={n:>4}: ${usd:.6f}")
    print(f"Q7 cost per asset at N=1000:      ${per_asset['1000']:.6f}")
    if args.api_price is not None:
        b = cost["breakeven_assets"]
        print(f"Self-host breakeven vs API:       {'never (0)' if b == 0 else f'{b} assets'}")
    print(f"\nSaved 10 images and metrics.json to {args.out.resolve()}")
    print("Now STOP the Endpoint in the console (it bills while RUNNING, even idle).")
    print(json.dumps({"median_s": metrics["median_latency_s"], "usd_per_asset_n1000": per_asset["1000"]}))


if __name__ == "__main__":
    main()
