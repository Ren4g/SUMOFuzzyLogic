"""Grid-search the V3 decision interval on manifest-defined TRAIN scenarios."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import json
import math
import os
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

from evaluation.run_controller_experiments import (
    DEFAULT_SENSOR_LENGTH_METERS,
    ROOT,
    run_one,
)

DEFAULT_INTERVALS = (2.0, 3.0, 5.0, 8.0, 10.0)
DEFAULT_OUTPUT = ROOT / "results" / "tuning_v3"
FIELDS = (
    "scenario", "seed", "decision_interval_seconds", "status", "sim_time",
    "vehicle_count", "avg_delay_time_loss", "avg_depart_delay",
    "avg_waiting_time", "max_vehicle_waiting_time", "max_direction_queue",
    "mean_green_duration", "arrived", "pending", "error",
)


def _worker(
    scenario: str,
    seed: int,
    interval: float,
    output_dir: Path,
    sensor_length: float,
) -> dict:
    """Run one V3 sample; isolate SUMO temporary outputs by interval."""
    interval_output = output_dir / f"interval_{interval:g}"
    interval_output.mkdir(parents=True, exist_ok=True)
    result = run_one(
        scenario,
        seed,
        "fuzzy_v3",
        interval_output,
        sensor_length_meters=sensor_length,
        v3_decision_interval_seconds=interval,
    )
    result["decision_interval_seconds"] = interval
    return result


def _manifest_training_runs(manifest_path: Path) -> list[tuple[str, int]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    runs: list[tuple[str, int]] = []
    for item in manifest.get("scenarios", []):
        if item.get("role") != "train":
            continue
        config_file = Path(item["config_file"])
        # resolve_scenario_config accepts scenario names relative to sumo/.
        try:
            scenario = str(config_file.relative_to("sumo").with_suffix(""))
        except ValueError:
            scenario = str(config_file.with_suffix(""))
        tuning_seeds = item.get("seeds", {}).get("tuning", [])
        for seed in tuning_seeds:
            runs.append((scenario.replace("\\", "/"), int(seed)))
    if not runs:
        raise ValueError("The manifest has no TRAIN scenarios with tuning seeds.")
    return runs


def _read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def _append_row(path: Path, row: dict) -> None:
    new_file = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerow({field: row.get(field, "") for field in FIELDS})


def _write_summary(
    rows: list[dict[str, str]], path: Path, selected_intervals: set[float]
) -> list[dict[str, str]]:
    grouped: dict[float, list[float]] = {}
    for row in rows:
        if row.get("status") != "completed":
            continue
        try:
            interval = float(row["decision_interval_seconds"])
            delay = float(row["avg_delay_time_loss"])
        except (KeyError, ValueError):
            continue
        if interval in selected_intervals and math.isfinite(delay):
            grouped.setdefault(interval, []).append(delay)

    fields = (
        "decision_interval_seconds", "run_count",
        "mean_avg_delay_time_loss", "sd_avg_delay_time_loss",
    )
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for interval, values in sorted(grouped.items()):
            writer.writerow({
                "decision_interval_seconds": interval,
                "run_count": len(values),
                "mean_avg_delay_time_loss": statistics.fmean(values),
                "sd_avg_delay_time_loss": (
                    statistics.stdev(values) if len(values) > 1 else 0.0
                ),
            })
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "scenario_manifest.json")
    parser.add_argument("--intervals", nargs="+", type=float, default=list(DEFAULT_INTERVALS))
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--sensor-length", type=float, default=DEFAULT_SENSOR_LENGTH_METERS)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if not args.intervals or any(
        not math.isfinite(value) or value <= 0 for value in args.intervals
    ):
        parser.error("--intervals must contain positive finite numbers")

    intervals = list(dict.fromkeys(args.intervals))
    manifest_path = args.manifest if args.manifest.is_absolute() else ROOT / args.manifest
    try:
        manifest_rel = str(manifest_path.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        manifest_rel = manifest_path.name

    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    train_runs = _manifest_training_runs(manifest_path)
    raw_path = output / "runs.csv"
    summary_path = output / "summary.csv"
    metadata_path = output / "tuning.json"
    rows = _read_rows(raw_path)

    metadata = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "manifest": manifest_rel,
        "train_scenarios": sorted({scenario for scenario, _ in train_runs}),
        "tuning_seeds_by_scenario": {
            scenario: sorted(seed for candidate, seed in train_runs if candidate == scenario)
            for scenario in sorted({scenario for scenario, _ in train_runs})
        },
        "decision_intervals_seconds": intervals,
        "workers": args.workers,
        "sensor_length_meters": args.sensor_length,
        "selection_metric": "minimum mean avg_delay_time_loss (SUMO tripinfo timeLoss)",
    }
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    done = {
        (row.get("scenario"), row.get("seed"), row.get("decision_interval_seconds"))
        for row in rows if row.get("status") == "completed"
    }
    tasks = [
        (scenario, seed, interval)
        for interval in intervals
        for scenario, seed in train_runs
        if (scenario, str(seed), str(interval)) not in done
    ]

    started = time.monotonic()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(_worker, scenario, seed, interval, output, args.sensor_length):
            (scenario, seed, interval)
            for scenario, seed, interval in tasks
        }
        for index, future in enumerate(as_completed(futures), start=1):
            scenario, seed, interval = futures[future]
            try:
                result = future.result()
            except Exception as error:
                result = {
                    "scenario": scenario, "seed": seed,
                    "decision_interval_seconds": interval,
                    "status": "failed", "error": repr(error),
                }
            _append_row(raw_path, result)
            rows.append({field: str(result.get(field, "")) for field in FIELDS})
            print(
                f"[{index}/{len(tasks)}] {scenario} seed={seed} "
                f"interval={interval:g}s status={result.get('status')} "
                f"timeLoss={result.get('avg_delay_time_loss', '')}",
                flush=True,
            )
            _write_summary(rows, summary_path, set(intervals))

    for interval in intervals:
        interval_dir = output / f"interval_{interval:g}"
        if interval_dir.exists():
            try:
                interval_dir.rmdir()
            except OSError:
                pass

    summary_rows = _write_summary(rows, summary_path, set(intervals))
    if summary_rows:
        selected = min(summary_rows, key=lambda row: float(row["mean_avg_delay_time_loss"]))
        metadata["selected_interval_seconds"] = float(selected["decision_interval_seconds"])
        metadata["selected_mean_avg_delay_time_loss"] = float(selected["mean_avg_delay_time_loss"])
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Runs: {raw_path}")
    print(f"Summary: {summary_path}")
    print(f"Tuning settings: {metadata_path}")
    print(f"Elapsed: {time.monotonic() - started:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
