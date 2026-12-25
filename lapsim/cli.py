"""Command line: python -m lapsim <command>."""

import argparse
import math
from pathlib import Path

import numpy as np

from .car import DEFAULT_CAR, load_car
from .plots import KWH, percent, placeholder_warning, plot_grid, plot_lap, plot_sensitivity
from .solver import DEFAULT_STEP, LIMITS, simulate
from .study import (
    PARAMETERS,
    TIE,
    aero_grid,
    break_even,
    endurance_energy,
    grip_loss_to_cancel,
    per_percent,
    slopes,
    sweep,
    with_package,
)
from .track import load_track

SAMPLE_TRACKS = ["skidpad", "acceleration", "autocross"]


def save_trace(lap, path):
    """One row per cell, for comparison with logged data or another simulator."""
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = {
        "distance_m": lap.distance[1:],
        "time_s": np.cumsum(lap.cell_time),
        "speed_m_s": lap.speed[1:],
        "curvature_1_m": lap.curvature,
        "wheel_force_N": lap.force,
        "battery_power_W": lap.battery_power,
        "grip_use": lap.grip_use,
    }
    with open(path, "w") as f:
        f.write(",".join([*columns, "limit"]) + "\n")
        for *numbers, limit in zip(*columns.values(), lap.limit):
            f.write(",".join(f"{x:.5g}" for x in numbers) + f",{limit}\n")


def command_lap(car, args):
    for name in args.track or SAMPLE_TRACKS:
        track = load_track(name)
        lap = simulate(car, track, args.step)
        stem = Path(name).stem
        plot_lap(car, track, lap, args.out / f"lap_{stem}.png")
        save_trace(lap, args.out / f"lap_{stem}.csv")

        print(f"\n{track.name}  ({lap.length:.1f} m)")
        if track.note:
            print(f"  note             {track.note}")
        print(f"  {'lap time' if track.closed else 'run time'}         {lap.time:.3f} s")
        print(f"  speed            {lap.speed.min() * 3.6:.1f} to {lap.speed.max() * 3.6:.1f} km/h")
        print(f"  battery energy   {lap.energy / KWH:.4f} kWh")
        shares = [(x, lap.limit_share(x)) for x in LIMITS]
        print("  limited by       " + ", ".join(f"{x} {percent(share)}" for x, share in shares if share > 0))
        if track.endurance:
            laps = car.endurance_distance / lap.length
            print(
                f"  endurance        {endurance_energy(car, lap) / KWH:.2f} kWh for "
                f"{car.endurance_distance / 1000:g} km ({laps:.1f} flat-out laps; verify distance in current rulebook)"
            )
    print(f"\nPlots and traces are in {args.out}/")


def command_sweep(car, args):
    track = load_track(args.track)
    stem = Path(args.track).stem
    base = simulate(car, track, args.step)
    slope = slopes(car, track, args.step)
    percents = per_percent(car, slope)

    print(f"\n{track.name}: base time {base.time:.3f} s, {base.energy / KWH:.4f} kWh")
    if track.note:
        print(f"  note: {track.note}")
    print("\n  Effect of a 1% increase (from +-1% runs)")
    print(f"  {'':6}{'value':>8}{'s per lap':>12}{'Wh per lap':>12}")
    for name in PARAMETERS:
        seconds, joules = percents[name]
        print(f"  {name:6}{getattr(car, name):8.3g}{seconds:+12.4f}{1000 * joules / KWH:+12.1f}")

    CdA, mass = break_even(slope, 0.1)
    print(f"\n  +0.1 m^2 of ClA changes the time by {0.1 * slope['ClA'][0]:+.3f} s.")
    if slope["ClA"][0] < 0:  # otherwise there is no gain to cancel
        print(f"  Alone, {_amount(CdA, 'm^2', 3)} more CdA or {_amount(mass, 'kg', 1)} more mass would cancel that.")

    factors = np.linspace(0.8, 1.2, 9)
    times = sweep(car, track, args.step, factors)
    seconds = {name: value[0] for name, value in percents.items()}
    plot_sensitivity(car, track, base.time, factors, times, seconds, args.out / f"sensitivity_{stem}.png")

    ClA_values, CdA_values = np.linspace(*args.cla, 11), np.linspace(*args.cda, 9)
    time, energy = aero_grid(car, track, args.step, ClA_values, CdA_values)
    plot_grid(car, track, base, ClA_values, CdA_values, time, energy, args.out / f"aero_map_{stem}.png")
    print(f"\nPlots are in {args.out}/")


def _amount(value, unit, digits):
    return "no amount of" if math.isinf(value) else f"{value:.{digits}f} {unit}"


def command_compare(car, args):
    cars = {"A": with_package(car, *args.a), "B": with_package(car, *args.b)}
    print("\n" + f"{'':22}{'A':>10}{'B':>10}")
    for label, name in (("ClA (m^2)", "ClA"), ("CdA (m^2)", "CdA"), ("total mass (kg)", "mass")):
        print(f"{label:22}{getattr(cars['A'], name):10.4g}{getattr(cars['B'], name):10.4g}")

    for name in args.track or SAMPLE_TRACKS:
        track = load_track(name)
        laps = {label: simulate(c, track, args.step) for label, c in cars.items()}
        a, b = laps["A"], laps["B"]
        print(f"\n{track.name}" + (f"  [{track.note}]" if track.note else ""))
        print(f"  {'time (s)':20}{a.time:10.3f}{b.time:10.3f}   B - A {b.time - a.time:+.3f}")
        print(f"  {'energy (kWh)':20}{a.energy / KWH:10.4f}{b.energy / KWH:10.4f}   B - A {(b.energy - a.energy) / KWH:+.4f}")
        if abs(b.time - a.time) < TIE:
            print(f"  Too close to call: the difference is under {TIE} s.")
            continue

        fast, slow = ("A", "B") if a.time < b.time else ("B", "A")
        gain = laps[slow].time - laps[fast].time
        extra = laps[fast].energy - laps[slow].energy
        cost = f"{abs(extra) / KWH:.4f} kWh ({abs(extra) / laps[slow].energy:.1%}) {'more' if extra > 0 else 'less'}"
        print(f"  Package {fast} is faster by {gain:.3f} s ({gain / laps[slow].time:.2%}) and uses {cost} energy.")
        if track.endurance:
            totals = {label: endurance_energy(car, lap) / KWH for label, lap in laps.items()}
            print(
                f"  Over {car.endurance_distance / 1000:g} km (verify in current rulebook): "
                f"A {totals['A']:.2f} kWh, B {totals['B']:.2f} kWh."
            )
        loss = grip_loss_to_cancel(cars[fast], track, args.step, gain)
        if loss < 20:
            print(f"  The advantage is gone if package {fast} has about {loss:.1f}% less mu than package {slow}.")
        else:
            print("  Mu hardly matters here: losing 20% of it would not cancel the advantage.")

    print("\nMu is constant here. Real tyres lose mu as load rises, so this model flatters downforce.")


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--car", type=Path, default=DEFAULT_CAR, help="car file (default: car.yaml)")
    common.add_argument("--step", type=float, default=DEFAULT_STEP, help="track step in m (default: %(default)s)")
    common.add_argument("--out", type=Path, default=Path("results"), help="output folder (default: results)")

    parser = argparse.ArgumentParser(prog="python -m lapsim", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    lap = commands.add_parser("lap", parents=[common], help="simulate laps and plot speed traces")
    lap.add_argument("--track", nargs="+", help="sample track names or CSV files (default: all samples)")
    lap.set_defaults(run=command_lap)

    study = commands.add_parser("sweep", parents=[common], help="1%% sensitivities and the ClA-CdA map")
    study.add_argument("--track", default="autocross", help="track name or CSV file (default: %(default)s)")
    study.add_argument("--cla", nargs=2, type=float, default=(0.0, 5.0), metavar=("MIN", "MAX"), help="map range")
    study.add_argument("--cda", nargs=2, type=float, default=(0.4, 2.4), metavar=("MIN", "MAX"), help="map range")
    study.set_defaults(run=command_sweep)

    compare = commands.add_parser("compare", parents=[common], help="compare two aero packages")
    package = {"nargs": 3, "type": float, "required": True, "metavar": ("CLA", "CDA", "ADDED_KG")}
    compare.add_argument("--a", **package, help="package A: m^2, m^2, kg relative to the mass in car.yaml")
    compare.add_argument("--b", **package, help="package B")
    compare.add_argument("--track", nargs="+", help="track names or CSV files (default: all samples)")
    compare.set_defaults(run=command_compare)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.step <= 0:
        parser.error("--step must be positive")
    try:
        car = load_car(args.car)
        if args.command == "compare":
            print(placeholder_warning(with_package(car, *args.a)))
        else:
            print(placeholder_warning(car))
        args.run(car, args)
    except (ValueError, OSError) as error:
        parser.exit(1, f"error: {error}\n")
