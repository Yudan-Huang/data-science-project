"""Run the audit and draw the figures used on the portfolio page.

Usage
-----
    python src/analyze.py --data data/sample_events.csv --figures figures
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from validate import audit, load, normalise, EVENT_SYNONYMS

ACCENT = "#2f6f8f"
MUTED = "#9fb3c0"
TEXT = "#22313f"


def _style(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(MUTED)
    ax.spines["bottom"].set_color(MUTED)
    ax.tick_params(colors=TEXT, labelsize=9)
    ax.grid(axis="x", color="#e3e8ec", linewidth=0.8)
    ax.set_axisbelow(True)


def figure_rule_breakdown(rule_flags: pd.DataFrame, out: Path) -> Path:
    counts = rule_flags.sum().sort_values(ascending=True)
    fig, ax = plt.subplots(figsize=(7.2, 3.6), dpi=200)
    bars = ax.barh(counts.index, counts.values, color=ACCENT, height=0.62)
    for bar, value in zip(bars, counts.values):
        ax.text(bar.get_width() + max(counts.values) * 0.012, bar.get_y() + bar.get_height() / 2,
                f"{value:,}", va="center", fontsize=8.5, color=TEXT)
    ax.set_title("Events flagged by rule", fontsize=12, color=TEXT, loc="left", pad=10)
    ax.set_xlabel("flagged events", fontsize=9, color=TEXT)
    _style(ax)
    ax.set_xlim(0, max(counts.values) * 1.16)
    fig.tight_layout()
    path = out / "fig1_flags_by_rule.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def figure_by_event_type(df: pd.DataFrame, row_flags: pd.Series, out: Path) -> Path:
    etype = normalise(df["event_type"], EVENT_SYNONYMS).replace("", "(blank)")
    grouped = (pd.DataFrame({"etype": etype, "flag": row_flags})
               .groupby("etype")["flag"].agg(["size", "sum"]))
    grouped = grouped.sort_values("size", ascending=False).head(8)
    grouped["rate"] = grouped["sum"] / grouped["size"]

    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.6), dpi=200)
    ax = axes[0]
    ax.barh(grouped.index[::-1], grouped["size"][::-1], color=MUTED, height=0.62)
    ax.set_title("Event volume", fontsize=11, color=TEXT, loc="left")
    ax.set_xlabel("events", fontsize=9, color=TEXT)
    _style(ax)

    ax = axes[1]
    ax.barh(grouped.index[::-1], grouped["rate"][::-1] * 100, color=ACCENT, height=0.62)
    ax.set_title("Share of events flagged", fontsize=11, color=TEXT, loc="left")
    ax.set_xlabel("% of events of that type", fontsize=9, color=TEXT)
    _style(ax)

    fig.tight_layout()
    path = out / "fig2_by_event_type.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def figure_rules_per_event(rule_flags: pd.DataFrame, row_flags: pd.Series, out: Path) -> Path:
    """Do defects cluster, or is each bad row bad in exactly one way?"""
    counts = rule_flags.sum(axis=1)[row_flags].value_counts().sort_index()
    share = counts / counts.sum() * 100

    fig, ax = plt.subplots(figsize=(6.4, 3.2), dpi=200)
    bars = ax.bar([str(i) for i in counts.index], counts.values, color=ACCENT, width=0.55)
    for bar, count, pct in zip(bars, counts.values, share.values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() * 1.02,
                f"{pct:.1f}%", ha="center", va="bottom", fontsize=9, color=TEXT)
    ax.set_yscale("log")
    ax.set_title("Rules violated per flagged event", fontsize=12, color=TEXT, loc="left", pad=10)
    ax.set_xlabel("distinct rules violated by one event", fontsize=9, color=TEXT)
    ax.set_ylabel("flagged events (log scale)", fontsize=9, color=TEXT)
    _style(ax)
    ax.grid(axis="y", color="#e3e8ec", linewidth=0.8)
    ax.grid(axis="x", visible=False)
    fig.tight_layout()
    path = out / "fig3_rules_per_event.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/sample_events.csv")
    ap.add_argument("--figures", default="figures")
    args = ap.parse_args()

    out = Path(args.figures)
    out.mkdir(parents=True, exist_ok=True)

    df = load(args.data)
    rule_flags, row_flags = audit(df)
    print(f"{len(df):,} events, {int(row_flags.sum()):,} flagged "
          f"({row_flags.mean():.2%})")

    for path in (figure_rule_breakdown(rule_flags, out),
                 figure_by_event_type(df, row_flags, out),
                 figure_rules_per_event(rule_flags, row_flags, out)):
        print("wrote", path)


if __name__ == "__main__":
    main()
