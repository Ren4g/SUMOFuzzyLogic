"""Generate the 13 locked scenarios (K01-K13) in sumo/scenarios_v2/ and scenario_manifest.json."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.run_capacity_sweep_v2 import (  # noqa: E402
    APPROACH_TOPOLOGY,
    BASE_TOTAL_VPH,
    DEMAND_END_SECONDS,
    MAX_SIM_TIME,
    STEP_LENGTH,
    TURN_SHARES,
)

SOURCE_NET = ROOT / "sumo" / "4huong3lan" / "intersection2.net.xml"
THRESHOLDS_PATH = ROOT / "results" / "capacity_sweep_v2" / "thresholds.json"
THRESHOLDS_CSV_PATH = ROOT / "results" / "capacity_sweep_v2" / "thresholds.csv"
SCENARIOS_DIR = ROOT / "sumo" / "scenarios_v2"
MANIFEST_PATH = ROOT / "scenario_manifest.json"

TUNING_SEEDS = [1, 2, 3]
EVAL_SEEDS = list(range(101, 111))

LOAD_MULTIPLIERS = {
    "sparse": 0.40,
    "moderate": 0.70,
    "near_threshold": 1.00,
    "overload": 1.20,
}

LOAD_LABELS_VI = {
    "sparse": "Thưa (40% ngưỡng)",
    "moderate": "Vừa (70% ngưỡng)",
    "near_threshold": "Sát ngưỡng (100% ngưỡng)",
    "overload": "Quá tải (120% ngưỡng)",
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def emit_flows(
    lines: list[str],
    *,
    tag: str,
    begin: int,
    end: int,
    approach_rates_vph: dict[str, float],
) -> None:
    """Append 12 Poisson <flow> elements (4 approaches x 3 movements) for a time window."""
    for prefix, from_edge, to_s, to_l, to_r, _ in APPROACH_TOPOLOGY:
        approach_vph = approach_rates_vph[from_edge]
        targets = {"thang": to_s, "trai": to_l, "phai": to_r}
        for turn_name, turn_share in TURN_SHARES:
            rate_per_sec = (approach_vph * turn_share) / 3600.0
            flow_id = f"{tag}_{prefix}_{turn_name}" if tag else f"{prefix}_{turn_name}"
            lines.append(
                f'  <flow id="{flow_id}" type="car" '
                f'from="{from_edge}" to="{targets[turn_name]}" '
                f'begin="{begin}" end="{end}" departLane="best" '
                f'period="exp({rate_per_sec:.12f})"/>'
            )


def emit_approach_flows(
    lines: list[str],
    *,
    tag: str,
    begin: int,
    end: int,
    from_edge: str,
    approach_vph: float,
) -> None:
    """Append 3 Poisson <flow> elements for a single approach and window."""
    topo = next(item for item in APPROACH_TOPOLOGY if item[1] == from_edge)
    prefix, _, to_s, to_l, to_r, _ = topo
    targets = {"thang": to_s, "trai": to_l, "phai": to_r}
    for turn_name, turn_share in TURN_SHARES:
        rate_per_sec = (approach_vph * turn_share) / 3600.0
        flow_id = f"{tag}_{prefix}_{turn_name}" if tag else f"{prefix}_{turn_name}"
        lines.append(
            f'  <flow id="{flow_id}" type="car" '
            f'from="{from_edge}" to="{targets[turn_name]}" '
            f'begin="{begin}" end="{end}" departLane="best" '
            f'period="exp({rate_per_sec:.12f})"/>'
        )


def uniform_split_rates(total_vph: float, ns_share: float) -> dict[str, float]:
    ew_share = 1.0 - ns_share
    return {
        "bottom0A0": total_vph * ns_share / 2.0,
        "top0A0": total_vph * ns_share / 2.0,
        "left0A0": total_vph * ew_share / 2.0,
        "right0A0": total_vph * ew_share / 2.0,
    }


def build_sumocfg(route_filename: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<configuration>\n"
        "  <input>\n"
        '    <net-file value="intersection2.net.xml"/>\n'
        f'    <route-files value="{route_filename}"/>\n'
        "  </input>\n"
        "  <time>\n"
        '    <begin value="0"/>\n'
        f'    <end value="{MAX_SIM_TIME}"/>\n'
        f'    <step-length value="{STEP_LENGTH}"/>\n'
        "  </time>\n"
        "</configuration>\n"
    )


def build_scenario_specs(thresholds: dict[str, dict]) -> list[dict]:
    t50 = float(thresholds["50_50"]["threshold_vph"])
    t70 = float(thresholds["70_30"]["threshold_vph"])
    t85 = float(thresholds["85_15"]["threshold_vph"])

    specs = [
        {"id": "K01", "slug": "K01_canbang_50_50_thua", "role": "train", "pattern": "steady", "split_type": "50_50", "ns_share": 0.50, "load_key": "sparse", "threshold_vph": t50},
        {"id": "K02", "slug": "K02_canbang_50_50_vua", "role": "test", "pattern": "steady", "split_type": "50_50", "ns_share": 0.50, "load_key": "moderate", "threshold_vph": t50},
        {"id": "K03", "slug": "K03_canbang_50_50_satnguong", "role": "train", "pattern": "steady", "split_type": "50_50", "ns_share": 0.50, "load_key": "near_threshold", "threshold_vph": t50},
        {"id": "K04", "slug": "K04_lechvua_70_30_thua", "role": "test", "pattern": "steady", "split_type": "70_30", "ns_share": 0.70, "load_key": "sparse", "threshold_vph": t70},
        {"id": "K05", "slug": "K05_lechvua_70_30_vua", "role": "train", "pattern": "steady", "split_type": "70_30", "ns_share": 0.70, "load_key": "moderate", "threshold_vph": t70},
        {"id": "K06", "slug": "K06_lechvua_70_30_satnguong", "role": "test", "pattern": "steady", "split_type": "70_30", "ns_share": 0.70, "load_key": "near_threshold", "threshold_vph": t70},
        {"id": "K07", "slug": "K07_lechmanh_85_15_satnguong", "role": "train", "pattern": "steady", "split_type": "85_15", "ns_share": 0.85, "load_key": "near_threshold", "threshold_vph": t85},
        {"id": "K08", "slug": "K08_lechmanh_85_15_vua", "role": "test", "pattern": "steady", "split_type": "85_15", "ns_share": 0.85, "load_key": "moderate", "threshold_vph": t85},
        {"id": "K09", "slug": "K09_daochieu_70_30_vua", "role": "train", "pattern": "reversal", "split_type": "70_30_to_30_70", "ns_share_h1": 0.70, "ns_share_h2": 0.30, "load_key": "moderate", "threshold_vph": t70},
        {"id": "K10", "slug": "K10_daochieu_85_15_satnguong", "role": "test", "pattern": "reversal", "split_type": "85_15_to_15_85", "ns_share_h1": 0.85, "ns_share_h2": 0.15, "load_key": "near_threshold", "threshold_vph": t85},
        {"id": "K11", "slug": "K11_dotbien_trucchinh_70_30_vua", "role": "train", "pattern": "spike", "split_type": "70_30_spike_main", "ns_share": 0.70, "load_key": "moderate", "threshold_vph": t70, "spike_edge": "bottom0A0", "spike_begin": 1200, "spike_end": 2100, "spike_window_share_of_threshold": 0.95},
        {"id": "K12", "slug": "K12_dotbien_trucphu_70_30_vua", "role": "test", "pattern": "spike", "split_type": "70_30_spike_minor", "ns_share": 0.70, "load_key": "moderate", "threshold_vph": t70, "spike_edge": "left0A0", "spike_begin": 1500, "spike_end": 2400, "spike_window_share_of_threshold": 0.95},
        {"id": "K13", "slug": "K13_lechvua_70_30_quatai", "role": "stress", "pattern": "steady", "split_type": "70_30", "ns_share": 0.70, "load_key": "overload", "threshold_vph": t70},
    ]
    return specs


def render_scenario(spec: dict) -> tuple[str, dict]:
    sid = spec["id"]
    pattern = spec["pattern"]
    thr_vph = spec["threshold_vph"]
    load_key = spec["load_key"]
    load_mult = LOAD_MULTIPLIERS[load_key]

    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        "<routes>",
        f'  <!-- {spec["slug"]} | role={spec["role"]} | pattern={pattern} | split={spec["split_type"]} | load={LOAD_LABELS_VI[load_key]} -->',
        '  <vType id="car" length="5" accel="2.6" decel="4.5" maxSpeed="13.89"/>',
    ]

    if pattern == "steady":
        total_vph = thr_vph * load_mult
        rates = uniform_split_rates(total_vph, spec["ns_share"])
        emit_flows(lines, tag="", begin=0, end=DEMAND_END_SECONDS, approach_rates_vph=rates)
        expected_total = total_vph
        windows = [{"begin": 0, "end": DEMAND_END_SECONDS, "total_vph": total_vph, "approach_vph": rates}]
    elif pattern == "reversal":
        total_vph = thr_vph * load_mult
        r1 = uniform_split_rates(total_vph, spec["ns_share_h1"])
        r2 = uniform_split_rates(total_vph, spec["ns_share_h2"])
        lines.append("  <!-- Nửa đầu 0-1800s -->")
        emit_flows(lines, tag="h1", begin=0, end=1800, approach_rates_vph=r1)
        lines.append("  <!-- Nửa sau 1800-3600s (đảo chiều) -->")
        emit_flows(lines, tag="h2", begin=1800, end=DEMAND_END_SECONDS, approach_rates_vph=r2)
        expected_total = total_vph
        windows = [
            {"begin": 0, "end": 1800, "total_vph": total_vph, "approach_vph": r1},
            {"begin": 1800, "end": DEMAND_END_SECONDS, "total_vph": total_vph, "approach_vph": r2},
        ]
    elif pattern == "spike":
        bg_total_vph = thr_vph * load_mult
        win_total_vph = thr_vph * spec["spike_window_share_of_threshold"]
        extra_vph = win_total_vph - bg_total_vph
        bg_rates = uniform_split_rates(bg_total_vph, spec["ns_share"])
        spike_edge = spec["spike_edge"]
        b, e = spec["spike_begin"], spec["spike_end"]
        win_rates = dict(bg_rates)
        win_rates[spike_edge] = bg_rates[spike_edge] + extra_vph

        for _, edge, _, _, _, _ in APPROACH_TOPOLOGY:
            if edge != spike_edge:
                emit_approach_flows(lines, tag="bg", begin=0, end=DEMAND_END_SECONDS, from_edge=edge, approach_vph=bg_rates[edge])
        lines.append(f"  <!-- Đột biến hướng {spike_edge} trong cửa sổ [{b}s, {e}s] -->")
        emit_approach_flows(lines, tag="w1", begin=0, end=b, from_edge=spike_edge, approach_vph=bg_rates[spike_edge])
        emit_approach_flows(lines, tag="spk", begin=b, end=e, from_edge=spike_edge, approach_vph=win_rates[spike_edge])
        emit_approach_flows(lines, tag="w3", begin=e, end=DEMAND_END_SECONDS, from_edge=spike_edge, approach_vph=bg_rates[spike_edge])

        duration_frac = (e - b) / float(DEMAND_END_SECONDS)
        expected_total = bg_total_vph * (1.0 - duration_frac) + win_total_vph * duration_frac
        windows = [
            {"begin": 0, "end": b, "total_vph": bg_total_vph, "approach_vph": bg_rates},
            {"begin": b, "end": e, "total_vph": win_total_vph, "approach_vph": win_rates},
            {"begin": e, "end": DEMAND_END_SECONDS, "total_vph": bg_total_vph, "approach_vph": bg_rates},
        ]
    else:
        raise ValueError(f"Unknown pattern: {pattern}")

    lines.append("</routes>")
    xml_text = "\n".join(lines) + "\n"

    generation_params = {
        "pattern": pattern,
        "load_key": load_key,
        "load_label": LOAD_LABELS_VI[load_key],
        "load_multiplier_of_threshold": load_mult,
        "threshold_vph_used": thr_vph,
        "expected_total_vehicles_3600s": expected_total,
        "turn_shares": dict(TURN_SHARES),
        "arrival_process": "Poisson period=exp(rate_per_second)",
        "demand_begin_seconds": 0,
        "demand_end_seconds": DEMAND_END_SECONDS,
        "windows": windows,
    }
    return xml_text, generation_params


def sync_thresholds_near_level(thresholds_payload: dict) -> None:
    """Record the Step A update of Sát ngưỡng from 90% to 100% in thresholds.json and thresholds.csv."""
    thresholds = thresholds_payload["thresholds"]
    csv_rows = []
    for split_type, thr in thresholds.items():
        thr_vph = float(thr["threshold_vph"])
        thr_pct = float(thr["threshold_percent_of_baseline"])
        thr["load_levels_vph"] = {
            "sparse_40pct": 0.40 * thr_vph,
            "moderate_70pct": 0.70 * thr_vph,
            "near_threshold_100pct": 1.00 * thr_vph,
            "overload_120pct": 1.20 * thr_vph,
        }
        thr["load_levels_pct_of_baseline"] = {
            "sparse_40pct": 0.40 * thr_pct,
            "moderate_70pct": 0.70 * thr_pct,
            "near_threshold_100pct": 1.00 * thr_pct,
            "overload_120pct": 1.20 * thr_pct,
        }
        csv_rows.append({
            "split_type": split_type,
            "label": thr["label"],
            "base_total_vph": thresholds_payload["base_total_vph"],
            "delay_at_30pct_seconds": round(float(thr["delay_at_30pct_seconds"]), 4),
            "target_delay_1_75x_seconds": round(float(thr["target_delay_seconds"]), 4),
            "threshold_percent_of_baseline": round(thr_pct, 4),
            "threshold_vph": round(thr_vph, 2),
            "sparse_40pct_vph": round(0.40 * thr_vph, 2),
            "moderate_70pct_vph": round(0.70 * thr_vph, 2),
            "near_threshold_100pct_vph": round(1.00 * thr_vph, 2),
            "overload_120pct_vph": round(1.20 * thr_vph, 2),
        })
    thresholds_payload["near_threshold_update"] = (
        "Raised Sát ngưỡng from 90% to 100% of each split's threshold (Step A) "
        "because 90% was too easy for fixed timing (<1.3x sparse delay on 50/50 and 70/30)."
    )
    THRESHOLDS_PATH.write_text(
        json.dumps(thresholds_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with THRESHOLDS_CSV_PATH.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(csv_rows[0].keys()))
        writer.writeheader()
        writer.writerows(csv_rows)


def main() -> int:
    thresholds_payload = json.loads(THRESHOLDS_PATH.read_text(encoding="utf-8"))
    sync_thresholds_near_level(thresholds_payload)
    thresholds = thresholds_payload["thresholds"]

    SCENARIOS_DIR.mkdir(parents=True, exist_ok=True)
    # Remove any old KXX.rou.xml / KXX.sumocfg files before writing renamed files.
    for old_file in list(SCENARIOS_DIR.glob("K*.rou.xml")) + list(SCENARIOS_DIR.glob("K*.sumocfg")):
        old_file.unlink()

    dest_net = SCENARIOS_DIR / "intersection2.net.xml"
    shutil.copy2(SOURCE_NET, dest_net)

    specs = build_scenario_specs(thresholds)
    manifest_scenarios = []

    for spec in specs:
        sid = spec["id"]
        slug = spec["slug"]
        route_filename = f"{slug}.rou.xml"
        cfg_filename = f"{slug}.sumocfg"
        route_path = SCENARIOS_DIR / route_filename
        cfg_path = SCENARIOS_DIR / cfg_filename

        xml_text, gen_params = render_scenario(spec)
        route_path.write_text(xml_text, encoding="utf-8")
        cfg_path.write_text(build_sumocfg(route_filename), encoding="utf-8")

        manifest_scenarios.append({
            "scenario_id": sid,
            "scenario_name": slug,
            "role": spec["role"],
            "split_type": spec["split_type"],
            "load_level": gen_params["load_label"],
            "threshold_vph_used": round(spec["threshold_vph"], 4),
            "expected_total_vehicles": round(gen_params["expected_total_vehicles_3600s"], 2),
            "route_file": str(route_path.relative_to(ROOT)).replace("\\", "/"),
            "config_file": str(cfg_path.relative_to(ROOT)).replace("\\", "/"),
            "route_sha256": sha256_file(route_path),
            "config_sha256": sha256_file(cfg_path),
            "generation_params": gen_params,
            "seeds": {
                "tuning": TUNING_SEEDS if spec["role"] == "train" else [],
                "evaluation": EVAL_SEEDS,
            },
        })

    manifest = {
        "schema_version": "2.1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "locked": True,
        "load_level_revision": (
            "Step A: Sát ngưỡng raised from 90% to 100% of each split's threshold "
            "(mức 90% quá dễ với đèn cố định, nâng lên 100% trước khi chạy bất kỳ bộ điều khiển nào); "
            "KXX files renamed to descriptive names."
        ),
        "network": {
            "source": str(SOURCE_NET.relative_to(ROOT)).replace("\\", "/"),
            "scenario_copy": str(dest_net.relative_to(ROOT)).replace("\\", "/"),
            "sha256": sha256_file(dest_net),
        },
        "simulation": {
            "step_length_seconds": STEP_LENGTH,
            "demand_end_seconds": DEMAND_END_SECONDS,
            "max_sim_time_seconds": MAX_SIM_TIME,
            "fixed_signal_timing": "30s main green, 3s yellow, 2s all_red via set_fixed_timing",
        },
        "seed_policy": {
            "tuning_seeds": TUNING_SEEDS,
            "evaluation_seeds": EVAL_SEEDS,
            "disjoint_verified": set(TUNING_SEEDS).isdisjoint(EVAL_SEEDS),
            "note": "Tuning/design selection uses TRAIN scenarios only (seeds 1..3). TEST scenarios run once at final evaluation (seeds 101..110). STRESS (K13) reported separately.",
        },
        "thresholds_reference": {
            "source_file": str(THRESHOLDS_PATH.relative_to(ROOT)).replace("\\", "/"),
            "base_total_vph": BASE_TOTAL_VPH,
            "rule": thresholds_payload["threshold_rule"],
            "values_vph": {
                k: round(v["threshold_vph"], 4) for k, v in thresholds.items()
            },
        },
        "scenarios": manifest_scenarios,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated {len(manifest_scenarios)} scenarios in {SCENARIOS_DIR}")
    print(f"Manifest written to {MANIFEST_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
