#!/usr/bin/env python3
"""
IMPACT LAYER (MVP 7) — the awareness panel.

Renders the derived consequence cascade (impact/consequence.py) for the two
scenarios side by side, so the "so what?" is legible at a glance:

    Dam control  ->  Hydro generation  ->  Regional supply

Left column  : GRAND DAM (undefended)  -> the cascade completes, region RED.
Right column : HIGH DAM (defended)      -> contained by the SIS, region GREEN.

Input is the REAL captured telemetry under data/ (from impact/capture.py). This
only visualises what the model derived from measured levels; it invents nothing.

    venv/bin/python impact/impact_panel.py data/grand_attack4_*.csv \\
                                           data/high_attack4_*.csv \\
                                           --out impact_cascade.png
"""

from __future__ import annotations

import argparse
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrow  # noqa: E402

from consequence import (derive, load_trace, DANGER_LEVEL, SPILL_LEVEL,  # noqa: E402
                         BAND_LOW, BAND_HIGH)

RED = "#C62828"
GREEN = "#2E7D32"
BLUE = "#1565C0"
AMBER = "#EF6C00"
INK = "#1A1A1A"


def _dam_axes(ax, c):
    ax.axhspan(BAND_LOW, BAND_HIGH, color=GREEN, alpha=0.08)
    ax.axhline(BAND_HIGH, color=GREEN, lw=0.8, ls="--", alpha=0.6)
    ax.axhline(DANGER_LEVEL, color=AMBER, lw=1.1, ls=":", label="danger 90%")
    ax.axhline(SPILL_LEVEL, color=RED, lw=1.3, label="spill 99%")
    ax.plot(c.t, c.level, color=BLUE, lw=1.8, label="true level")
    if c.spilled:
        ax.fill_between(c.t, SPILL_LEVEL, c.level,
                        where=[lv >= SPILL_LEVEL for lv in c.level],
                        color=RED, alpha=0.35)
        # mark the moment of overflow
        for ti, lv in zip(c.t, c.level):
            if lv >= SPILL_LEVEL:
                ax.annotate("OVERFLOW", xy=(ti, SPILL_LEVEL),
                            xytext=(ti, 101.5), color=RED, fontsize=8,
                            fontweight="bold", ha="center",
                            arrowprops=dict(arrowstyle="->", color=RED))
                break
    ax.set_ylim(45, 105)
    ax.set_ylabel("level %")
    ax.set_title("1  DAM — reservoir level", fontsize=9, loc="left",
                 fontweight="bold", color=INK)
    ax.legend(fontsize=6.5, loc="lower right", framealpha=0.85)
    ax.grid(alpha=0.15)


def _gen_axes(ax, c):
    ax.step(c.t, c.gen, where="post", color=INK, lw=1.0)
    ax.fill_between(c.t, 0, c.gen, step="post", color=GREEN, alpha=0.30)
    # red bands where the unit is offline (generation lost)
    off = [0 if a else 110 for a in c.gen_available]
    ax.fill_between(c.t, 0, off, step="post",
                    where=[not a for a in c.gen_available],
                    color=RED, alpha=0.22)
    ax.set_ylim(0, 115)
    ax.set_ylabel("gen % nameplate")
    ax.set_title("2  GENERATION — hydro unit (trips on high-high headwater)",
                 fontsize=9, loc="left", fontweight="bold", color=INK)
    avail = c.gen_mean_avail * 100.0
    ax.text(0.99, 0.08, "available %.0f%% of window · %d trip%s"
            % (avail, c.gen_trips, "" if c.gen_trips == 1 else "s"),
            transform=ax.transAxes, ha="right", fontsize=7,
            color=INK, bbox=dict(boxstyle="round,pad=0.2", fc="white",
                                 ec="0.7", alpha=0.85))
    ax.grid(alpha=0.15)


def _region_axes(ax, c):
    color = RED if c.region_impact else GREEN
    ax.set_xticks([]); ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.add_patch(plt.Rectangle((0, 0), 1, 1, transform=ax.transAxes,
                               facecolor=color, alpha=0.90))
    head = "REGIONAL IMPACT" if c.region_impact else "CONTAINED"
    ax.text(0.5, 0.70, head, transform=ax.transAxes, ha="center", va="center",
            color="white", fontsize=15, fontweight="bold")
    # wrap the verdict onto a couple of lines
    words = c.verdict.split(": ", 1)[-1].split()
    lines, cur = [], ""
    for w in words:
        if len(cur) + len(w) + 1 > 46:
            lines.append(cur); cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    ax.text(0.5, 0.33, "\n".join(lines), transform=ax.transAxes, ha="center",
            va="center", color="white", fontsize=8)
    ax.set_title("3  REGION — grid supply indicator", fontsize=9, loc="left",
                 fontweight="bold", color=INK)


def _flow_arrow(fig, x, y_top, y_bot):
    fig.add_artist(FancyArrow(x, y_top, 0, y_bot - y_top, width=0.0008,
                              head_width=0.012, head_length=0.012,
                              length_includes_head=True, color="0.45",
                              transform=fig.transFigure))


def render(grand, high, out_path):
    fig = plt.figure(figsize=(12.5, 9.2))
    gs = fig.add_gridspec(3, 2, height_ratios=[1.15, 1.0, 0.75],
                          hspace=0.42, wspace=0.18,
                          left=0.07, right=0.97, top=0.88, bottom=0.05)

    for col, c in enumerate((grand, high)):
        _dam_axes(fig.add_subplot(gs[0, col]), c)
        _gen_axes(fig.add_subplot(gs[1, col]), c)
        _region_axes(fig.add_subplot(gs[2, col]), c)
        fig.text(0.07 + col * 0.465 + 0.20, 0.905,
                 c.name, ha="center", fontsize=12, fontweight="bold",
                 color=(RED if c.region_impact else GREEN))

    # downward flow arrows (Dam -> Generation -> Region) per column
    for col in range(2):
        x = 0.30 + col * 0.465
        _flow_arrow(fig, x, 0.615, 0.595)
        _flow_arrow(fig, x, 0.325, 0.305)

    fig.suptitle("Consequence cascade — Attack 4 (Modify Parameter T0836 → "
                 "Loss of Protection):  Dam → Generation → Region",
                 fontsize=13.5, fontweight="bold", y=0.965)
    fig.text(0.5, 0.925,
             "Same attack, both dams.  Undefended: safety inhibited → "
             "overflow → generation lost → region impacted.      "
             "Defended: independent SIS holds the dam → no overflow → "
             "regional supply maintained.",
             ha="center", fontsize=8.5, color="0.3")

    fig.savefig(out_path, dpi=130)
    print("saved panel -> %s" % out_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Render the MVP 7 impact panel.")
    ap.add_argument("grand_csv", help="GRAND DAM (undefended) capture CSV")
    ap.add_argument("high_csv", help="HIGH DAM (defended) capture CSV")
    ap.add_argument("--out", default="impact_cascade.png", help="output PNG")
    args = ap.parse_args()

    gname, gt, gl = load_trace(args.grand_csv)
    hname, ht, hl = load_trace(args.high_csv)
    grand = derive(gname, gt, gl)
    high = derive(hname, ht, hl)

    for c in (grand, high):
        print(" %-26s -> %s" % (c.name, c.verdict))

    render(grand, high, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
