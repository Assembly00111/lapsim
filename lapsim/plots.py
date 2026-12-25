"""Figures. Every figure carries the placeholder warning."""

import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .solver import LIMITS

BLUE, INK, MUTED, GRID, AXIS, WARNING = "#257de0", "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#dc3c3d"
KWH = 3.6e6  # joules

plt.rcParams.update(
    {
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.titlelocation": "left",
        "axes.titlecolor": INK,
        "axes.labelcolor": MUTED,
        "axes.edgecolor": AXIS,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "text.color": INK,
        "lines.linewidth": 2,
        "savefig.dpi": 150,
    }
)


def placeholder_warning(car):
    """The warning text used in the terminal and on every plot."""
    lines = []
    if car.placeholders:
        lines.append(
            f"WARNING: {len(car.placeholders)} PLACEHOLDER (assumed) car values, so results are "
            f"illustrative only: {', '.join(car.placeholders)}."
        )
    if car.verify_in_rulebook:
        lines.append(f"Verify in current rulebook: {', '.join(car.verify_in_rulebook)}.")
    return "\n".join(lines)


def percent(share):
    return "<1%" if 0 < share < 0.005 else f"{share:.0%}"


def _save(fig, car, path, title, subtitle):
    """Add title, subtitle and warning in their own bands, then save."""
    width, height = fig.get_size_inches()
    warning = "\n".join(
        textwrap.fill(line, int(width * 14.5)) for line in placeholder_warning(car).splitlines()
    )
    footer = (0.15 + 0.17 * len(warning.splitlines())) / height if warning else 0.0
    header = 0.72 / height
    fig.set_layout_engine("constrained", rect=(0.01, footer, 0.98, 1 - footer - header))
    fig.text(0.015, 1 - 0.12 / height, title, va="top", fontsize=14, fontweight="bold")
    fig.text(0.015, 1 - 0.42 / height, subtitle, va="top", color=MUTED)
    if warning:
        fig.text(0.015, 0.08 / height, warning, va="bottom", fontsize=8.5, color=WARNING, linespacing=1.3)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def plot_lap(car, track, lap, path):
    """Speed trace above a row-per-factor strip showing what limits the car."""
    fig, (top, bottom) = plt.subplots(
        2, 1, figsize=(11, 6.5), sharex=True, gridspec_kw={"height_ratios": [3, 1.6]}
    )
    top.plot(lap.distance, lap.speed * 3.6, color=BLUE, solid_joinstyle="round")
    top.set_ylim(0, max(10, lap.speed.max() * 3.6 * 1.1))
    top.set_xlim(0, lap.length)
    top.set_ylabel("Speed (km/h)")
    top.set_title("Speed")

    rows = LIMITS[::-1]
    ds = lap.length / len(lap.limit)
    for row, name in enumerate(rows):
        active = np.concatenate([[False], lap.limit == name, [False]])
        starts, ends = np.flatnonzero(np.diff(active.astype(int))).reshape(-1, 2).T
        bottom.broken_barh(list(zip(starts * ds, (ends - starts) * ds)), (row - 0.35, 0.7), color=BLUE)
        bottom.text(1.01, row, percent(lap.limit_share(name)), transform=bottom.get_yaxis_transform(), va="center", color=MUTED)
    bottom.set_yticks(range(len(rows)), [name.capitalize() for name in rows])
    bottom.set_ylim(-0.6, len(rows) - 0.4)
    bottom.grid(axis="y", visible=False)
    bottom.set_xlabel("Distance (m)")
    bottom.set_title("Limiting factor (right: share of lap time)")

    title = f"{track.name}: {lap.time:.3f} s, {lap.energy / KWH:.3f} kWh"
    _save(fig, car, path, title, track.note)
