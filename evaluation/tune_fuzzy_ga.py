"""Tune fuzzy V3 membership parameters with a genetic algorithm.

This script only defines the tuning workflow. Running it starts SUMO simulations.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import json
import random
import statistics
import sys
from pathlib import Path

from evaluation.run_controller_experiments import ROOT, run_one

TRAIN_SCENARIOS = (
    "K01_canbang_50_50_thua", "K03_canbang_50_50_satnguong",
    "K05_lechvua_70_30_vua", "K07_lechmanh_85_15_satnguong",
    "K09_daochieu_70_30_vua", "K11_dotbien_trucchinh_70_30_vua",
)
GENES = ("low_end", "medium_peak", "high_start", "medium_right", "high_shoulder",
         "green_short_peak", "green_medium_peak", "green_long_start", "activity_queue")
BOUNDS = ((4, 20), (8, 28), (8, 32), (18, 40), (18, 45),
          (18, 35), (28, 48), (35, 55), (4, 25))
DEFAULT = [12.0, 12.0, 12.0, 28.0, 28.0, 35.0, 35.0, 35.0, 12.0]


def repair(chromosome):
    """Clamp genes and enforce strict ordered membership knots in every operator."""
    genes = [min(hi, max(lo, float(v))) for v, (lo, hi) in zip(chromosome, BOUNDS)]
    # Keep an interior gap so all triangular/trapezoidal sets have valid geometry.
    for idx in range(1, 5):
        genes[idx] = max(genes[idx], genes[idx - 1])
    # Ordered projection is inclusive, as required for valid degenerate shoulders.
    genes[4] = min(45.0, genes[4])
    genes[3] = min(genes[3], genes[4])
    genes[2] = min(genes[2], genes[3])
    genes[1] = min(genes[1], genes[2])
    genes[0] = min(genes[0], genes[1])
    genes[6] = max(genes[5], genes[6])
    genes[7] = max(genes[6], genes[7])
    genes[7] = min(55.0, genes[7])
    genes[6] = min(genes[6], genes[7])
    genes[5] = min(genes[5], genes[6])
    return genes


def params_for(g):
    a, b, c, d, e, p, q, r, activity = repair(g)
    return {
        "input_low": [0.0, 0.0, a], "input_medium": [0.0, b, d],
        "input_high": [c, e, 60.0, 60.0],
        "output_short": [10.0, 10.0, p],
        "output_medium": [10.0, q, 60.0],
        "output_long": [r, 60.0, 60.0], "activity_queue": activity,
    }


def key_for(g):
    return json.dumps(params_for(g), sort_keys=True, separators=(",", ":"))


def evaluate(g, seeds, workers, cache, output, *, fail_fast=False):
    key = key_for(g)
    if key in cache:
        return cache[key]
    params = json.loads(key)
    tasks = [(scenario, seed) for scenario in TRAIN_SCENARIOS for seed in seeds]
    results = []
    errors = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(run_one, scenario, seed, "fuzzy_v3_ga", output,
                        80.0, 2.0, params): (scenario, seed)
            for scenario, seed in tasks
        }
        for future in as_completed(futures):
            scenario, seed = futures[future]
            try:
                row = future.result()
                delay = float(row["avg_delay_time_loss"])
                if (row["status"] != "completed" or not delay == delay or
                        row["uninserted_at_end"] > 0 or row["pending"] > 0):
                    errors.append({"scenario": scenario, "seed": seed, "result": row})
                else:
                    results.append(delay)
            except Exception as exc:
                errors.append({"scenario": scenario, "seed": seed, "exception": repr(exc)})
    if errors:
        message = f"GA evaluation error ({len(errors)}/{len(tasks)} runs); first: {errors[0]}"
        print(message, file=sys.stderr, flush=True)
        if fail_fast:
            raise RuntimeError(message)
    # A fixed, deliberately dominant penalty keeps incomplete candidates behind valid ones.
    fitness = statistics.fmean(results) if not errors and len(results) == len(tasks) else (
        (statistics.fmean(results) if results else 0.0) + 10000.0 + 100.0 * len(errors)
    )
    cache[key] = fitness
    return fitness


def save(output, population, fitnesses, history, cache):
    output.mkdir(parents=True, exist_ok=True)
    ranked = sorted(zip(fitnesses, population), key=lambda item: item[0])
    best_fitness, best = ranked[0]
    (output / "best_params.json").write_text(json.dumps({
        **params_for(best), "fitness_avg_delay_time_loss": best_fitness,
        "v3_decision_interval": 2.0, "sensor_length": 80.0,
    }, indent=2), encoding="utf-8")
    (output / "checkpoint.json").write_text(json.dumps({
        "population": population, "fitnesses": fitnesses, "history": history,
        "cache": cache,
    }, indent=2), encoding="utf-8")
    with (output / "history.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=("generation", "best_fitness", "mean_fitness", "best_chromosome"))
        writer.writeheader()
        writer.writerows(history)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pop-size", type=int, default=15)
    parser.add_argument("--generations", type=int, default=20)
    parser.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3])
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--v3-decision-interval", type=float, default=2.0)
    parser.add_argument("--output-dir", type=Path, default=Path("results/ga_v3"))
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--seed", type=int, default=42, help="GA random seed")
    args = parser.parse_args()
    if args.pop_size < 3 or args.generations < 1 or args.workers < 1:
        parser.error("pop-size must be >=3; generations and workers must be >=1")
    if args.v3_decision_interval != 2.0:
        parser.error("The tuning baseline fixes --v3-decision-interval at 2.0 seconds")
    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    state_path = output / "checkpoint.json"
    rng = random.Random(args.seed)
    if args.resume:
        if not state_path.exists():
            parser.error("--resume requested but checkpoint.json does not exist")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        population, fitnesses = state["population"], state["fitnesses"]
        history, cache = state["history"], state["cache"]
    else:
        population = [repair(DEFAULT)] + [repair([rng.uniform(*bound) for bound in BOUNDS])
                                          for _ in range(args.pop_size - 1)]
        fitnesses, history, cache = [], [], {}
    for generation in range(len(history), args.generations):
        if not fitnesses:
            fitnesses = [
                evaluate(g, args.seeds, args.workers, cache, output,
                         fail_fast=(generation == 0 and index == 0))
                for index, g in enumerate(population)
            ]
        ranked = sorted(zip(fitnesses, population), key=lambda item: item[0])
        history.append({"generation": generation, "best_fitness": ranked[0][0],
                        "mean_fitness": statistics.fmean(fitnesses),
                        "best_chromosome": json.dumps(ranked[0][1])})
        print(f"Generation {generation + 1}: best delay={ranked[0][0]:.3f}", flush=True)
        save(output, population, fitnesses, history, cache)
        next_pop = [item[1] for item in ranked[:2]]
        while len(next_pop) < args.pop_size:
            pool = ranked[:max(2, len(ranked)//2)]
            p1, p2 = rng.choice(pool)[1], rng.choice(pool)[1]
            child = [a if rng.random() < .5 else b for a, b in zip(p1, p2)]
            for i, (lo, hi) in enumerate(BOUNDS):
                if rng.random() < .2:
                    child[i] += rng.gauss(0, (hi-lo)*.08)
            next_pop.append(repair(child))
        population = next_pop
        fitnesses = []
        # Commit the next generation only after its parents' generation is recorded.
        (output / "checkpoint.json").write_text(json.dumps({
            "population": population, "fitnesses": fitnesses,
            "history": history, "cache": cache,
        }, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
