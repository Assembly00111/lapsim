"""Stage 3: sensitivities, the ClA-CdA grid and the package comparison."""

import math
from dataclasses import replace

import numpy as np
import pytest
import yaml

from lapsim.car import DEFAULT_CAR, load_car
from lapsim.cli import main
from lapsim.solver import simulate
from lapsim.study import aero_grid, break_even, grip_loss_to_cancel, per_percent, slopes, with_package
from lapsim.track import load_track

CAR = load_car()
AUTOCROSS = load_track("autocross")
STEP = 0.5  # m; coarse is enough for these checks


@pytest.fixture(scope="module")
def autocross_slopes():
    return slopes(CAR, AUTOCROSS, STEP)


def test_sensitivities_have_the_right_sign(autocross_slopes):
    seconds = {name: value[0] for name, value in per_percent(CAR, autocross_slopes).items()}
    assert seconds["ClA"] < 0 and seconds["mu"] < 0
    assert seconds["CdA"] > 0 and seconds["mass"] > 0


def test_skidpad_sensitivity_matches_closed_form():
    """Without drag, t = 2 pi R / v, so dt/dmu and dt/dClA follow from the corner-speed formula."""
    car = replace(CAR, CdA=0.0, rolling_resistance=0.0)
    track = load_track("skidpad")
    radius = track.segments[0][1]

    def exact_time(mu, ClA):
        need = car.mass / radius - 0.5 * mu * car.air_density * ClA
        return track.length / math.sqrt(mu * car.mass * car.gravity / need)

    result = slopes(car, track, STEP)
    h = 1e-5
    exact_mu = (exact_time(car.mu + h, car.ClA) - exact_time(car.mu - h, car.ClA)) / (2 * h)
    exact_ClA = (exact_time(car.mu, car.ClA + h) - exact_time(car.mu, car.ClA - h)) / (2 * h)
    assert result["mu"][0] == pytest.approx(exact_mu, rel=5e-3)
    assert result["ClA"][0] == pytest.approx(exact_ClA, rel=5e-3)


def test_sensitivities_do_not_depend_on_the_step(autocross_slopes):
    fine = slopes(CAR, AUTOCROSS, STEP / 2)
    for name, (seconds, _) in fine.items():
        assert autocross_slopes[name][0] == pytest.approx(seconds, rel=0.02)


def test_break_even_amounts_really_cancel(autocross_slopes):
    extra = 0.1
    CdA, mass = break_even(autocross_slopes, extra)
    base = simulate(CAR, AUTOCROSS, STEP).time
    gain = base - simulate(replace(CAR, ClA=CAR.ClA + extra), AUTOCROSS, STEP).time
    draggy = simulate(replace(CAR, ClA=CAR.ClA + extra, CdA=CAR.CdA + CdA), AUTOCROSS, STEP).time
    heavy = simulate(replace(CAR, ClA=CAR.ClA + extra, mass=CAR.mass + mass), AUTOCROSS, STEP).time
    assert gain > 0
    assert draggy == pytest.approx(base, abs=0.1 * gain)
    assert heavy == pytest.approx(base, abs=0.1 * gain)


def test_sensitivities_work_for_a_car_without_wings():
    result = slopes(replace(CAR, ClA=0.0), load_track("skidpad"), STEP)
    assert all(math.isfinite(x) for pair in result.values() for x in pair)
    assert result["ClA"][0] < 0


def test_grid_is_monotonic_and_matches_single_runs():
    ClA_values, CdA_values = np.array([1.0, 2.5, 4.0]), np.array([0.8, 1.2, 1.6])
    time, energy = aero_grid(CAR, AUTOCROSS, STEP, ClA_values, CdA_values)
    assert np.all(np.diff(time, axis=1) < 0)  # more downforce is faster
    assert np.all(np.diff(time, axis=0) > 0)  # more drag is slower
    assert np.all(np.diff(energy, axis=0) > 0)  # more drag uses more energy
    assert time[1, 1] == simulate(CAR, AUTOCROSS, STEP).time


def test_package_replaces_aero_and_adds_mass():
    car = with_package(CAR, 3.0, 1.4, 5.0)
    assert (car.ClA, car.CdA, car.mass) == (3.0, 1.4, CAR.mass + 5.0)
    assert "ClA" not in car.placeholders and "mass" in car.placeholders
    with pytest.raises(ValueError):
        with_package(CAR, 3.0, 1.4, -1000.0)


def test_grip_loss_estimate_removes_the_advantage():
    fast, slow = with_package(CAR, 3.5, 1.5, 6), with_package(CAR, 2.5, 1.2, 0)
    slow_time = simulate(slow, AUTOCROSS, STEP).time
    gain = slow_time - simulate(fast, AUTOCROSS, STEP).time
    loss = grip_loss_to_cancel(fast, AUTOCROSS, STEP, gain)
    reduced = simulate(replace(fast, mu=fast.mu * (1 - loss / 100)), AUTOCROSS, STEP).time
    assert reduced == pytest.approx(slow_time, abs=0.1 * gain)


def test_compare_command_names_the_faster_package(capsys):
    better, worse = ["3.0", "1.2", "0"], ["2.0", "1.2", "0"]
    main(["compare", "--a", *better, "--b", *worse, "--track", "autocross"])
    text = capsys.readouterr().out
    assert "Package A is faster" in text and "kWh" in text and "PLACEHOLDER" in text
    main(["compare", "--a", *worse, "--b", *better, "--track", "autocross"])
    assert "Package B is faster" in capsys.readouterr().out
    main(["compare", "--a", *better, "--b", *better, "--track", "autocross"])
    assert "Too close to call" in capsys.readouterr().out


def test_sweep_command_gives_no_break_even_when_downforce_costs_time(tmp_path, capsys):
    # All-wheel drive with plenty of grip: on a straight, downforce only adds rolling resistance.
    config = yaml.safe_load(DEFAULT_CAR.read_text())
    config["mu"]["value"], config["driven_axle_share"]["value"] = 2.5, 1.0
    car_file = tmp_path / "car.yaml"
    car_file.write_text(yaml.safe_dump(config))
    main(["sweep", "--car", str(car_file), "--track", "acceleration", "--step", "1", "--out", str(tmp_path)])
    text = capsys.readouterr().out
    assert "+0.1 m^2 of ClA changes the time by +0.0" in text
    assert "would cancel" not in text


def test_sweep_command_writes_plots_and_warns(tmp_path, capsys):
    main(["sweep", "--step", "2", "--out", str(tmp_path)])
    text = capsys.readouterr().out
    assert "PLACEHOLDER" in text and "s per lap" in text
    for name in ("sensitivity_autocross.png", "aero_map_autocross.png"):
        assert (tmp_path / name).stat().st_size > 10_000
