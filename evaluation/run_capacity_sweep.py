"""Find the fixed-time intersection's demand tipping point with random arrivals."""

from __future__ import annotations

import csv
import json
import math
import os
import shutil
import statistics
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENARIO = "4huong3lan"
MULTIPLIERS = (0.30, 0.50, 0.70, 0.90, 1.10, 1.30,
               1.50, 1.70, 1.90, 2.10, 2.30, 2.50)
SEEDS = tuple(range(1, 11))
STEP_LENGTH = 1.0
MAX_SIM_TIME = 15000
OUTPUT = ROOT / "results" / "capacity_sweep_4huong3lan"


def load_sumo() -> None:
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


load_sumo()

import sumolib  # noqa: E402
import traci  # noqa: E402

from control.control_traffic_light import set_fixed_timing  # noqa: E402


def create_random_routes(source: Path, target: Path, multiplier: float) -> int:
    tree = ET.parse(source)
    flow_count = 0
    for flow in tree.getroot().findall("flow"):
        hourly_rate = float(flow.attrib.pop("vehsPerHour")) * multiplier
        arrival_rate_per_second = hourly_rate / 3600.0
        flow.set("period", f"exp({arrival_rate_per_second:.12f})")
        flow_count += 1
    tree.write(target, encoding="utf-8", xml_declaration=True)
    return flow_count


def read_tripinfo(path: Path) -> dict[str, float | int]:
    delays: list[float] = []
    waits: list[float] = []
    for _, element in ET.iterparse(path, events=("end",)):
        if element.tag == "tripinfo":
            delay = float(element.get("timeLoss", "nan"))
            waiting = float(element.get("waitingTime", "nan"))
            if math.isfinite(delay):
                delays.append(delay)
            if math.isfinite(waiting):
                waits.append(waiting)
            element.clear()
    return {
        "completed_vehicles": len(delays),
        "mean_delay_seconds": statistics.fmean(delays) if delays else math.nan,
        "mean_waiting_seconds": statistics.fmean(waits) if waits else math.nan,
        "max_vehicle_waiting_seconds": max(waits, default=math.nan),
    }


def run_one(multiplier: float, seed: int, net_file: Path, route_file: Path) -> dict:
    tripinfo = OUTPUT / f"_tripinfo_{int(multiplier * 100)}pct_seed{seed}.xml"
    command = [
        sumolib.checkBinary("sumo"), "-n", str(net_file), "-r", str(route_file),
        "--step-length", str(STEP_LENGTH), "--end", str(MAX_SIM_TIME),
        "--tripinfo-output", str(tripinfo), "--seed", str(seed),
        "--no-step-log", "true", "--duration-log.disable", "true",
    ]
    started = False
    arrived = departed = 0
    sim_time = 0.0
    pending = 0
    try:
        traci.start(command)
        started = True
        tls_ids = traci.trafficlight.getIDList()
        if not tls_ids:
            raise RuntimeError("Scenario has no traffic light.")
        set_fixed_timing(tls_ids[0], green=30, yellow=3, all_red=2)
        while traci.simulation.getMinExpectedNumber() > 0:
            if traci.simulation.getTime() >= MAX_SIM_TIME:
                break
            traci.simulationStep()
            arrived += traci.simulation.getArrivedNumber()
            departed += traci.simulation.getDepartedNumber()
            sim_time = traci.simulation.getTime()
        pending = traci.simulation.getMinExpectedNumber()
        sim_time = traci.simulation.getTime()
    finally:
        if started:
            traci.close()

    metrics = read_tripinfo(tripinfo) if tripinfo.exists() else {
        "completed_vehicles": 0,
        "mean_delay_seconds": math.nan,
        "mean_waiting_seconds": math.nan,
        "max_vehicle_waiting_seconds": math.nan,
    }
    tripinfo.unlink(missing_ok=True)
    return {
        "scenario": SCENARIO,
        "demand_percent": round(multiplier * 100),
        "seed": seed,
        "status": "completed" if pending == 0 else "incomplete",
        "departed_vehicles": departed,
        "completed_vehicles": metrics["completed_vehicles"],
        "mean_delay_seconds": metrics["mean_delay_seconds"],
        "mean_waiting_seconds": metrics["mean_waiting_seconds"],
        "max_vehicle_waiting_seconds": metrics["max_vehicle_waiting_seconds"],
        "arrived": arrived,
        "pending": pending,
        "sim_time_seconds": round(sim_time, 2),
    }


def write_csv(path: Path, rows: list[dict], fields: tuple[str, ...]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows: list[dict]) -> list[dict]:
    result = []
    for multiplier in MULTIPLIERS:
        demand = round(multiplier * 100)
        group = [row for row in rows if row["demand_percent"] == demand]
        delays = [float(row["mean_delay_seconds"]) for row in group
                  if math.isfinite(float(row["mean_delay_seconds"]))]
        vehicles = [int(row["departed_vehicles"]) for row in group]
        result.append({
            "demand_percent_of_baseline": demand,
            "seed_count": len(group),
            "mean_departed_vehicles": statistics.fmean(vehicles) if vehicles else "",
            "min_departed_vehicles": min(vehicles) if vehicles else "",
            "max_departed_vehicles": max(vehicles) if vehicles else "",
            "mean_delay_seconds": statistics.fmean(delays) if delays else "",
            "sd_delay_seconds": statistics.stdev(delays) if len(delays) > 1 else 0.0,
            "max_delay_seconds": max(delays) if delays else "",
        })
    return result


def main() -> int:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    scenario_dir = ROOT / "sumo" / SCENARIO
    net_files = sorted(scenario_dir.glob("*.net.xml"))
    route_source = scenario_dir / "routes.rou.xml"
    if len(net_files) != 1:
        raise RuntimeError(f"Expected one net file, found {len(net_files)}")

    route_files = {}
    flow_count_by_level = {}
    for multiplier in MULTIPLIERS:
        percent = round(multiplier * 100)
        route_file = OUTPUT / f"routes_{percent}pct_random.rou.xml"
        flow_count_by_level[str(percent)] = create_random_routes(
            route_source, route_file, multiplier
        )
        route_files[multiplier] = route_file

    metadata = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scenario": SCENARIO,
        "demand_multipliers": list(MULTIPLIERS),
        "seeds": list(SEEDS),
        "strategy": "fixed-time: 30s main green, 3s yellow, 2s all-red",
        "random_arrivals": "SUMO period=exp(arrival_rate_vehicles_per_second), a Poisson arrival process",
        "baseline_flow_rates_preserved_by_movement": True,
        "flow_count": flow_count_by_level,
        "step_length_seconds": STEP_LENGTH,
        "demand_end_seconds": 3600,
        "max_sim_time_seconds": MAX_SIM_TIME,
        "delay_metric": "mean SUMO tripinfo timeLoss over completed trips",
        "source_routes": str(route_source.relative_to(ROOT)),
    }
    (OUTPUT / "experiment.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    fields = (
        "scenario", "demand_percent", "seed", "status", "departed_vehicles",
        "completed_vehicles", "mean_delay_seconds", "mean_waiting_seconds",
        "max_vehicle_waiting_seconds", "arrived", "pending", "sim_time_seconds",
    )
    runs_path = OUTPUT / "runs.csv"
    rows = []
    if runs_path.exists():
        with runs_path.open("r", newline="", encoding="utf-8-sig") as handle:
            for raw in csv.DictReader(handle):
                row = dict(raw)
                for key in ("demand_percent", "seed", "departed_vehicles",
                            "completed_vehicles", "arrived", "pending"):
                    row[key] = int(row[key])
                for key in ("mean_delay_seconds", "mean_waiting_seconds",
                            "max_vehicle_waiting_seconds", "sim_time_seconds"):
                    row[key] = float(row[key])
                rows.append(row)
    done = {
        (row["demand_percent"], row["seed"])
        for row in rows if row["status"] == "completed"
    }
    start = time.monotonic()
    tasks = [
        (multiplier, seed)
        for multiplier in MULTIPLIERS for seed in SEEDS
        if (round(multiplier * 100), seed) not in done
    ]
    total = len(tasks)
    if total == 0:
        print(f"All {len(rows)} requested runs are already complete.")
        return 0
    for index, (multiplier, seed) in enumerate(tasks, start=1):
        row = run_one(multiplier, seed, net_files[0], route_files[multiplier])
        rows.append(row)
        write_csv(runs_path, rows, fields)
        summary = summarize(rows)
        write_csv(
            OUTPUT / "summary.csv", summary,
            ("demand_percent_of_baseline", "seed_count", "mean_departed_vehicles",
             "min_departed_vehicles", "max_departed_vehicles", "mean_delay_seconds",
             "sd_delay_seconds", "max_delay_seconds"),
        )
        print(
            f"[{index}/{total}] {row['demand_percent']}% seed={seed} "
            f"{row['status']} n={row['departed_vehicles']} "
            f"delay={row['mean_delay_seconds']:.2f}s "
            f"elapsed={time.monotonic() - start:.1f}s",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
