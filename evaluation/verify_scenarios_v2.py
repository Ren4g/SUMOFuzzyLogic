"""Verify the 13 locked scenarios in sumo/scenarios_v2/ (Checks 1, 2, and 3)."""

from __future__ import annotations

import collections
import csv
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.run_capacity_sweep_v2 import (  # noqa: E402
    ALL_RED,
    DEMAND_END_SECONDS,
    FIXED_GREEN,
    MAX_SIM_TIME,
    STEP_LENGTH,
    YELLOW,
    load_sumo,
    parse_simulation_outputs,
)

load_sumo()

import sumolib  # noqa: E402
import traci  # noqa: E402

from control.control_traffic_light import set_fixed_timing  # noqa: E402

MANIFEST_PATH = ROOT / "scenario_manifest.json"
SCENARIOS_DIR = ROOT / "sumo" / "scenarios_v2"
OUT_DIR = ROOT / "results" / "capacity_sweep_v2"
CHECK1_SEEDS = [101, 102, 103, 104, 105]
EVAL_SEEDS = list(range(101, 111))


def classify_flow_id(flow_id: str) -> tuple[str, str, str]:
    """Return (window_tag, approach_prefix, turn_type) from a flow id."""
    parts = flow_id.split("_")
    if len(parts) == 2:
        return ("all", parts[0], parts[1])
    if len(parts) == 3:
        return (parts[0], parts[1], parts[2])
    raise ValueError(f"Unexpected flow_id format: {flow_id}")


def check1_one_run(scenario_id: str, cfg_path: str, seed: int, tmp_dir: str) -> dict:
    """Run SUMO CLI quickly to verify vehicle counts, directional splits, and turn ratios."""
    tf = Path(tmp_dir) / f"chk1_{scenario_id}_{seed}.xml"
    subprocess.run(
        [
            sumolib.checkBinary("sumo"),
            "-c", cfg_path,
            "--tripinfo-output", str(tf),
            "--seed", str(seed),
            "--no-step-log", "true",
            "--duration-log.disable", "true",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    by_window: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    by_approach = collections.Counter()
    by_turn = collections.Counter()
    in_k11_win = 0
    in_k12_win = 0
    total = 0

    for _, el in ET.iterparse(tf, events=("end",)):
        if el.tag == "tripinfo":
            fid = el.get("id").split(".")[0]
            win, app, turn = classify_flow_id(fid)
            intended_depart = float(el.get("depart")) - float(el.get("departDelay", "0"))
            if 1200.0 <= intended_depart <= 2100.0:
                in_k11_win += 1
            if 1500.0 <= intended_depart <= 2400.0:
                in_k12_win += 1
            by_window[win][app] += 1
            by_approach[app] += 1
            by_turn[turn] += 1
            total += 1
            el.clear()
    tf.unlink(missing_ok=True)
    return {
        "scenario_id": scenario_id,
        "seed": seed,
        "total": total,
        "in_k11_win": in_k11_win,
        "in_k12_win": in_k12_win,
        "by_approach": dict(by_approach),
        "by_turn": dict(by_turn),
        "by_window": {k: dict(v) for k, v in by_window.items()},
    }


def _finalize(item: tuple[dict, Path, Path, int, float]) -> dict:
    meta, tf, sf, pending, sim_time = item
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


def run_fixed_worker(tasks: list[dict], tmp_dir: str) -> list[dict]:
    """Run fixed-time (30/3/2 s) simulations via TraCI + traci.load."""
    d = Path(tmp_dir)
    started = False
    pending_item = None
    rows: list[dict] = []
    sumo_bin = sumolib.checkBinary("sumo")
    try:
        for task in tasks:
            sid = task["scenario_id"]
            seed = task["seed"]
            tf = d / f"fx_t_{sid}_{seed}.xml"
            sf = d / f"fx_s_{sid}_{seed}.xml"
            args = [
                "-c", task["config_file"],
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
            if pending_item is not None:
                rows.append(_finalize(pending_item))
                pending_item = None

            tls_ids = traci.trafficlight.getIDList()
            set_fixed_timing(tls_ids[0], green=FIXED_GREEN, yellow=YELLOW, all_red=ALL_RED)
            traci.simulationStep(float(DEMAND_END_SECONDS))
            while (
                traci.simulation.getMinExpectedNumber() > 0
                and traci.simulation.getTime() < MAX_SIM_TIME
            ):
                traci.simulationStep()
            pending = traci.simulation.getMinExpectedNumber()
            sim_time = traci.simulation.getTime()
            pending_item = (task["meta"], tf, sf, pending, sim_time)
    finally:
        if started:
            traci.close()
    if pending_item is not None:
        rows.append(_finalize(pending_item))
    return rows


def main() -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    scenarios = manifest["scenarios"]

    print("=== CHECK 1: 5-seed vehicle generation check (seeds 101..105) ===", flush=True)
    t0 = time.monotonic()
    check1_rows = []
    with tempfile.TemporaryDirectory() as tmp:
        with ProcessPoolExecutor(max_workers=8) as pool:
            futs = [
                pool.submit(
                    check1_one_run,
                    sc["scenario_id"],
                    str(ROOT / sc["config_file"]),
                    seed,
                    tmp,
                )
                for sc in scenarios
                for seed in CHECK1_SEEDS
            ]
            raw_c1 = [fut.result() for fut in as_completed(futs)]

    for sc in scenarios:
        sid = sc["scenario_id"]
        exp_total = float(sc["expected_total_vehicles"])
        runs = sorted([r for r in raw_c1 if r["scenario_id"] == sid], key=lambda x: x["seed"])
        totals = [r["total"] for r in runs]
        pct_diffs = [100.0 * (t - exp_total) / exp_total for t in totals]
        mean_total = statistics.fmean(totals)
        mean_diff_pct = 100.0 * (mean_total - exp_total) / exp_total
        unique_counts = len(set(totals))
        all_within_5pct = all(abs(d) <= 5.0 for d in pct_diffs)
        mean_within_5pct = abs(mean_diff_pct) <= 5.0

        sum_app = collections.Counter()
        sum_turn = collections.Counter()
        sum_win: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        min_ew = min(r["by_approach"].get("l", 0) + r["by_approach"].get("r", 0) for r in runs)
        min_ns = min(r["by_approach"].get("b", 0) + r["by_approach"].get("t", 0) for r in runs)
        for r in runs:
            sum_app.update(r["by_approach"])
            sum_turn.update(r["by_turn"])
            for wk, wdict in r["by_window"].items():
                sum_win[wk].update(wdict)

        tot_5 = sum(sum_app.values())
        ns_pct = 100.0 * (sum_app["b"] + sum_app["t"]) / tot_5
        ew_pct = 100.0 * (sum_app["l"] + sum_app["r"]) / tot_5
        s_pct = 100.0 * sum_turn["thang"] / tot_5
        l_pct = 100.0 * sum_turn["trai"] / tot_5
        r_pct = 100.0 * sum_turn["phai"] / tot_5

        extra_win_info = ""
        if sc["generation_params"]["pattern"] == "reversal":
            h1_tot = sum(sum_win["h1"].values())
            h2_tot = sum(sum_win["h2"].values())
            h1_ns = 100.0 * (sum_win["h1"]["b"] + sum_win["h1"]["t"]) / h1_tot
            h2_ns = 100.0 * (sum_win["h2"]["b"] + sum_win["h2"]["t"]) / h2_tot
            extra_win_info = f"h1_NS={h1_ns:.1f}% h2_NS={h2_ns:.1f}%"
        elif sc["generation_params"]["pattern"] == "spike":
            spk_edge = "b" if "b" in [k for k in sum_win["spk"]] else "l"
            spk_cnt = sum_win["spk"][spk_edge]
            win_cfg = sc["generation_params"]["windows"][1]
            exp_spk_5 = 5 * win_cfg["approach_vph"][
                "bottom0A0" if spk_edge == "b" else "left0A0"
            ] * (900.0 / 3600.0)
            win_key = "in_k11_win" if sid == "K11" else "in_k12_win"
            tot_win_5 = sum(r[win_key] for r in runs)
            exp_win_5 = 5 * win_cfg["total_vph"] * (900.0 / 3600.0)
            extra_win_info = (
                f"spk_{spk_edge}_5={spk_cnt}(exp={exp_spk_5:.1f}) "
                f"win_tot_5={tot_win_5}(exp={exp_win_5:.1f}, "
                f"{100.0 * (tot_win_5 - exp_win_5) / exp_win_5:+.2f}%)"
            )

        check1_rows.append({
            "scenario_id": sid,
            "role": sc["role"],
            "expected_total": round(exp_total, 2),
            "counts_5seeds": str(totals),
            "unique_counts": unique_counts,
            "min_diff_pct": round(min(pct_diffs), 2),
            "max_diff_pct": round(max(pct_diffs), 2),
            "all_seeds_within_5pct": all_within_5pct,
            "mean_5seeds": round(mean_total, 2),
            "mean_diff_pct": round(mean_diff_pct, 2),
            "mean_within_5pct": mean_within_5pct,
            "ns_pct": round(ns_pct, 2),
            "ew_pct": round(ew_pct, 2),
            "straight_pct": round(s_pct, 2),
            "left_pct": round(l_pct, 2),
            "right_pct": round(r_pct, 2),
            "min_ns_any_seed": min_ns,
            "min_ew_any_seed": min_ew,
            "window_check": extra_win_info,
        })
        print(
            f"  {sid} ({sc['role']:6s}): exp={exp_total:7.1f} counts={totals} "
            f"mean_diff={mean_diff_pct:+.2f}% seed_diff=[{min(pct_diffs):+.2f}%,{max(pct_diffs):+.2f}%] "
            f"NS/EW={ns_pct:.1f}/{ew_pct:.1f} S/L/R={s_pct:.1f}/{l_pct:.1f}/{r_pct:.1f} "
            f"minEW={min_ew} {extra_win_info}",
            flush=True,
        )

    with (OUT_DIR / "check1_generation_5seeds.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(check1_rows[0].keys()))
        w.writeheader()
        w.writerows(check1_rows)
    print(f"Check 1 finished in {time.monotonic()-t0:.1f}s\n", flush=True)

    print("=== CHECK 2 & 3: Fixed-time (30/3/2 s) across eval seeds 101..110 ===", flush=True)
    t1 = time.monotonic()
    tasks = []
    for sc in scenarios:
        for seed in EVAL_SEEDS:
            tasks.append({
                "scenario_id": sc["scenario_id"],
                "seed": seed,
                "config_file": str(ROOT / sc["config_file"]),
                "meta": {
                    "scenario_id": sc["scenario_id"],
                    "role": sc["role"],
                    "split_type": sc["split_type"],
                    "load_level": sc["load_level"],
                    "expected_total_vehicles": sc["expected_total_vehicles"],
                    "seed": seed,
                },
            })

    workers = min(8, os.cpu_count() or 1)
    chunks = [tasks[i::workers] for i in range(workers)]
    fx_rows = []
    with tempfile.TemporaryDirectory() as tmp:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(run_fixed_worker, ch, tmp) for ch in chunks if ch]
            for fut in as_completed(futs):
                fx_rows.extend(fut.result())
                print(f"  Fixed eval progress: {len(fx_rows)}/{len(tasks)} ({time.monotonic()-t1:.1f}s)", flush=True)

    order = {sc["scenario_id"]: idx for idx, sc in enumerate(scenarios)}
    fx_rows.sort(key=lambda r: (order[r["scenario_id"]], int(r["seed"])))

    fields_runs = list(fx_rows[0].keys())
    with (OUT_DIR / "fixed_baseline_runs_101_110.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields_runs)
        w.writeheader()
        w.writerows(fx_rows)

    seed101_rows = [r for r in fx_rows if int(r["seed"]) == 101]
    with (OUT_DIR / "fixed_baseline_seed101.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields_runs)
        w.writeheader()
        w.writerows(seed101_rows)

    print("\n--- Seed 101 Fixed-Time Results (Check 2) ---")
    for r in seed101_rows:
        print(
            f"  {r['scenario_id']} [{r['role']:6s}] {r['split_type']:18s} {r['load_level']:22s} | "
            f"n={r['loaded_vehicles']:4d} timeLoss={r['mean_delay_seconds']:6.2f}s "
            f"depDelay={r['mean_depart_delay_seconds']:5.2f}s maxWait={r['max_vehicle_waiting_seconds']:5.1f}s "
            f"unins_end={r['uninserted_at_end']} w3600={r['waiting_to_insert_at_3600']:2d} "
            f"maxWIns={r['max_waiting_to_insert']:2d} sim_t={r['sim_time_seconds']:.0f}s"
        )

    summary_rows = []
    print("\n--- 10-Seed (101..110) Fixed-Time Reference (Check 3) ---")
    for sc in scenarios:
        sid = sc["scenario_id"]
        grp = [r for r in fx_rows if r["scenario_id"] == sid]
        tl = statistics.fmean(r["mean_delay_seconds"] for r in grp)
        sd_tl = statistics.stdev(r["mean_delay_seconds"] for r in grp)
        dd = statistics.fmean(r["mean_depart_delay_seconds"] for r in grp)
        mw = max(r["max_vehicle_waiting_seconds"] for r in grp)
        mw_mean = statistics.fmean(r["max_vehicle_waiting_seconds"] for r in grp)
        n_mean = statistics.fmean(r["loaded_vehicles"] for r in grp)
        st_mean = statistics.fmean(r["sim_time_seconds"] for r in grp)
        st_max = max(r["sim_time_seconds"] for r in grp)
        unins_max = max(r["uninserted_at_end"] for r in grp)
        wmax = max(r["max_waiting_to_insert"] for r in grp)
        srow = {
            "scenario_id": sid,
            "role": sc["role"],
            "split_type": sc["split_type"],
            "load_level": sc["load_level"],
            "expected_total_vehicles": sc["expected_total_vehicles"],
            "mean_loaded_vehicles": round(n_mean, 2),
            "mean_delay_seconds": round(tl, 4),
            "sd_delay_seconds": round(sd_tl, 4),
            "mean_depart_delay_seconds": round(dd, 4),
            "mean_max_vehicle_waiting_seconds": round(mw_mean, 2),
            "max_vehicle_waiting_seconds": round(mw, 2),
            "max_uninserted_at_end": unins_max,
            "max_waiting_to_insert": wmax,
            "mean_sim_time_seconds": round(st_mean, 2),
            "max_sim_time_seconds": round(st_max, 2),
        }
        summary_rows.append(srow)
        print(
            f"  {sid} [{sc['role']:6s}]: n={n_mean:6.1f} (exp={sc['expected_total_vehicles']:6.1f}) "
            f"timeLoss={tl:6.2f}±{sd_tl:4.2f}s depDelay={dd:5.2f}s maxWait={mw:5.1f}s "
            f"maxWIns={wmax:2d} sim_t={st_mean:6.1f}s"
        )

    with (OUT_DIR / "fixed_baseline_summary_101_110.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
        w.writeheader()
        w.writerows(summary_rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
