"""Figures. Every figure carries the placeholder warning."""

import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap

from .solver import LIMITS

BLUE, INK, MUTED, GRID, AXIS, WARNING = "#257de0", "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#dc3c3d"
KWH = 3.6e6  # joules
PARAMETER_COLORS = {"ClA": "#257de0", "CdA": "#f47230", "mass": "#00b894", "mu": "#f2a600"}
BLUES = LinearSegmentedColormap.from_list("blues", ["#cce3fd", "#84b9f3", "#338ced"])
ORANGES = LinearSegmentedColormap.from_list("oranges", ["#fde3d4", "#f9b48d", "#f47230"])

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
    subtitle = textwrap.fill(subtitle, int(width * 12.5))
    footer = (0.15 + 0.17 * len(warning.splitlines())) / height if warning else 0.0
    header = (0.55 + 0.19 * len(subtitle.splitlines())) / height
    fig.set_layout_engine("constrained", rect=(0.01, footer, 0.98, 1 - footer - header), wspace=0.05)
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


def plot_sensitivity(car, track, base_time, factors, times, seconds_per_percent, path):
    """Left: lap-time change over the whole sweep. Right: seconds per lap for +1%."""
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 5.2), gridspec_kw={"width_ratios": [1.5, 1]})
    percent_change = 100 * (np.asarray(factors) - 1)
    span = np.ptp([values - base_time for values in times.values()])
    labelled = []
    for name, values in times.items():
        change = values - base_time
        left.plot(percent_change, change, color=PARAMETER_COLORS[name], label=name)
        # Name the line at its end unless that would overlap another name; the legend has them all.
        if all(abs(change[-1] - other) > 0.05 * span for other in labelled):
            left.annotate(name, (percent_change[-1], change[-1]), xytext=(6, 0),
                          textcoords="offset points", va="center")
            labelled.append(change[-1])
    left.axhline(0, color=AXIS, linewidth=1, zorder=1)
    left.set_xlim(percent_change[0], percent_change[-1])
    left.set_xlabel("Change in parameter (%)")
    left.set_ylabel("Change in time (s)")
    left.set_title("Sweep, one parameter at a time")
    left.legend(frameon=False, loc="best")

    names = sorted(seconds_per_percent, key=lambda name: -abs(seconds_per_percent[name]))
    values = [seconds_per_percent[name] for name in names]
    right.barh(names, values, height=0.4, color=[PARAMETER_COLORS[name] for name in names])
    for row, value in enumerate(values):
        right.annotate(f"{value:+.4f}", (value, row), xytext=(5 if value >= 0 else -5, 0),
                       textcoords="offset points", va="center", ha="left" if value >= 0 else "right")
    right.axvline(0, color=AXIS, linewidth=1)
    right.margins(x=0.4)
    right.locator_params(axis="x", nbins=5)
    right.invert_yaxis()
    right.grid(axis="y", visible=False)
    right.set_xlabel("Change in time (s), negative = faster")
    right.set_title("Effect of a 1% increase")
    _save(fig, car, path, f"Time sensitivity: {track.name}", f"Base time {base_time:.3f} s. {track.note}")


def plot_grid(car, track, base, ClA_values, CdA_values, time, energy, path):
    """Lap time and energy maps, with the line along which each equals the current car's."""
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.6), sharey=True)
    panels = (
        (axes[0], time, base.time, BLUES, "Time (s), darker = slower"),
        (axes[1], 1000 * energy / KWH, 1000 * base.energy / KWH, ORANGES, "Battery energy (Wh), darker = more"),
    )
    for ax, values, current, colors, title in panels:
        filled = ax.contourf(ClA_values, CdA_values, values, levels=10, cmap=colors)
        lines = ax.contour(ClA_values, CdA_values, values, levels=filled.levels, colors="white", linewidths=1)
        # No label where the dashed line would run through it.
        apart = 0.2 * (filled.levels[1] - filled.levels[0])
        labelled = [level for level in lines.levels if abs(level - current) > apart]
        for label in ax.clabel(lines, labelled, fmt="%g", colors=INK, fontsize=9):
            x, y = label.get_position()
            across = (x - ClA_values[0]) / np.ptp(ClA_values)
            up = (y - CdA_values[0]) / np.ptp(CdA_values)
            if not (0.03 < across < 0.97 and 0.06 < up < 0.94):
                label.remove()  # would be cut off by the edge of the panel
        ax.contour(ClA_values, CdA_values, values, levels=[current], colors=INK, linewidths=1.5, linestyles="--")
        ax.plot(car.ClA, car.CdA, "o", color=INK, markersize=9, markeredgecolor="white", markeredgewidth=2)
        ax.set_xlim(ClA_values[0], ClA_values[-1])
        ax.set_ylim(CdA_values[0], CdA_values[-1])
        ax.set_xlabel("ClA (m²), positive = downforce")
        ax.set_title(title)
        ax.grid(visible=False)
    axes[0].set_ylabel("CdA (m²)")
    subtitle = f"Dot: current car. Dashed: same time (left) or energy (right) as the current car. {track.note}"
    _save(fig, car, path, f"Aero map at constant mass: {track.name}", subtitle)
