"""Command line: python -m lapsim <command>."""

import argparse
from pathlib import Path

import numpy as np

from .car import DEFAULT_CAR, load_car
from .plots import KWH, percent, placeholder_warning, plot_lap
from .solver import DEFAULT_STEP, LIMITS, simulate
from .track import load_track

SAMPLE_TRACKS = ["skidpad", "acceleration", "autocross"]


def endurance_energy(car, lap):
    """Battery energy (J) for the endurance distance if every lap were this lap."""
    return lap.energy * car.endurance_distance / lap.length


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
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.step <= 0:
        parser.error("--step must be positive")
    try:
        car = load_car(args.car)
        print(placeholder_warning(car))
        args.run(car, args)
    except (ValueError, OSError) as error:
        parser.exit(1, f"error: {error}\n")
