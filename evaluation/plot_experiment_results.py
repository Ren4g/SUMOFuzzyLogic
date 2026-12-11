import argparse
from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

STRATEGY_ORDER = [
    "fixed",
    "proportional",
    "fuzzy_v1",
    "fuzzy_v2",
    "fuzzy_v3",
    "fuzzy_v3_ga",
]
STRATEGY_COLORS = {
    "fixed": "#B0B7C3",
    "proportional": "#8A94A6",
    "fuzzy_v1": "#6BAED6",
    "fuzzy_v2": "#2171B5",
    "fuzzy_v3": "#D95F02",
    "fuzzy_v3_ga": "#1B9E77",
}

CORE_METRICS = [
    ("avg_delay_time_loss", "avg_delay_time_loss (s)"),
    ("avg_waiting_time", "avg_waiting_time (s)"),
    ("max_vehicle_waiting_time", "max_vehicle_waiting_time (s)"),
    ("max_direction_queue", "max_direction_queue (vehicles)"),
]


def get_ordered_strategies(unique_strats: set[str]) -> list[str]:
    ordered = [s for s in STRATEGY_ORDER if s in unique_strats]
    extras = sorted(unique_strats - set(STRATEGY_ORDER))
    return ordered + extras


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


def draw_grouped_subplot(
    ax: plt.Axes,
    df: pd.DataFrame,
    metric: str,
    ylabel: str,
    subplot_title: str,
) -> list[tuple]:
    scenarios = sorted(df["scenario"].unique())
    strategies = get_ordered_strategies(set(df["strategy"].unique()))
    grouped = (
        df.groupby(["scenario", "strategy"])[metric]
        .agg(["mean", "std"])
        .unstack("strategy")
    )

    x = np.arange(len(scenarios))
    n_strat = len(strategies)
    width = 0.80 / max(n_strat, 1)

    max_top = 0.0
    handles_labels: list[tuple] = []
    highlight_strat = "fuzzy_v3_ga" if "fuzzy_v3_ga" in strategies else "fuzzy_v3"

    for i, strat in enumerate(strategies):
        means = grouped["mean"][strat].reindex(scenarios).to_numpy()
        stds = grouped["std"][strat].reindex(scenarios).fillna(0.0).to_numpy()
        offset = (i - (n_strat - 1) / 2.0) * width

        bars = ax.bar(
            x + offset,
            means,
            width=width * 0.92,
            yerr=stds,
            capsize=1.8,
            error_kw={"elinewidth": 0.8, "ecolor": "#333333"},
            label=strat,
            color=STRATEGY_COLORS.get(strat, "#555555"),
            zorder=3,
        )
        handles_labels.append((bars[0], strat))

        for idx_b, m in enumerate(means):
            if np.isfinite(m):
                err = stds[idx_b] if np.isfinite(stds[idx_b]) else 0.0
                max_top = max(max_top, m + err)

        if strat == highlight_strat:
            for idx_b, (bar, m) in enumerate(zip(bars, means)):
                if np.isfinite(m):
                    err = stds[idx_b] if np.isfinite(stds[idx_b]) else 0.0
                    ax.text(
                        bar.get_x() + bar.get_width() / 2.0,
                        m + err + max_top * 0.015,
                        f"{m:.1f}",
                        ha="center",
                        va="bottom",
                        fontsize=7.2,
                        fontweight="bold",
                        color="#111111",
                    )

    if max_top > 0:
        ax.set_ylim(0, max_top * 1.15)
    ax.set_xticks(x)
    ax.set_xticklabels([format_scenario_label(s) for s in scenarios], fontsize=8.5)
    ax.set_ylabel(ylabel, fontsize=9)
    ax.set_title(subplot_title, fontsize=10, fontweight="bold", pad=8)
    return handles_labels


def draw_reduction_subplot(
    ax: plt.Axes,
    df: pd.DataFrame,
    baseline_strat: str,
    target_strat: str,
    metric: str,
    subplot_title: str,
) -> bool:
    if not {baseline_strat, target_strat}.issubset(set(df["strategy"].unique())):
        return False

    scenarios = sorted(df["scenario"].unique())
    piv = (
        df[df["strategy"].isin([baseline_strat, target_strat])]
        .pivot_table(index="scenario", columns="strategy", values=metric, aggfunc="mean")
        .reindex(scenarios)
    )
    pct_reduction = ((piv[baseline_strat] - piv[target_strat]) / piv[baseline_strat]) * 100.0

    pos_color = "#1B9E77" if target_strat == "fuzzy_v3_ga" else "#2B8CBE"
    colors = [pos_color if val >= 0 else "#D95F02" for val in pct_reduction]
    bars = ax.bar(
        np.arange(len(scenarios)),
        pct_reduction.to_numpy(),
        width=0.50,
        color=colors,
        zorder=3,
    )
    ax.axhline(0, color="#444444", linewidth=0.9, zorder=4)

    vmin = float(pct_reduction.min())
    vmax = float(pct_reduction.max())
    span = max(vmax - min(vmin, 0.0), 10.0)
    pad_offset = span * 0.03

    for bar, val in zip(bars, pct_reduction):
        va = "bottom" if val >= 0 else "top"
        offset = pad_offset if val >= 0 else -pad_offset
        ax.text(
            bar.get_x() + bar.get_width() / 2.0,
            val + offset,
            f"{val:+.1f}%",
            ha="center",
            va=va,
            fontsize=8.2,
            fontweight="bold",
        )

    ax.set_xticks(np.arange(len(scenarios)))
    ax.set_xticklabels([format_scenario_label(s) for s in scenarios], fontsize=8.5)
    ax.set_ylabel("Reduction (%)", fontsize=9)
    ax.set_title(subplot_title, fontsize=10, fontweight="bold", pad=8)
    ax.set_ylim(min(vmin - span * 0.16, -5.0), max(vmax + span * 0.16, 10.0))
    return True


def plot_4metrics_grid(df: pd.DataFrame, output_path: Path, dpi: int = 300) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(15.0, 8.8))
    labels_tag = ["(a)", "(b)", "(c)", "(d)"]
    handles_labels = []

    for ax, tag, (metric, ylabel) in zip(axes.flat, labels_tag, CORE_METRICS):
        style_axes(ax)
        handles_labels = draw_grouped_subplot(
            ax, df, metric=metric, ylabel=ylabel, subplot_title=f"{tag} {ylabel}"
        )

    handles, labels = zip(*handles_labels)
    fig.legend(
        handles,
        labels,
        frameon=False,
        ncol=len(labels),
        loc="upper center",
        bbox_to_anchor=(0.5, 0.965),
        fontsize=10,
    )
    fig.suptitle(
        "Traffic Performance Across Control Strategies (mean ± std)",
        fontsize=13,
        fontweight="bold",
        y=0.995,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(output_path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)


def plot_4metrics_reduction_grid(
    df: pd.DataFrame,
    baseline_strat: str,
    target_strat: str,
    output_path: Path,
    dpi: int = 300,
) -> bool:
    if not {baseline_strat, target_strat}.issubset(set(df["strategy"].unique())):
        return False

    fig, axes = plt.subplots(2, 2, figsize=(14.0, 8.2))
    labels_tag = ["(a)", "(b)", "(c)", "(d)"]
    for ax, tag, (metric, _) in zip(axes.flat, labels_tag, CORE_METRICS):
        style_axes(ax)
        draw_reduction_subplot(
            ax,
            df,
            baseline_strat=baseline_strat,
            target_strat=target_strat,
            metric=metric,
            subplot_title=f"{tag} {metric} reduction (%)",
        )

    fig.suptitle(
        f"Relative Improvement: {target_strat} vs {baseline_strat}",
        fontsize=13,
        fontweight="bold",
        y=0.99,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(output_path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)
    return True


def plot_green_and_vs_fixed_pair(
    df: pd.DataFrame,
    target_strat: str,
    output_path: Path,
    dpi: int = 300,
) -> None:
    has_fixed = {"fixed", target_strat}.issubset(set(df["strategy"].unique()))
    ncols = 2 if has_fixed else 1
    fig, axes = plt.subplots(1, ncols, figsize=(15.0 if has_fixed else 9.5, 4.7))
    ax_left = axes[0] if has_fixed else axes

    style_axes(ax_left)
    hl = draw_grouped_subplot(
        ax_left,
        df,
        metric="mean_green_duration",
        ylabel="mean_green_duration (s)",
        subplot_title="(a) mean_green_duration across strategies (mean ± std)",
    )
    handles, labels = zip(*hl)
    ax_left.legend(handles, labels, frameon=False, ncol=3, loc="upper left", fontsize=8.2)

    if has_fixed:
        style_axes(axes[1])
        draw_reduction_subplot(
            axes[1],
            df,
            baseline_strat="fixed",
            target_strat=target_strat,
            metric="avg_delay_time_loss",
            subplot_title=f"(b) Relative avg_delay_time_loss reduction: {target_strat} vs fixed",
        )

    plt.tight_layout()
    fig.savefig(output_path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate compact multi-panel charts from runs.csv")
    parser.add_argument("--input-dir", type=Path, required=True, help="Directory containing runs.csv")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Output directory (default: <input-dir>/charts)",
    )
    parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()

    runs_path = args.input_dir / "runs.csv"
    if not runs_path.exists():
        raise FileNotFoundError(f"File not found: {runs_path}")

    out_dir = args.output_dir or (args.input_dir / "charts")
    out_dir.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(runs_path)
    df = df[df["status"] == "completed"].copy()
    available = set(df["strategy"].unique())

    saved_files: list[str] = []

    # 1. 2x2 Grid: 4 core metrics across all strategies
    f1 = "01_traffic_metrics_grid.png"
    plot_4metrics_grid(df, out_dir / f1, dpi=args.dpi)
    saved_files.append(f1)

    if "fuzzy_v3_ga" in available:
        # 2. 2x2 Grid: % reduction (fuzzy_v3_ga vs fuzzy_v3)
        f2 = "02_pct_reduction_ga_vs_v3.png"
        if plot_4metrics_reduction_grid(df, "fuzzy_v3", "fuzzy_v3_ga", out_dir / f2, dpi=args.dpi):
            saved_files.append(f2)

        # 3. 2x2 Grid: % reduction (fuzzy_v3_ga vs fuzzy_v2)
        f3 = "03_pct_reduction_ga_vs_v2.png"
        if plot_4metrics_reduction_grid(df, "fuzzy_v2", "fuzzy_v3_ga", out_dir / f3, dpi=args.dpi):
            saved_files.append(f3)

        # 4. 1x2 Grid: mean_green_duration + % delay reduction vs fixed
        f4 = "04_green_duration_and_vs_fixed.png"
        plot_green_and_vs_fixed_pair(df, "fuzzy_v3_ga", out_dir / f4, dpi=args.dpi)
        saved_files.append(f4)
    else:
        # Fallback for older folders without fuzzy_v3_ga
        f2 = "02_pct_reduction_v3_vs_v2.png"
        if plot_4metrics_reduction_grid(df, "fuzzy_v2", "fuzzy_v3", out_dir / f2, dpi=args.dpi):
            saved_files.append(f2)

        f3 = "03_green_duration_and_vs_fixed.png"
        plot_green_and_vs_fixed_pair(df, "fuzzy_v3", out_dir / f3, dpi=args.dpi)
        saved_files.append(f3)

    print(f"Saved {len(saved_files)} composite charts to {out_dir}: {', '.join(saved_files)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())