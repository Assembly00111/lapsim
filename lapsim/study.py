"""Aero studies: sensitivities, parameter sweeps, the ClA-CdA grid and package comparison."""

import math
from dataclasses import replace

import numpy as np

from .solver import simulate

PARAMETERS = ("ClA", "CdA", "mass", "mu")
TIE = 0.005  # s; smaller lap-time differences are not meaningful


def endurance_energy(car, lap):
    """Battery energy (J) for the endurance distance if every lap were this lap."""
    return lap.energy * car.endurance_distance / lap.length


def slopes(car, track, step, names=PARAMETERS):
    """{parameter: (seconds, joules) per lap for one unit more}, by central difference of +-1%."""
    result = {}
    for name in names:
        value = getattr(car, name)
        delta = 0.01 * abs(value) or 0.01
        up = simulate(replace(car, **{name: value + delta}), track, step)
        down = simulate(replace(car, **{name: value - delta}), track, step)
        result[name] = ((up.time - down.time) / (2 * delta), (up.energy - down.energy) / (2 * delta))
    return result


def per_percent(car, slope):
    """{parameter: (seconds, joules) per lap for a 1% increase}."""
    return {
        name: (0.01 * getattr(car, name) * seconds, 0.01 * getattr(car, name) * joules)
        for name, (seconds, joules) in slope.items()
    }


def break_even(slope, extra_ClA):
    """(CdA, mass) that would each, alone, cancel the time gained from extra_ClA.

    Infinite if more of it does not cost time on this track.
    """
    gain = -slope["ClA"][0] * extra_ClA
    return tuple(gain / slope[name][0] if slope[name][0] > 0 else math.inf for name in ("CdA", "mass"))


def sweep(car, track, step, factors):
    """{parameter: lap times} with each parameter scaled by each factor in turn."""
    return {
        name: np.array(
            [simulate(replace(car, **{name: getattr(car, name) * f}), track, step).time for f in factors]
        )
        for name in PARAMETERS
    }


def aero_grid(car, track, step, ClA_values, CdA_values):
    """Lap time (s) and battery energy (J), both indexed [CdA, ClA]."""
    laps = [[simulate(replace(car, ClA=a, CdA=d), track, step) for a in ClA_values] for d in CdA_values]
    time = np.array([[lap.time for lap in row] for row in laps])
    energy = np.array([[lap.energy for lap in row] for row in laps])
    return time, energy


def with_package(car, ClA, CdA, added_mass):
    """The car with another aero package. added_mass is relative to the mass in car.yaml."""
    if CdA < 0 or car.mass + added_mass <= 0:
        raise ValueError("CdA must not be negative and total mass must be positive")
    # ClA and CdA now come from the user, so they are no longer car.yaml placeholders.
    placeholders = tuple(name for name in car.placeholders if name not in ("ClA", "CdA"))
    return replace(car, ClA=ClA, CdA=CdA, mass=car.mass + added_mass, placeholders=placeholders)


def grip_loss_to_cancel(car, track, step, advantage):
    """Percent of mu this car would have to lose to give back `advantage` seconds (linear estimate).

    Infinite if losing a little mu costs no time, as on a straight that is never grip limited.
    """
    down = simulate(replace(car, mu=0.99 * car.mu), track, step).time
    slower = down - simulate(car, track, step).time
    return advantage / slower if slower > 0 else math.inf
