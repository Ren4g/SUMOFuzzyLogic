"""Run reproducible controller comparisons and V1/V2 ablations in SUMO."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import json
import math
import os
import shutil
import statistics
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "results" / "experiment_V1vsV2"
STEP_LENGTH = 1.0
FIXED_GREEN = 30
YELLOW = 3
MAX_SIM_TIME = 15000
QUEUE_MEASUREMENT_SCOPE = "short junction fragments plus upstream approach lanes"
STRATEGIES = (
    "fixed",
    "proportional",
    "fuzzy_v1",
    "fuzzy_v2",
    "v2_no_normalization",
    "v2_no_empty_minimum",
    "fuzzy_v3",
    "fuzzy_v3_ga",
    "v3_no_normalization",
    "v3_no_empty_minimum",
)
FIELDS = (
    "scenario", "seed", "strategy", "status", "sim_time", "vehicle_count",
    "loaded_vehicles", "departed_vehicles", "uninserted_at_end",
    "max_waiting_to_insert", "avg_delay_time_loss", "avg_depart_delay",
    "max_depart_delay", "avg_waiting_time", "max_vehicle_waiting_time",
    "max_direction_queue", "mean_green_duration", "arrived", "pending", "error",
)


def _load_sumo():
    sumo_home = os.environ.get("SUMO_HOME")
    if not sumo_home:
        executable = shutil.which("sumo") or shutil.which("sumo.exe")
        if executable:
            sumo_home = str(Path(executable).resolve().parent.parent)
    if not sumo_home or not (Path(sumo_home) / "tools").is_dir():
        raise RuntimeError("Set SUMO_HOME to the SUMO installation directory.")
    tools_dir = str(Path(sumo_home) / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)


_load_sumo()

import sumolib  # noqa: E402
import traci  # noqa: E402
import traci.constants as tc  # noqa: E402

from control.control_traffic_light import set_fixed_timing  # noqa: E402
from control.fuzzy_phase_controller import (  # noqa: E402
    DEFAULT_SENSOR_LENGTH_METERS,
    FuzzyPhaseController,
    PeriodicFuzzyPhaseController,
    count_halting_vehicles,
)
from fuzzy.v1.fuzzy_controller import fuzzy_green_time as fuzzy_v1  # noqa: E402
from fuzzy.fuzzy_v3.fuzzy_controller import (  # noqa: E402
    DECISION_INTERVAL_SECONDS as V3_DECISION_INTERVAL,
    fuzzy_green_time as fuzzy_v3,
)
from fuzzy.fuzzy_v2.fuzzy_controller import (  # noqa: E402
    ACTIVITY_QUEUE as V2_ACTIVITY_QUEUE,
    MAX_GREEN as V2_MAX_GREEN,
    MIN_GREEN as V2_MIN_GREEN,
    QUEUE_MAX as V2_QUEUE_MAX,
    _mamdani as v2_mamdani,
    normalize_queues,
    validate_queue,
)


def proportional_green(own_queue: float, other_queue: float) -> float:
    """Allocate a 10–60 second green in proportion to the two queues."""
    own = max(0.0, float(own_queue))
    other = max(0.0, float(other_queue))
    total = own + other
    if total == 0:
        return 10.0
    return min(60.0, max(10.0, 60.0 * own / total))


def v2_ablation_green(
    own_queue: float,
    other_queue: float,
    *,
    normalize_pair: bool = True,
    empty_minimum: bool = True,
) -> float:
    """Run V2 with one selected behavior switched off for ablation."""
    own = validate_queue(own_queue, "own_queue")
    other = validate_queue(other_queue, "other_queue")

    if normalize_pair:
        own_input, other_input = normalize_queues(own, other)
    else:
        own_input, other_input = min(own, V2_QUEUE_MAX), min(other, V2_QUEUE_MAX)

    raw_green = v2_mamdani(own_input, other_input)
    if own == 0:
        if empty_minimum:
            return V2_MIN_GREEN
        # Ablation: expose the Mamdani result when the served direction is empty.
        return float(min(V2_MAX_GREEN, max(V2_MIN_GREEN, raw_green)))

    activity = min(own / V2_ACTIVITY_QUEUE, 1.0)
    green = V2_MIN_GREEN + activity * (raw_green - V2_MIN_GREEN)
    return float(min(V2_MAX_GREEN, max(V2_MIN_GREEN, green)))


def v3_ablation_green(
    own_queue: float,
    other_queue: float,
    *,
    normalize_pair: bool = True,
    empty_minimum: bool = True,
    elapsed_green: float = 0.0,
) -> float:
    """Run V3 with one selected behavior switched off for ablation."""
    elapsed = float(elapsed_green)
    if not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError("elapsed_green must be a finite non-negative number.")

    own = validate_queue(own_queue, "own_queue")
    other = validate_queue(other_queue, "other_queue")

    if normalize_pair:
        own_input, other_input = normalize_queues(own, other)
    else:
        own_input, other_input = min(own, V2_QUEUE_MAX), min(other, V2_QUEUE_MAX)

    raw_green = v2_mamdani(own_input, other_input)
    if own == 0:
        if empty_minimum:
            return V2_MIN_GREEN
        return float(min(V2_MAX_GREEN, max(V2_MIN_GREEN, raw_green)))

    if elapsed > 0.0:
        return float(min(V2_MAX_GREEN, max(V2_MIN_GREEN, raw_green)))

    activity = min(own / V2_ACTIVITY_QUEUE, 1.0)
    green = V2_MIN_GREEN + activity * (raw_green - V2_MIN_GREEN)
    return float(min(V2_MAX_GREEN, max(V2_MIN_GREEN, green)))


def policy_for(strategy: str, ga_params: dict | None = None):
    if strategy == "proportional":
        return proportional_green
    if strategy == "fuzzy_v1":
        return fuzzy_v1
    if strategy == "fuzzy_v2":
        return lambda own, other: v2_ablation_green(own, other)
    if strategy == "v2_no_normalization":
        return lambda own, other: v2_ablation_green(
            own, other, normalize_pair=False
        )
    if strategy == "v2_no_empty_minimum":
        return lambda own, other: v2_ablation_green(
            own, other, empty_minimum=False
        )
    if strategy == "fuzzy_v3":
        return fuzzy_v3
    if strategy == "fuzzy_v3_ga":
        if not ga_params:
            raise ValueError("fuzzy_v3_ga requires --ga-params-file with parameters.")
        return lambda own, other, elapsed_green=0.0: fuzzy_v3(
            own, other, elapsed_green=elapsed_green, params=ga_params
        )
    if strategy == "v3_no_normalization":
        return lambda own, other, elapsed_green=0.0: v3_ablation_green(
            own, other, normalize_pair=False, elapsed_green=elapsed_green
        )
    if strategy == "v3_no_empty_minimum":
        return lambda own, other, elapsed_green=0.0: v3_ablation_green(
            own, other, empty_minimum=False, elapsed_green=elapsed_green
        )
    return None


def resolve_scenario_config(scenario: str) -> Path:
    as_path = Path(scenario)
    if as_path.is_file() and as_path.suffix == ".sumocfg":
        return as_path
    scenario_path = Path(scenario)
    candidates = [
        ROOT / "sumo" / f"{scenario}.sumocfg",
        ROOT / "sumo" / scenario_path / f"{scenario_path.name}.sumocfg",
        ROOT / "sumo" / "scenarios_v2" / f"{scenario_path.name}.sumocfg",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    scenario_dir = ROOT / "sumo" / scenario_path
    configs = sorted(scenario_dir.glob("*.sumocfg"))
    if len(configs) != 1:
        raise RuntimeError(
            f"Expected one .sumocfg for {scenario!r}; checked {candidates} "
            f"and found {len(configs)} in {scenario_dir}"
        )
    return configs[0]


def tripinfo_metrics(path: Path) -> dict[str, float | int]:
    delays: list[float] = []
    depart_delays: list[float] = []
    waits: list[float] = []
    for _, element in ET.iterparse(path, events=("end",)):
        if element.tag == "tripinfo":
            delay = float(element.get("timeLoss", "nan"))
            dep_delay = float(element.get("departDelay", "nan"))
            wait = float(element.get("waitingTime", "nan"))
            if math.isfinite(delay):
                delays.append(delay)
            if math.isfinite(dep_delay):
                depart_delays.append(dep_delay)
            if math.isfinite(wait):
                waits.append(wait)
            element.clear()
    return {
        "vehicle_count": len(delays),
        "avg_delay_time_loss": statistics.fmean(delays) if delays else math.nan,
        "avg_depart_delay": statistics.fmean(depart_delays) if depart_delays else math.nan,
        "max_depart_delay": max(depart_delays, default=math.nan),
        "avg_waiting_time": statistics.fmean(waits) if waits else math.nan,
        "max_vehicle_waiting_time": max(waits, default=math.nan),
    }


def summary_metrics(path: Path) -> dict[str, int]:
    loaded_end = inserted_end = max_waiting_ins = 0
    for _, element in ET.iterparse(path, events=("end",)):
        if element.tag == "step":
            loaded_end = int(element.get("loaded", "0"))
            inserted_end = int(element.get("inserted", "0"))
            w = int(element.get("waiting", "0"))
            if w > max_waiting_ins:
                max_waiting_ins = w
            element.clear()
    return {
        "loaded_vehicles": loaded_end,
        "departed_vehicles": inserted_end,
        "uninserted_at_end": max(0, loaded_end - inserted_end),
        "max_waiting_to_insert": max_waiting_ins,
    }


def run_one(
    scenario: str,
    seed: int,
    strategy: str,
    output: Path,
    sensor_length_meters: float = DEFAULT_SENSOR_LENGTH_METERS,
    v3_decision_interval_seconds: float | None = None,
    ga_params: dict | None = None,
) -> dict:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    config_path = resolve_scenario_config(scenario)

    safe_name = scenario.replace("/", "_").replace("\\", "_")
    output.mkdir(parents=True, exist_ok=True)
    temp_output_dir = Path(tempfile.mkdtemp(prefix="controller_run_", dir=output))
    tripinfo_path = temp_output_dir / f"_tripinfo_{safe_name}_{strategy}_{seed}.xml"
    summary_path = temp_output_dir / f"_summary_{safe_name}_{strategy}_{seed}.xml"

    def cleanup_temp_xml() -> None:
        # TraCI is closed before this is called; brief retries cover Windows handle release.
        cleanup_error = None
        for path in (tripinfo_path, summary_path):
            for attempt in range(8):
                try:
                    path.unlink(missing_ok=True)
                    break
                except PermissionError:
                    if attempt == 7:
                        cleanup_error = cleanup_error or PermissionError(
                            f"Could not remove temporary SUMO output: {path}"
                        )
                        break
                    time.sleep(0.1)
        for attempt in range(8):
            try:
                temp_output_dir.rmdir()
                break
            except FileNotFoundError:
                break
            except PermissionError:
                if attempt == 7:
                    cleanup_error = cleanup_error or PermissionError(
                        f"Could not remove temporary SUMO output directory: {temp_output_dir}"
                    )
                    break
                time.sleep(0.1)
        if cleanup_error is not None:
            raise cleanup_error
    command = [
        sumolib.checkBinary("sumo"), "-c", str(config_path),
        "--step-length", str(STEP_LENGTH),
        "--end", str(MAX_SIM_TIME),
        "--tripinfo-output", str(tripinfo_path),
        "--summary-output", str(summary_path),
        "--seed", str(seed),
        "--no-step-log", "true",
        "--duration-log.disable", "true",
    ]

    started = False
    arrived = 0
    max_direction_queue = 0
    sim_time = 0.0
    pending = 0
    try:
        traci.start(command)
        started = True
        tls_ids = traci.trafficlight.getIDList()
        if not tls_ids:
            raise RuntimeError("Scenario has no traffic light.")
        tls_id = tls_ids[0]

        # Use identical clearance timings in every strategy; only main green changes.
        set_fixed_timing(tls_id, green=FIXED_GREEN, yellow=YELLOW)
        policy = policy_for(strategy, ga_params)
        if strategy in ("fuzzy_v3", "fuzzy_v3_ga") or strategy.startswith("v3_"):
            controller = PeriodicFuzzyPhaseController(
                tls_id,
                sensor_length_meters=sensor_length_meters,
                decision_interval_seconds=(
                    V3_DECISION_INTERVAL
                    if v3_decision_interval_seconds is None
                    else v3_decision_interval_seconds
                ),
                policy_fn=policy,
                verbose=False,
            )
            controller.apply_current_phase()
        else:
            controller = FuzzyPhaseController(
                tls_id, sensor_length_meters=sensor_length_meters, verbose=False
            )
            if policy is not None:
                controller.fuzzy_green_time = policy
                controller.apply_current_phase()

        lane_ids = sorted({lane for _, lanes in controller.groups for lane in lanes})
        for lane_id in lane_ids:
            traci.lane.subscribe(
                lane_id, (tc.LAST_STEP_VEHICLE_HALTING_NUMBER,)
            )

        def sub_halting(lane_id: str) -> int:
            return (traci.lane.getSubscriptionResults(lane_id) or {}).get(
                tc.LAST_STEP_VEHICLE_HALTING_NUMBER, 0
            )

        def sample_queues():
            nonlocal max_direction_queue
            for _, segments in controller.group_segments:
                # Full-approach evaluation count (zone_length_meters=None) via shared function.
                count = count_halting_vehicles(
                    segments, zone_length_meters=None, lane_halting_fn=sub_halting
                )
                max_direction_queue = max(max_direction_queue, count)

        sample_queues()
        while traci.simulation.getMinExpectedNumber() > 0:
            if traci.simulation.getTime() >= MAX_SIM_TIME:
                break
            traci.simulationStep()
            arrived += traci.simulation.getArrivedNumber()
            sim_time = traci.simulation.getTime()
            if policy is not None:
                controller.apply_current_phase()
            sample_queues()
        pending = traci.simulation.getMinExpectedNumber()
        sim_time = traci.simulation.getTime()
        controller.finalize_phase_durations(sim_time)
        mean_green_duration = controller.mean_green_duration()
    finally:
        try:
            if started:
                traci.close()
        finally:
            if sys.exc_info()[0] is not None:
                cleanup_temp_xml()

    try:
        metrics = tripinfo_metrics(tripinfo_path) if tripinfo_path.exists() else {
            "vehicle_count": 0,
            "avg_delay_time_loss": math.nan,
            "avg_depart_delay": math.nan,
            "max_depart_delay": math.nan,
            "avg_waiting_time": math.nan,
            "max_vehicle_waiting_time": math.nan,
        }
        sum_metrics = summary_metrics(summary_path) if summary_path.exists() else {
            "loaded_vehicles": 0,
            "departed_vehicles": 0,
            "uninserted_at_end": 0,
            "max_waiting_to_insert": 0,
        }
        return {
            "scenario": scenario,
            "seed": seed,
            "strategy": strategy,
            "status": "completed" if pending == 0 else "incomplete",
            "sim_time": round(sim_time, 2),
            **metrics,
            **sum_metrics,
            "max_direction_queue": max_direction_queue,
            "mean_green_duration": (
                round(mean_green_duration, 4)
                if mean_green_duration is not None
                else (float(FIXED_GREEN) if strategy == "fixed" else math.nan)
            ),
            "arrived": arrived,
            "pending": pending,
            "error": "",
        }
    finally:
        cleanup_temp_xml()


def load_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def append_row(path: Path, row: dict) -> None:
    new_file = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerow(row)


def write_summary(rows: list[dict[str, str]], output: Path) -> None:
    completed = [row for row in rows if row.get("status") == "completed"]
    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in completed:
        grouped[(row["scenario"], row["strategy"])].append(row)

    metrics = (
        "avg_delay_time_loss", "avg_depart_delay", "max_vehicle_waiting_time",
        "max_direction_queue", "avg_waiting_time", "mean_green_duration",
    )
    fields = ["scenario", "strategy", "seed_count"]
    for metric in metrics:
        fields.extend((f"mean_{metric}", f"sd_{metric}", f"max_{metric}"))
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for (scenario, strategy), values in sorted(grouped.items()):
            row = {"scenario": scenario, "strategy": strategy, "seed_count": len(values)}
            for metric in metrics:
                numbers = [float(item[metric]) for item in values if item.get(metric) not in ("", "nan")]
                row[f"mean_{metric}"] = statistics.fmean(numbers) if numbers else ""
                row[f"sd_{metric}"] = statistics.stdev(numbers) if len(numbers) > 1 else 0.0
                row[f"max_{metric}"] = max(numbers) if numbers else ""
            writer.writerow(row)


def write_paired_effects(rows: list[dict[str, str]], output: Path) -> None:
    """Summarize same-seed paired differences for V2 and its ablations."""
    lookup = {
        (row.get("scenario"), row.get("seed"), row.get("strategy")): row
        for row in rows
        if row.get("status") == "completed"
    }
    comparisons = (
        ("v1_vs_v2", "fuzzy_v1", "fuzzy_v2"),
        ("v2_vs_v3", "fuzzy_v2", "fuzzy_v3"),

        ("normalization_contribution", "v2_no_normalization", "fuzzy_v2"),
        ("empty_minimum_contribution", "v2_no_empty_minimum", "fuzzy_v2"),
        ("v3_normalization_contribution", "v3_no_normalization", "fuzzy_v3"),
        ("v3_empty_minimum_contribution", "v3_no_empty_minimum", "fuzzy_v3"),
    )
    metrics = (
        "avg_delay_time_loss", "max_vehicle_waiting_time", "max_direction_queue",
    )
    fields = (
        "scenario", "comparison", "metric", "seed_count",
        "mean_reference", "mean_comparison", "mean_reduction",
        "sd_paired_reduction", "reduction_percent_of_reference",
    )
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        scenarios = sorted({key[0] for key in lookup})
        for scenario in scenarios:
            seeds = sorted({key[1] for key in lookup if key[0] == scenario}, key=int)
            for name, reference_name, comparison_name in comparisons:
                paired = [
                    (lookup[(scenario, seed, reference_name)],
                     lookup[(scenario, seed, comparison_name)])
                    for seed in seeds
                    if (scenario, seed, reference_name) in lookup
                    and (scenario, seed, comparison_name) in lookup
                ]
                for metric in metrics:
                    values = []
                    for reference, comparison in paired:
                        try:
                            left, right = float(reference[metric]), float(comparison[metric])
                        except (KeyError, ValueError):
                            continue
                        if math.isfinite(left) and math.isfinite(right):
                            values.append((left, right, left - right))
                    if not values:
                        continue
                    mean_reference = statistics.fmean(item[0] for item in values)
                    mean_comparison = statistics.fmean(item[1] for item in values)
                    mean_reduction = statistics.fmean(item[2] for item in values)
                    writer.writerow({
                        "scenario": scenario,
                        "comparison": name,
                        "metric": metric,
                        "seed_count": len(values),
                        "mean_reference": mean_reference,
                        "mean_comparison": mean_comparison,
                        "mean_reduction": mean_reduction,
                        "sd_paired_reduction": (
                            statistics.stdev(item[2] for item in values)
                            if len(values) > 1 else 0.0
                        ),
                        "reduction_percent_of_reference": (
                            100.0 * mean_reduction / mean_reference
                            if mean_reference else ""
                        ),
                    })


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenarios", nargs="+", help="Scenario folder names under sumo/; default: all")
    parser.add_argument("--seeds", nargs="+", type=int, default=list(range(1, 11)))
    parser.add_argument("--strategies", nargs="+", choices=STRATEGIES, default=list(STRATEGIES))
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--sensor-length", type=float, default=DEFAULT_SENSOR_LENGTH_METERS)
    parser.add_argument(
        "--v3-decision-interval", type=float, default=None,
        help="Override the V3 decision interval in seconds; default uses the controller setting.",
    )
    parser.add_argument("--ga-params-file", type=Path, default=None,
                        help="JSON parameter file required by fuzzy_v3_ga.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    ga_params = None
    if "fuzzy_v3_ga" in args.strategies:
        if args.ga_params_file is None:
            parser.error("--ga-params-file is required with fuzzy_v3_ga")
        ga_path = args.ga_params_file if args.ga_params_file.is_absolute() else ROOT / args.ga_params_file
        try:
            ga_params = json.loads(ga_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            parser.error(f"Cannot read GA params JSON: {error}")
    if args.workers < 1:
        parser.error("--workers must be at least 1")

    scenarios = args.scenarios or sorted(
        path.parent.name
        for path in (ROOT / "sumo").glob("*/*.sumocfg")
        if len(list(path.parent.glob("*.sumocfg"))) == 1
    )
    if not scenarios:
        parser.error("No scenarios found.")
    for scenario in scenarios:
        resolve_scenario_config(scenario)

    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    raw_path = output / "runs.csv"
    summary_path = output / "summary.csv"
    metadata_path = output / "experiment.json"

    metadata = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scenarios": scenarios,
        "seeds": args.seeds,
        "strategies": args.strategies,
        "workers": args.workers,
        "fixed_green_seconds": FIXED_GREEN,
        "yellow_seconds": YELLOW,
        "all_red_seconds": 2,
        "step_length_seconds": STEP_LENGTH,
        "sensor_length_meters": args.sensor_length,
        "v3_decision_interval_seconds": args.v3_decision_interval,
        "ga_params_file": str(args.ga_params_file) if args.ga_params_file else None,
        "ga_params": ga_params,
        "fuzzy_queue_universe": [0.0, V2_QUEUE_MAX],
        "fuzzy_membership_knots": {
            "Low": [0, 0, 12],
            "Medium": [0, 12, 28],
            "High": [12, 28, 60, 60],
        },
        "v2_activity_queue": V2_ACTIVITY_QUEUE,
        "queue_sampling_interval_seconds": STEP_LENGTH,
        "max_sim_time_seconds": MAX_SIM_TIME,
        "proportional_formula": "clamp(10, 60, 60 * own_queue / (own_queue + other_queue)); 10 when both queues are zero",
        "average_delay_metric": "mean SUMO tripinfo timeLoss over completed trips",
        "depart_delay_metric": "mean SUMO tripinfo departDelay over completed trips",
        "max_wait_metric": "maximum SUMO tripinfo waitingTime over completed trips",
        "max_queue_metric": (
            "maximum sum of halting vehicles over the full approach of either dominant phase "
            "(zone_length_meters=None via count_halting_vehicles), sampled every "
            f"simulation step ({QUEUE_MEASUREMENT_SCOPE}); controller input uses L={args.sensor_length} m"
        ),
    }
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    existing = load_rows(raw_path)
    done = {
        (row.get("scenario"), row.get("seed"), row.get("strategy"))
        for row in existing
        if row.get("status") == "completed"
    }
    tasks = []
    skipped = 0
    for scenario in scenarios:
        for seed in args.seeds:
            for strategy in args.strategies:
                key = (scenario, str(seed), strategy)
                if key in done:
                    skipped += 1
                    continue
                tasks.append((scenario, seed, strategy))

    total = len(tasks)
    started_at = time.monotonic()
    complete_count = 0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(
                run_one, scenario, seed, strategy, output, args.sensor_length,
                args.v3_decision_interval, ga_params,
            ):
            (scenario, seed, strategy)
            for scenario, seed, strategy in tasks
        }
        for future in as_completed(futures):
            scenario, seed, strategy = futures[future]
            try:
                row = future.result()
            except Exception as error:  # preserve a resumable record on a failed run
                row = {
                    "scenario": scenario, "seed": seed, "strategy": strategy,
                    "status": "failed", "sim_time": "", "vehicle_count": "",
                    "loaded_vehicles": "", "departed_vehicles": "",
                    "uninserted_at_end": "", "max_waiting_to_insert": "",
                    "avg_delay_time_loss": "", "avg_depart_delay": "",
                    "max_depart_delay": "", "avg_waiting_time": "",
                    "max_vehicle_waiting_time": "", "max_direction_queue": "",
                    "arrived": "", "pending": "", "error": repr(error),
                }
            append_row(raw_path, row)
            existing.append({key: str(value) for key, value in row.items()})
            if row["status"] == "completed":
                done.add((scenario, str(seed), strategy))
            complete_count += 1
            print(
                f"[{complete_count}/{total}] {scenario} seed={seed} {strategy}: "
                f"{row['status']} vehicles={row.get('vehicle_count')} "
                f"delay={row.get('avg_delay_time_loss')} "
                f"max_wait={row.get('max_vehicle_waiting_time')} "
                f"max_queue={row.get('max_direction_queue')} "
                f"elapsed={time.monotonic() - started_at:.1f}s",
                flush=True,
            )
            write_summary(existing, summary_path)

    write_summary(existing, summary_path)
    write_paired_effects(existing, output / "paired_effects.csv")
    if skipped:
        print(f"Skipped {skipped} already completed runs.", flush=True)
    print(f"Per-run results: {raw_path}")
    print(f"Seed summary: {summary_path}")
    print(f"Experiment settings: {metadata_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
