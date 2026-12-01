"""Capacity sweep v2 for 4huong3lan across 50/50, 70/30, and 85/15 directional splits."""

from __future__ import annotations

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
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENARIO_NET = ROOT / "sumo" / "4huong3lan" / "intersection2.net.xml"
OUTPUT = ROOT / "results" / "capacity_sweep_v2"

BASE_TOTAL_VPH = 2000.0
SPLITS: tuple[tuple[str, float, str], ...] = (
    ("50_50", 0.50, "Cân bằng 50/50"),
    ("70_30", 0.70, "Lệch vừa 70/30"),
    ("85_15", 0.85, "Lệch mạnh 85/15"),
)
MULTIPLIERS: tuple[float, ...] = (
    0.30, 0.50, 0.70, 0.90, 1.10, 1.30,
    1.50, 1.70, 1.90, 2.10, 2.30, 2.50,
)
SEEDS: tuple[int, ...] = tuple(range(1, 11))
STEP_LENGTH = 1.0
DEMAND_END_SECONDS = 3600
MAX_SIM_TIME = 15000
FIXED_GREEN = 30
YELLOW = 3
ALL_RED = 2
THRESHOLD_MULTIPLIER = 1.75

TURN_SHARES: tuple[tuple[str, float], ...] = (
    ("thang", 0.70),
    ("trai", 0.15),
    ("phai", 0.15),
)

APPROACH_TOPOLOGY: tuple[tuple[str, str, str, str, str, str], ...] = (
    # prefix, from_edge, straight_to, left_to, right_to, axis
    ("b", "bottom0A0", "A0top0", "A0left0", "A0right0", "main"),
    ("t", "top0A0", "A0bottom0", "A0right0", "A0left0", "main"),
    ("l", "left0A0", "A0right0", "A0top0", "A0bottom0", "minor"),
    ("r", "right0A0", "A0left0", "A0bottom0", "A0top0", "minor"),
)

RUN_FIELDS: tuple[str, ...] = (
    "split_type",
    "main_share_pct",
    "minor_share_pct",
    "base_total_vph",
    "demand_percent",
    "target_vph",
    "seed",
    "status",
    "loaded_vehicles",
    "departed_vehicles",
    "completed_vehicles",
    "uninserted_at_end",
    "pending_at_end",
    "waiting_to_insert_at_3600",
    "max_waiting_to_insert",
    "vehicles_with_depart_delay_ge1s",
    "mean_delay_seconds",
    "mean_depart_delay_seconds",
    "max_depart_delay_seconds",
    "mean_total_delay_seconds",
    "mean_waiting_seconds",
    "max_vehicle_waiting_seconds",
    "arrived",
    "sim_time_seconds",
)

SUMMARY_FIELDS: tuple[str, ...] = (
    "split_type",
    "demand_percent_of_baseline",
    "target_vph",
    "seed_count",
    "completed_count",
    "mean_loaded_vehicles",
    "min_loaded_vehicles",
    "max_loaded_vehicles",
    "mean_departed_vehicles",
    "mean_uninserted_at_end",
    "max_uninserted_at_end",
    "mean_waiting_at_3600",
    "max_waiting_at_3600",
    "mean_max_waiting_to_insert",
    "max_max_waiting_to_insert",
    "mean_delay_seconds",
    "sd_delay_seconds",
    "max_delay_seconds",
    "mean_depart_delay_seconds",
    "sd_depart_delay_seconds",
    "max_depart_delay_seconds",
    "mean_total_delay_seconds",
    "mean_max_vehicle_waiting_seconds",
    "max_vehicle_waiting_seconds",
    "mean_sim_time_seconds",
    "max_sim_time_seconds",
)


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


def build_split_route_xml(main_share: float, multiplier: float) -> str:
    """Create Poisson <flow> XML for a split type and demand multiplier."""
    total_vph = BASE_TOTAL_VPH * multiplier
    main_approach_vph = total_vph * main_share / 2.0
    minor_approach_vph = total_vph * (1.0 - main_share) / 2.0

    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        "<routes>",
        '  <vType id="car" length="5" accel="2.6" decel="4.5" maxSpeed="13.89"/>',
    ]
    for prefix, from_edge, to_s, to_l, to_r, axis in APPROACH_TOPOLOGY:
        approach_vph = main_approach_vph if axis == "main" else minor_approach_vph
        targets = {"thang": to_s, "trai": to_l, "phai": to_r}
        for turn_name, turn_share in TURN_SHARES:
            rate_per_sec = (approach_vph * turn_share) / 3600.0
            lines.append(
                f'  <flow id="{prefix}_{turn_name}" type="car" '
                f'from="{from_edge}" to="{targets[turn_name]}" '
                f'begin="0" end="{DEMAND_END_SECONDS}" departLane="best" '
                f'period="exp({rate_per_sec:.12f})"/>'
            )
    lines.append("</routes>")
    return "\n".join(lines) + "\n"


def parse_simulation_outputs(tripinfo_path: Path, summary_path: Path) -> dict[str, float | int]:
    delays: list[float] = []
    depart_delays: list[float] = []
    total_delays: list[float] = []
    waits: list[float] = []
    ge1s_count = 0

    for _, element in ET.iterparse(tripinfo_path, events=("end",)):
        if element.tag == "tripinfo":
            delay = float(element.get("timeLoss", "nan"))
            dep_delay = float(element.get("departDelay", "nan"))
            waiting = float(element.get("waitingTime", "nan"))
            if math.isfinite(delay):
                delays.append(delay)
            if math.isfinite(dep_delay):
                depart_delays.append(dep_delay)
                if dep_delay >= 1.0:
                    ge1s_count += 1
            if math.isfinite(delay) and math.isfinite(dep_delay):
                total_delays.append(delay + dep_delay)
            if math.isfinite(waiting):
                waits.append(waiting)
            element.clear()

    loaded_end = 0
    inserted_end = 0
    ended_end = 0
    waiting_at_3600 = 0
    max_waiting_ins = 0

    for _, element in ET.iterparse(summary_path, events=("end",)):
        if element.tag == "step":
            t = float(element.get("time", "0"))
            w = int(element.get("waiting", "0"))
            loaded_end = int(element.get("loaded", "0"))
            inserted_end = int(element.get("inserted", "0"))
            ended_end = int(element.get("ended", "0"))
            if w > max_waiting_ins:
                max_waiting_ins = w
            if abs(t - DEMAND_END_SECONDS) < 0.5:
                waiting_at_3600 = w
            element.clear()

    return {
        "loaded_vehicles": loaded_end,
        "departed_vehicles": inserted_end,
        "completed_vehicles": len(delays),
        "uninserted_at_end": max(0, loaded_end - inserted_end),
        "waiting_to_insert_at_3600": waiting_at_3600,
        "max_waiting_to_insert": max_waiting_ins,
        "vehicles_with_depart_delay_ge1s": ge1s_count,
        "mean_delay_seconds": statistics.fmean(delays) if delays else math.nan,
        "mean_depart_delay_seconds": statistics.fmean(depart_delays) if depart_delays else math.nan,
        "max_depart_delay_seconds": max(depart_delays, default=math.nan),
        "mean_total_delay_seconds": statistics.fmean(total_delays) if total_delays else math.nan,
        "mean_waiting_seconds": statistics.fmean(waits) if waits else math.nan,
        "max_vehicle_waiting_seconds": max(waits, default=math.nan),
        "arrived": ended_end,
    }


def _finalize_pending_task(
    pending_item: tuple[dict, Path, Path, int, float],
) -> dict:
    meta, tf, sf, pending, sim_time = pending_item
    parsed = parse_simulation_outputs(tf, sf)
    tf.unlink(missing_ok=True)
    sf.unlink(missing_ok=True)
    return {
        **meta,
        "status": "completed" if pending == 0 else "incomplete",
        **parsed,
        "pending_at_end": pending,
        "sim_time_seconds": round(sim_time, 2),
    }


def run_worker_chunk(tasks: list[dict], temp_dir: str) -> list[dict]:
    """Execute a list of sweep tasks using one persistent SUMO process via traci.load."""
    d = Path(temp_dir)
    started = False
    pending_parse = None
    rows: list[dict] = []
    sumo_bin = sumolib.checkBinary("sumo")

    try:
        for task in tasks:
            split_type = task["split_type"]
            pct = task["demand_percent"]
            seed = task["seed"]
            tf = d / f"trip_{split_type}_{pct}_{seed}.xml"
            sf = d / f"sum_{split_type}_{pct}_{seed}.xml"
            args = [
                "-n", str(SCENARIO_NET),
                "-r", str(task["route_file"]),
                "--step-length", str(STEP_LENGTH),
                "--end", str(MAX_SIM_TIME),
                "--tripinfo-output", str(tf),
                "--summary-output", str(sf),
                "--seed", str(seed),
                "--no-step-log", "true",
                "--duration-log.disable", "true",
            ]
            if not started:
                traci.start([sumo_bin] + args)
                started = True
            else:
                traci.load(args)
            if pending_parse is not None:
                rows.append(_finalize_pending_task(pending_parse))
                pending_parse = None

            tls_ids = traci.trafficlight.getIDList()
            if not tls_ids:
                raise RuntimeError("Scenario has no traffic light.")
            set_fixed_timing(tls_ids[0], green=FIXED_GREEN, yellow=YELLOW, all_red=ALL_RED)
            traci.simulationStep(float(DEMAND_END_SECONDS))
            while (
                traci.simulation.getMinExpectedNumber() > 0
                and traci.simulation.getTime() < MAX_SIM_TIME
            ):
                traci.simulationStep()
            pending = traci.simulation.getMinExpectedNumber()
            sim_time = traci.simulation.getTime()
            pending_parse = (task["meta"], tf, sf, pending, sim_time)
    finally:
        if started:
            traci.close()

    if pending_parse is not None:
        rows.append(_finalize_pending_task(pending_parse))
    return rows


def write_csv(path: Path, rows: list[dict], fields: tuple[str, ...]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def summarize_split(split_type: str, rows: list[dict]) -> list[dict]:
    result = []
    for mult in MULTIPLIERS:
        demand_pct = round(mult * 100)
        group = [
            r for r in rows
            if r["split_type"] == split_type and int(r["demand_percent"]) == demand_pct
        ]
        completed = [r for r in group if r["status"] == "completed"]
        delays = [float(r["mean_delay_seconds"]) for r in group if math.isfinite(float(r["mean_delay_seconds"]))]
        dep_delays = [float(r["mean_depart_delay_seconds"]) for r in group if math.isfinite(float(r["mean_depart_delay_seconds"]))]
        tot_delays = [float(r["mean_total_delay_seconds"]) for r in group if math.isfinite(float(r["mean_total_delay_seconds"]))]
        max_waits = [float(r["max_vehicle_waiting_seconds"]) for r in group if math.isfinite(float(r["max_vehicle_waiting_seconds"]))]
        loaded = [int(r["loaded_vehicles"]) for r in group]
        departed = [int(r["departed_vehicles"]) for r in group]
        unins = [int(r["uninserted_at_end"]) for r in group]
        w3600 = [int(r["waiting_to_insert_at_3600"]) for r in group]
        wmax = [int(r["max_waiting_to_insert"]) for r in group]
        sim_t = [float(r["sim_time_seconds"]) for r in group]
        max_dd = [float(r["max_depart_delay_seconds"]) for r in group if math.isfinite(float(r["max_depart_delay_seconds"]))]
        result.append({
            "split_type": split_type,
            "demand_percent_of_baseline": demand_pct,
            "target_vph": round(BASE_TOTAL_VPH * mult, 2),
            "seed_count": len(group),
            "completed_count": len(completed),
            "mean_loaded_vehicles": statistics.fmean(loaded) if loaded else "",
            "min_loaded_vehicles": min(loaded) if loaded else "",
            "max_loaded_vehicles": max(loaded) if loaded else "",
            "mean_departed_vehicles": statistics.fmean(departed) if departed else "",
            "mean_uninserted_at_end": statistics.fmean(unins) if unins else "",
            "max_uninserted_at_end": max(unins) if unins else "",
            "mean_waiting_at_3600": statistics.fmean(w3600) if w3600 else "",
            "max_waiting_at_3600": max(w3600) if w3600 else "",
            "mean_max_waiting_to_insert": statistics.fmean(wmax) if wmax else "",
            "max_max_waiting_to_insert": max(wmax) if wmax else "",
            "mean_delay_seconds": statistics.fmean(delays) if delays else "",
            "sd_delay_seconds": statistics.stdev(delays) if len(delays) > 1 else 0.0,
            "max_delay_seconds": max(delays) if delays else "",
            "mean_depart_delay_seconds": statistics.fmean(dep_delays) if dep_delays else "",
            "sd_depart_delay_seconds": statistics.stdev(dep_delays) if len(dep_delays) > 1 else 0.0,
            "max_depart_delay_seconds": max(max_dd) if max_dd else "",
            "mean_total_delay_seconds": statistics.fmean(tot_delays) if tot_delays else "",
            "mean_max_vehicle_waiting_seconds": statistics.fmean(max_waits) if max_waits else "",
            "max_vehicle_waiting_seconds": max(max_waits) if max_waits else "",
            "mean_sim_time_seconds": statistics.fmean(sim_t) if sim_t else "",
            "max_sim_time_seconds": max(sim_t) if sim_t else "",
        })
    return result


def compute_threshold(summary_rows: list[dict]) -> dict:
    """Linearly interpolate the first demand level exceeding 1.75 * delay(30%)."""
    sorted_rows = sorted(summary_rows, key=lambda r: int(r["demand_percent_of_baseline"]))
    d30_row = next(r for r in sorted_rows if int(r["demand_percent_of_baseline"]) == 30)
    delay_30 = float(d30_row["mean_delay_seconds"])
    target_delay = THRESHOLD_MULTIPLIER * delay_30

    for i in range(len(sorted_rows) - 1):
        r0, r1 = sorted_rows[i], sorted_rows[i + 1]
        y0, y1 = float(r0["mean_delay_seconds"]), float(r1["mean_delay_seconds"])
        p0, p1 = float(r0["demand_percent_of_baseline"]), float(r1["demand_percent_of_baseline"])
        if y1 >= target_delay:
            frac = (target_delay - y0) / (y1 - y0) if y1 > y0 else 0.0
            thr_pct = p0 + frac * (p1 - p0)
            thr_vph = BASE_TOTAL_VPH * thr_pct / 100.0
            return {
                "delay_at_30pct_seconds": delay_30,
                "target_delay_seconds": target_delay,
                "bracket_low_pct": p0,
                "bracket_low_delay": y0,
                "bracket_high_pct": p1,
                "bracket_high_delay": y1,
                "threshold_percent_of_baseline": thr_pct,
                "threshold_vph": thr_vph,
                "load_levels_vph": {
                    "sparse_40pct": 0.40 * thr_vph,
                    "moderate_70pct": 0.70 * thr_vph,
                    "near_threshold_90pct": 0.90 * thr_vph,
                    "overload_120pct": 1.20 * thr_vph,
                },
                "load_levels_pct_of_baseline": {
                    "sparse_40pct": 0.40 * thr_pct,
                    "moderate_70pct": 0.70 * thr_pct,
                    "near_threshold_90pct": 0.90 * thr_pct,
                    "overload_120pct": 1.20 * thr_pct,
                },
            }
    raise RuntimeError("Delay never reached 1.75x of 30% level within sweep range.")


def configure_fonts() -> None:
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = ["Segoe UI", "Arial", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False


def plot_split(split_type: str, label: str, summary_rows: list[dict], thr: dict) -> None:
    configure_fonts()
    xs = [float(r["demand_percent_of_baseline"]) for r in summary_rows]
    ys = [float(r["mean_delay_seconds"]) for r in summary_rows]
    sds = [float(r["sd_delay_seconds"]) for r in summary_rows]
    dds = [float(r["mean_depart_delay_seconds"]) for r in summary_rows]
    dd_sds = [float(r["sd_depart_delay_seconds"]) for r in summary_rows]

    thr_pct = thr["threshold_percent_of_baseline"]
    thr_vph = thr["threshold_vph"]
    target_delay = thr["target_delay_seconds"]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10.5, 8.2), sharex=True, gridspec_kw={"height_ratios": [2.2, 1.1]})

    ax1.errorbar(
        xs, ys, yerr=sds, fmt="-o", color="#0f5c78", ecolor="#0f5c78",
        elinewidth=1.5, capsize=4, linewidth=2.2, markersize=6,
        label="timeLoss trung bình ± độ lệch chuẩn (10 seed)",
    )
    ax1.axhline(
        target_delay, color="#b24c28", linestyle=":", linewidth=1.4,
        label=f"Mốc 1,75 × trễ mức 30% ({target_delay:.2f} s)",
    )
    ax1.axvline(
        thr_pct, color="#c85a17", linestyle="--", linewidth=1.8,
        label=f"Ngưỡng nội suy: {thr_pct:.1f}% ({thr_vph:.0f} xe/giờ)",
    )
    ax1.plot([thr_pct], [target_delay], marker="D", markersize=8, color="#c85a17", zorder=5)
    ax1.set_ylabel("Độ trễ trung bình timeLoss (giây)", fontsize=10.5)
    ax1.set_title(
        f"Quét sức chứa đèn cố định (30/3/2 s) — {label}\n"
        f"(Mức gốc 100% = {BASE_TOTAL_VPH:.0f} xe/giờ, 70% thẳng / 15% trái / 15% phải, bước 1 s)",
        fontsize=12, fontweight="bold", pad=10,
    )
    ax1.grid(True, alpha=0.28)
    ax1.legend(loc="upper left", frameon=True, fontsize=9.5)

    ax2.errorbar(
        xs, dds, yerr=dd_sds, fmt="-s", color="#7a3e8c", ecolor="#7a3e8c",
        elinewidth=1.4, capsize=3.5, linewidth=1.8, markersize=5,
        label="departDelay trung bình ± SD (chờ vào mạng)",
    )
    ax2.axvline(thr_pct, color="#c85a17", linestyle="--", linewidth=1.4)
    ax2.set_xlabel("Lưu lượng so với mức gốc 2.000 xe/giờ (%)", fontsize=10.5)
    ax2.set_ylabel("departDelay (giây)", fontsize=10.5)
    ax2.set_xticks(xs)
    ax2.grid(True, alpha=0.28)
    ax2.legend(loc="upper left", frameon=True, fontsize=9.5)

    fig.tight_layout()
    for ext in ("png", "svg"):
        fig.savefig(OUTPUT / f"delay_vs_demand_{split_type}.{ext}", dpi=180)
    plt.close(fig)


def plot_comparison(summaries: dict[str, list[dict]], thresholds: dict[str, dict]) -> None:
    configure_fonts()
    colors = {"50_50": "#0f5c78", "70_30": "#d95f02", "85_15": "#7570b3"}
    labels = dict((s, lbl) for s, _, lbl in SPLITS)

    fig, ax = plt.subplots(figsize=(10.5, 5.8))
    for split_type, _, lbl in SPLITS:
        rows = summaries[split_type]
        xs = [float(r["demand_percent_of_baseline"]) for r in rows]
        ys = [float(r["mean_delay_seconds"]) for r in rows]
        sds = [float(r["sd_delay_seconds"]) for r in rows]
        thr = thresholds[split_type]
        ax.errorbar(
            xs, ys, yerr=sds, fmt="-o", color=colors[split_type], capsize=3.5,
            linewidth=2.0, markersize=5.5,
            label=f"{lbl} — ngưỡng {thr['threshold_percent_of_baseline']:.1f}% ({thr['threshold_vph']:.0f} xe/h)",
        )
        ax.axvline(thr["threshold_percent_of_baseline"], color=colors[split_type], linestyle="--", alpha=0.55, linewidth=1.3)

    ax.set_xlabel("Lưu lượng so với mức gốc 2.000 xe/giờ (%)", fontsize=10.5)
    ax.set_ylabel("Độ trễ trung bình timeLoss (giây)", fontsize=10.5)
    ax.set_title("So sánh đường cong độ trễ theo 3 kiểu chia hướng (đèn cố định 30/3/2 s, 10 seed)", fontsize=12, fontweight="bold")
    ax.set_xticks([round(m * 100) for m in MULTIPLIERS])
    ax.grid(True, alpha=0.28)
    ax.legend(loc="upper left", frameon=True, fontsize=9.5)
    fig.tight_layout()
    for ext in ("png", "svg"):
        fig.savefig(OUTPUT / f"delay_vs_demand_comparison.{ext}", dpi=180)
    plt.close(fig)


def main() -> int:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    routes_dir = OUTPUT / "routes"
    routes_dir.mkdir(parents=True, exist_ok=True)

    tasks: list[dict] = []
    for split_type, main_share, _ in SPLITS:
        main_pct = round(main_share * 100)
        minor_pct = 100 - main_pct
        for mult in MULTIPLIERS:
            demand_pct = round(mult * 100)
            route_path = routes_dir / f"routes_{split_type}_{demand_pct}pct.rou.xml"
            route_path.write_text(build_split_route_xml(main_share, mult), encoding="utf-8")
            for seed in SEEDS:
                tasks.append({
                    "split_type": split_type,
                    "demand_percent": demand_pct,
                    "seed": seed,
                    "route_file": str(route_path),
                    "meta": {
                        "split_type": split_type,
                        "main_share_pct": main_pct,
                        "minor_share_pct": minor_pct,
                        "base_total_vph": BASE_TOTAL_VPH,
                        "demand_percent": demand_pct,
                        "target_vph": round(BASE_TOTAL_VPH * mult, 2),
                        "seed": seed,
                    },
                })

    workers = min(8, os.cpu_count() or 1)
    chunks = [tasks[i::workers] for i in range(workers)]
    all_rows: list[dict] = []
    started = time.monotonic()

    with tempfile.TemporaryDirectory() as tmp_dir:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(run_worker_chunk, chunk, tmp_dir) for chunk in chunks if chunk]
            for fut in as_completed(futures):
                chunk_rows = fut.result()
                all_rows.extend(chunk_rows)
                print(
                    f"Completed chunk ({len(all_rows)}/{len(tasks)} runs, "
                    f"elapsed={time.monotonic() - started:.1f}s)",
                    flush=True,
                )

    split_order = {s: idx for idx, (s, _, _) in enumerate(SPLITS)}
    all_rows.sort(key=lambda r: (split_order[r["split_type"]], int(r["demand_percent"]), int(r["seed"])))
    write_csv(OUTPUT / "runs_all.csv", all_rows, RUN_FIELDS)

    summaries: dict[str, list[dict]] = {}
    all_summary_rows: list[dict] = []
    thresholds: dict[str, dict] = {}
    threshold_csv_rows: list[dict] = []

    for split_type, main_share, label in SPLITS:
        split_rows = [r for r in all_rows if r["split_type"] == split_type]
        write_csv(OUTPUT / f"runs_{split_type}.csv", split_rows, RUN_FIELDS)
        summary_rows = summarize_split(split_type, split_rows)
        summaries[split_type] = summary_rows
        all_summary_rows.extend(summary_rows)
        write_csv(OUTPUT / f"summary_{split_type}.csv", summary_rows, SUMMARY_FIELDS)

        thr = compute_threshold(summary_rows)
        thr["split_type"] = split_type
        thr["label"] = label
        thr["main_share_pct"] = round(main_share * 100)
        thr["minor_share_pct"] = 100 - round(main_share * 100)
        thresholds[split_type] = thr

        threshold_csv_rows.append({
            "split_type": split_type,
            "label": label,
            "base_total_vph": BASE_TOTAL_VPH,
            "delay_at_30pct_seconds": round(thr["delay_at_30pct_seconds"], 4),
            "target_delay_1_75x_seconds": round(thr["target_delay_seconds"], 4),
            "threshold_percent_of_baseline": round(thr["threshold_percent_of_baseline"], 4),
            "threshold_vph": round(thr["threshold_vph"], 2),
            "sparse_40pct_vph": round(thr["load_levels_vph"]["sparse_40pct"], 2),
            "moderate_70pct_vph": round(thr["load_levels_vph"]["moderate_70pct"], 2),
            "near_threshold_90pct_vph": round(thr["load_levels_vph"]["near_threshold_90pct"], 2),
            "overload_120pct_vph": round(thr["load_levels_vph"]["overload_120pct"], 2),
        })

        plot_split(split_type, label, summary_rows, thr)

    write_csv(OUTPUT / "summary_all.csv", all_summary_rows, SUMMARY_FIELDS)
    write_csv(
        OUTPUT / "thresholds.csv",
        threshold_csv_rows,
        (
            "split_type", "label", "base_total_vph", "delay_at_30pct_seconds",
            "target_delay_1_75x_seconds", "threshold_percent_of_baseline",
            "threshold_vph", "sparse_40pct_vph", "moderate_70pct_vph",
            "near_threshold_90pct_vph", "overload_120pct_vph",
        ),
    )
    plot_comparison(summaries, thresholds)

    thresholds_payload = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "network": str(SCENARIO_NET.relative_to(ROOT)).replace("\\", "/"),
        "base_total_vph": BASE_TOTAL_VPH,
        "signal_timing": f"fixed: {FIXED_GREEN}s main green, {YELLOW}s yellow, {ALL_RED}s all_red (via set_fixed_timing; network tlLogic has 8 phases with 6s protected left)",
        "step_length_seconds": STEP_LENGTH,
        "demand_end_seconds": DEMAND_END_SECONDS,
        "max_sim_time_seconds": MAX_SIM_TIME,
        "seeds": list(SEEDS),
        "threshold_rule": "Linear interpolation of the first demand level where 10-seed mean timeLoss reaches 1.75 * mean timeLoss at 30% of baseline",
        "thresholds": thresholds,
    }
    (OUTPUT / "thresholds.json").write_text(
        json.dumps(thresholds_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (OUTPUT / "experiment.json").write_text(
        json.dumps(
            {
                "created_utc": datetime.now(timezone.utc).isoformat(),
                "splits": [s for s, _, _ in SPLITS],
                "multipliers": list(MULTIPLIERS),
                "seeds": list(SEEDS),
                "base_total_vph": BASE_TOTAL_VPH,
                "turn_shares": dict(TURN_SHARES),
                "main_axis_approaches": ["bottom0A0", "top0A0"],
                "minor_axis_approaches": ["left0A0", "right0A0"],
                "arrival_process": "SUMO Poisson period=exp(rate_per_second)",
                "total_runs": len(all_rows),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Done {len(all_rows)} runs in {time.monotonic() - started:.1f}s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
