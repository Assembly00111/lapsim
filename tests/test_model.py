"""Stage 1: the model against closed-form answers and its own limits."""

import math
from dataclasses import replace

import numpy as np
import pytest

from lapsim.car import load_car
from lapsim.solver import corner_speed, simulate
from lapsim.track import Track

CAR = load_car()
STRAIGHT = math.inf

# A made-up closed lap with every kind of transition the solver has to handle:
# fast and slow corners, a direction change, back-to-back corners, long straights.
MIXED_LAP = Track(
    "test lap",
    ((80, STRAIGHT), (20, 12), (15, -9), (60, STRAIGHT), (40, 30), (12, 8), (150, STRAIGHT), (50, -45), (25, 15)),
    closed=True,
)


def circle(radius):
    return Track("circle", ((2 * math.pi * radius, radius),), closed=True)


# --- Constant radius ---------------------------------------------------------


@pytest.mark.parametrize("ClA", [0.0, 2.5])
@pytest.mark.parametrize("radius", [5.0, 9.0, 25.0])
def test_corner_speed_matches_closed_form(radius, ClA):
    car = replace(CAR, ClA=ClA, motor_max_speed=1e4)
    # m v^2 / R = mu (m g + 0.5 rho ClA v^2), solved for v
    m, mu, rho, g = car.mass, car.mu, car.air_density, car.gravity
    exact = math.sqrt(mu * m * g / (m / radius - 0.5 * mu * rho * ClA))
    assert corner_speed(car, 1 / radius) == pytest.approx(exact, rel=1e-3)
    assert corner_speed(car, -1 / radius) == pytest.approx(exact, rel=1e-3)

    # A whole simulated lap reaches the same speed when nothing resists the motion.
    frictionless = replace(car, CdA=0.0, rolling_resistance=0.0)
    lap = simulate(frictionless, circle(radius))
    assert lap.speed == pytest.approx(exact, rel=1e-3)
    assert lap.time == pytest.approx(2 * math.pi * radius / exact, rel=1e-3)


def test_circle_with_drag_settles_where_drive_equals_drag():
    """With drag, part of the grip must push the car, so it laps slightly below corner speed."""
    radius = 9.0
    lap = simulate(CAR, circle(radius))
    low, high = 1.0, float(corner_speed(CAR, 1 / radius))
    for _ in range(100):  # bisection on drive force = resistance
        v = 0.5 * (low + high)
        lateral_grip = CAR.mu * (CAR.mass * CAR.gravity + 0.5 * CAR.air_density * CAR.ClA * v**2)
        spare = CAR.driven_axle_share * math.sqrt(max(0, lateral_grip**2 - (CAR.mass * v**2 / radius) ** 2))
        resistance = 0.5 * CAR.air_density * CAR.CdA * v**2 + CAR.rolling_resistance * lateral_grip / CAR.mu
        low, high = (v, high) if spare > resistance else (low, v)
    assert lap.speed == pytest.approx(v, rel=1e-3)


def test_no_finite_corner_speed_gives_top_speed():
    car = replace(CAR, ClA=8.0)
    unlimited_radius = car.mass / (0.5 * car.mu * car.air_density * car.ClA)
    curvatures = np.array([0.0, 1 / unlimited_radius, 0.5 / unlimited_radius, 1e-12])
    assert np.all(corner_speed(car, curvatures) == car.top_speed)


@pytest.mark.parametrize("ClA", [-0.5, 0.0, 2.5, 50.0])
def test_corner_speed_is_always_finite(ClA):
    curvatures = np.concatenate([[0.0], np.geomspace(1e-9, 10, 500)])
    with np.errstate(all="raise"):
        speeds = corner_speed(replace(CAR, ClA=ClA), curvatures)
    assert np.all(np.isfinite(speeds)) and np.all(speeds > 0) and np.all(speeds <= CAR.top_speed)


# --- Straight line -----------------------------------------------------------


def test_constant_force_with_drag():
    car = replace(
        CAR, ClA=0.0, mu=100.0, rolling_resistance=0.0, battery_power_limit=1e12, motor_max_speed=1e6
    )  # only motor torque limits the car
    lap = simulate(car, Track("straight", ((1000, STRAIGHT),), closed=False))
    force = car.motor_max_torque * car.gear_ratio / car.wheel_radius
    terminal = math.sqrt(2 * force / (car.air_density * car.CdA))
    x = lap.distance[1:]
    exact = terminal * np.sqrt(1 - np.exp(-car.air_density * car.CdA * x / car.mass))
    assert lap.speed[1:] == pytest.approx(exact, rel=5e-3)
    assert set(lap.limit) == {"torque"}
    assert lap.energy == pytest.approx(force * 1000 / car.drivetrain_efficiency, rel=5e-3)


def test_constant_power_without_drag():
    v0 = 5.0
    car = replace(
        CAR, ClA=0.0, CdA=0.0, mu=100.0, rolling_resistance=0.0, motor_max_torque=1e6, motor_max_speed=1e6
    )  # only battery power limits the car
    lap = simulate(car, Track("straight", ((500, STRAIGHT),), closed=False, start_speed=v0))
    wheel_power = 80_000 * car.drivetrain_efficiency
    exact = (v0**3 + 3 * wheel_power * lap.distance / car.mass) ** (1 / 3)
    assert lap.speed == pytest.approx(exact, rel=5e-3)
    assert set(lap.limit) == {"power"}


def test_braking_into_a_corner():
    """Without air or rolling losses, braking is constant: v^2 = v_corner^2 + 2 mu g d."""
    radius = 10.0
    car = replace(CAR, ClA=0.0, CdA=0.0, rolling_resistance=0.0)
    track = Track("brake", ((40, STRAIGHT), (10, radius)), closed=False, start_speed=25.0)
    lap = simulate(car, track)
    v_corner = math.sqrt(car.mu * car.gravity * radius)
    before_corner = 40 - lap.distance
    zone = (before_corner >= 0) & (before_corner <= 5)
    exact = np.sqrt(v_corner**2 + 2 * car.mu * car.gravity * before_corner[zone])
    assert lap.speed[zone] == pytest.approx(exact, rel=5e-3)
    assert np.all(lap.limit[(lap.distance[1:] > 35) & (lap.distance[1:] <= 40)] == "braking")


# --- Limits, closure, convergence ---------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [{}, {"ClA": 0.0}, {"ClA": 6.0}, {"mu": 0.8}, {"longitudinal_grip_ratio": 0.7}, {"motor_max_torque": 400.0}],
    ids=str,
)
def test_power_and_grip_limits_are_never_exceeded(changes):
    car = replace(CAR, **changes)
    lap = simulate(car, MIXED_LAP)
    rounding = 1 + 1e-6
    assert lap.battery_power.max() <= car.battery_power_limit * rounding
    assert lap.grip_use.max() <= rounding
    assert lap.force.max() <= car.motor_max_torque * car.gear_ratio / car.wheel_radius * rounding

    # Independent check at the nodes: cornering load against grip in both adjacent cells.
    grip = car.mu * (car.mass * car.gravity + 0.5 * car.air_density * car.ClA * lap.speed**2)
    for v, available in ((lap.speed[:-1], grip[:-1]), (lap.speed[1:], grip[1:])):
        assert np.all(car.mass * v**2 * np.abs(lap.curvature) <= available * rounding)


def test_limits_are_actually_used():
    """The checks above would also pass for a car that never pushes; make sure it does."""
    lap = simulate(CAR, MIXED_LAP)
    assert lap.battery_power.max() == pytest.approx(CAR.battery_power_limit, rel=1e-6)
    assert lap.grip_use.max() == pytest.approx(1.0, abs=1e-6)
    assert {"braking", "grip", "torque", "power"} <= set(lap.limit)


def test_closed_lap_starts_and_ends_at_the_same_speed():
    lap = simulate(CAR, MIXED_LAP)
    assert lap.speed[0] == pytest.approx(lap.speed[-1], abs=1e-6)


def test_lap_time_does_not_depend_on_where_the_lap_starts():
    segments = MIXED_LAP.segments
    shifted = replace(MIXED_LAP, segments=segments[4:] + segments[:4])
    assert simulate(CAR, shifted).time == pytest.approx(simulate(CAR, MIXED_LAP).time, rel=2e-3)


def test_halving_the_step_barely_changes_lap_time():
    coarse, fine = simulate(CAR, MIXED_LAP).time, simulate(CAR, MIXED_LAP, step=0.125).time
    assert abs(coarse - fine) / fine < 2e-3


def test_change_of_direction_is_not_a_straight():
    """No cell in a left-right chicane may look straighter than its corners."""
    chicane = Track("chicane", ((10.1, 9), (10.1, -9)), closed=False, start_speed=5.0)
    _, curvature = chicane.resample(0.25)
    assert np.abs(curvature) == pytest.approx(1 / 9)
    assert curvature[0] > 0 > curvature[-1]


def test_regen_saves_energy_but_not_time():
    assert not CAR.regen_enabled
    without = simulate(CAR, MIXED_LAP)
    with_regen = simulate(replace(CAR, regen_enabled=True), MIXED_LAP)
    assert without.battery_power.min() == 0
    assert with_regen.time == without.time
    assert with_regen.energy < without.energy
    assert with_regen.battery_power.min() >= -CAR.regen_power_limit


# --- Configuration -------------------------------------------------------------


def test_config_lists_placeholders_and_rulebook_checks():
    assert {"mass", "mu", "ClA", "CdA"} <= set(CAR.placeholders)
    assert "gravity" not in CAR.placeholders
    assert set(CAR.verify_in_rulebook) == {"battery_power_limit", "endurance_distance"}


def test_config_rejects_a_wrong_unit(tmp_path):
    from lapsim.car import DEFAULT_CAR

    bad = tmp_path / "car.yaml"
    bad.write_text(DEFAULT_CAR.read_text().replace("unit: kW", "unit: W"))
    with pytest.raises(ValueError, match="must be in kW"):
        load_car(bad)
