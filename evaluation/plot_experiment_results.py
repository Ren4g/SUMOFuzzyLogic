import argparse
from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

STRATEGY_ORDER = ["fixed", "proportional", "fuzzy_v1", "fuzzy_v2", "fuzzy_v3"]
STRATEGY_COLORS = {
    "fixed": "#B0B7C3",
    "proportional": "#8A94A6",
    "fuzzy_v1": "#6BAED6",
    "fuzzy_v2": "#2171B5",
    "fuzzy_v3": "#D95F02",
}


def format_scenario_label(raw: str) -> str:
    name = raw.split("/")[-1]
    parts = name.split("_")
    code = parts[0]
    ratio = next((p for p in parts if p.isdigit()), "")
    idx = parts.index(ratio) if ratio in parts else -1
    if idx != -1 and idx + 1 < len(parts):
        return f"{code}\n({parts[idx]}/{parts[idx + 1]})"
    return code


def style_axes(ax: plt.Axes) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.35, zorder=0)
    ax.set_axisbelow(True)


def plot_grouped_metric(
    df: pd.DataFrame,
    metric: str,
    ylabel: str,
    title: str,
    output_path: Path,
    dpi: int = 300,
) -> None:
    scenarios = sorted(df["scenario"].unique())
    strategies = [s for s in STRATEGY_ORDER if s in df["strategy"].unique()]

    grouped = (
        df.groupby(["scenario", "strategy"])[metric]
        .agg(["mean", "std"])
        .unstack("strategy")
    )

    x = np.arange(len(scenarios))
    n_strat = len(strategies)
    width = 0.78 / max(n_strat, 1)

    fig, ax = plt.subplots(figsize=(10.8, 4.8))
    style_axes(ax)

    max_top = 0.0
    for i, strat in enumerate(strategies):
        means = grouped["mean"][strat].reindex(scenarios).to_numpy()
        stds = grouped["std"][strat].reindex(scenarios).fillna(0.0).to_numpy()
        offset = (i - (n_strat - 1) / 2.0) * width

        bars = ax.bar(
            x + offset,
            means,
            width=width * 0.92,
            yerr=stds,
            capsize=2.5,
            error_kw={"elinewidth": 0.9, "ecolor": "#333333"},
            label=strat,
            color=STRATEGY_COLORS.get(strat, "#555555"),
            zorder=3,
        )

        for idx_b, m in enumerate(means):
            if np.isfinite(m):
                err = stds[idx_b] if np.isfinite(stds[idx_b]) else 0.0
                max_top = max(max_top, m + err)

        if strat in ("fuzzy_v2", "fuzzy_v3"):
            for idx_b, (bar, m) in enumerate(zip(bars, means)):
                if np.isfinite(m):
                    err = stds[idx_b] if np.isfinite(stds[idx_b]) else 0.0
                    ax.text(
                        bar.get_x() + bar.get_width() / 2.0,
                        m + err + max_top * 0.015,
                        f"{m:.1f}",
                        ha="center",
                        va="bottom",
                        fontsize=7.5,
                        fontweight="bold" if strat == "fuzzy_v3" else "normal",
                        color="#222222",
                    )

    if max_top > 0:
        ax.set_ylim(0, max_top * 1.13)

    ax.set_xticks(x)
    ax.set_xticklabels([format_scenario_label(s) for s in scenarios], fontsize=9.5)
    ax.set_ylabel(ylabel, fontsize=10)
    ax.set_title(title, fontsize=11.5, fontweight="bold", pad=24)
    ax.legend(frameon=False, ncol=n_strat, loc="upper center", bbox_to_anchor=(0.5, 1.11))

    plt.tight_layout()
    fig.savefig(output_path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)


def plot_v3_vs_v2_metric_reduction(
    df: pd.DataFrame,
    metric: str,
    output_path: Path,
    dpi: int = 300,
) -> None:
    if not {"fuzzy_v2", "fuzzy_v3"}.issubset(set(df["strategy"].unique())):
        return

    scenarios = sorted(df["scenario"].unique())
    piv = (
        df[df["strategy"].isin(["fuzzy_v2", "fuzzy_v3"])]
        .pivot_table(index="scenario", columns="strategy", values=metric, aggfunc="mean")
        .reindex(scenarios)
    )
    pct_reduction = ((piv["fuzzy_v2"] - piv["fuzzy_v3"]) / piv["fuzzy_v2"]) * 100.0

    fig, ax = plt.subplots(figsize=(9.2, 4.2))
    style_axes(ax)

    colors = ["#2B8CBE" if val >= 0 else "#D95F02" for val in pct_reduction]
    bars = ax.bar(
        np.arange(len(scenarios)),
        pct_reduction.to_numpy(),
        width=0.52,
        color=colors,
        zorder=3,
    )
    ax.axhline(0, color="#444444", linewidth=1.0, zorder=4)

    vmin = float(pct_reduction.min())
    vmax = float(pct_reduction.max())
    span = max(vmax - min(vmin, 0.0), 10.0)
    pad_offset = span * 0.025

    for bar, val in zip(bars, pct_reduction):
        va = "bottom" if val >= 0 else "top"
        offset = pad_offset if val >= 0 else -pad_offset
        ax.text(
            bar.get_x() + bar.get_width() / 2.0,
            val + offset,
            f"{val:+.1f}%",
            ha="center",
            va=va,
            fontsize=9,
            fontweight="bold",
        )

    ax.set_xticks(np.arange(len(scenarios)))
    ax.set_xticklabels([format_scenario_label(s) for s in scenarios], fontsize=9.5)
    ax.set_ylabel(f"{metric} reduction (%)", fontsize=10)
    ax.set_title(
        f"Relative {metric} reduction: fuzzy_v3 vs fuzzy_v2",
        fontsize=11,
        fontweight="bold",
        pad=12,
    )

    ymin = min(vmin - span * 0.14, -5.0)
    ymax = max(vmax + span * 0.14, 10.0)
    ax.set_ylim(ymin, ymax)

    plt.tight_layout()
    fig.savefig(output_path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate comparison charts from runs.csv")
    parser.add_argument("--input-dir", type=Path, required=True, help="Directory containing runs.csv")
    parser.add_argument("--output-dir", type=Path, default=None, help="Output directory (default: <input-dir>/charts)")
    parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()

    runs_path = args.input_dir / "runs.csv"
    if not runs_path.exists():
        raise FileNotFoundError(f"File not found: {runs_path}")

    out_dir = args.output_dir or (args.input_dir / "charts")
    out_dir.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(runs_path)
    df = df[df["status"] == "completed"].copy()

    # 1. Grouped bar charts comparing all 5 strategies (mean ± std)
    grouped_specs = [
        ("avg_delay_time_loss", "avg_delay_time_loss (s)"),
        ("avg_waiting_time", "avg_waiting_time (s)"),
        ("max_vehicle_waiting_time", "max_vehicle_waiting_time (s)"),
        ("max_direction_queue", "max_direction_queue (vehicles)"),
        ("mean_green_duration", "mean_green_duration (s)"),
    ]
    for idx, (metric, ylabel) in enumerate(grouped_specs, start=1):
        plot_grouped_metric(
            df,
            metric=metric,
            ylabel=ylabel,
            title=f"{metric} across strategies (mean ± std)",
            output_path=out_dir / f"0{idx}_{metric}.png",
            dpi=args.dpi,
        )

    # 2. Relative % reduction charts comparing fuzzy_v3 vs fuzzy_v2
    reduction_metrics = [
        "avg_delay_time_loss",
        "avg_waiting_time",
        "max_vehicle_waiting_time",
        "max_direction_queue",
    ]
    for idx, metric in enumerate(reduction_metrics, start=len(grouped_specs) + 1):
        plot_v3_vs_v2_metric_reduction(
            df,
            metric=metric,
            output_path=out_dir / f"0{idx}_v3_vs_v2_{metric}_pct.png",
            dpi=args.dpi,
        )

    print(f"Saved {len(grouped_specs) + len(reduction_metrics)} charts to: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())