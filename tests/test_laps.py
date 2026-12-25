"""Stage 2: the sample tracks and the lap command."""

import math

import numpy as np
import pytest

from lapsim.car import load_car
from lapsim.cli import SAMPLE_TRACKS, endurance_energy, main
from lapsim.solver import corner_speed, simulate
from lapsim.track import load_track

CAR = load_car()


@pytest.mark.parametrize("name", SAMPLE_TRACKS)
def test_sample_tracks_respect_limits_and_converge(name):
    track = load_track(name)
    lap = simulate(CAR, track)
    assert np.all(np.isfinite(lap.speed)) and np.all(lap.speed[1:] > 0)
    assert lap.battery_power.max() <= CAR.battery_power_limit * (1 + 1e-6)
    assert lap.grip_use.max() <= 1 + 1e-6
    assert lap.speed.max() <= CAR.top_speed * (1 + 1e-9)
    if track.closed:
        assert lap.speed[0] == pytest.approx(lap.speed[-1], abs=1e-6)
    fine = simulate(CAR, track, step=0.125)
    assert abs(lap.time - fine.time) / fine.time < 2e-3


def test_skidpad_is_steady_and_just_below_corner_speed():
    track = load_track("skidpad")
    lap = simulate(CAR, track)
    limit = float(corner_speed(CAR, 1 / track.segments[0][1]))
    assert np.ptp(lap.speed) < 1e-6
    assert 0.99 * limit < lap.speed[0] <= limit


def test_acceleration_starts_from_rest():
    track = load_track("acceleration")
    lap = simulate(CAR, track)
    assert track.length == 75
    assert lap.speed[0] == 0
    # Always gaining speed until the motor reaches its maximum speed, then holding it.
    at_top = np.isclose(lap.speed, CAR.top_speed, rtol=1e-9)
    assert np.all(np.diff(lap.speed)[~at_top[1:]] > 0)
    assert np.all(at_top[np.argmax(at_top) :]) or not at_top.any()


def test_autocross_turns_through_one_full_circle():
    track = load_track("autocross")
    turning = sum(length / radius for length, radius in track.segments)
    assert math.degrees(turning) == pytest.approx(360, abs=0.5)
    assert "INVENTED" in track.note


def test_energy_balance_on_autocross():
    """Energy put in at the wheels equals energy lost to drag, rolling and brakes over a lap."""
    lap = simulate(CAR, load_track("autocross"))
    ds = lap.length / len(lap.force)
    into_wheels = lap.energy * CAR.drivetrain_efficiency
    lost = sum(CAR.resistance(v) for v in lap.mean_speed) * ds
    braked = -lap.force[lap.force < 0].sum() * ds
    assert into_wheels == pytest.approx(lost + braked, rel=1e-6)


def test_endurance_energy_scales_with_distance():
    track = load_track("autocross")
    lap = simulate(CAR, track)
    assert endurance_energy(CAR, lap) == pytest.approx(lap.energy * 22_000 / track.length)


def test_lap_command_writes_files_and_warns(tmp_path, capsys):
    main(["lap", "--out", str(tmp_path)])
    text = capsys.readouterr().out
    assert "PLACEHOLDER" in text and all(name in text for name in CAR.placeholders)
    for name in SAMPLE_TRACKS:
        assert (tmp_path / f"lap_{name}.png").stat().st_size > 10_000
        assert (tmp_path / f"lap_{name}.csv").exists()


def test_bad_track_file_is_rejected(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("# closed: yes\nlength_m,radius_m\n10,0\n")
    with pytest.raises(ValueError, match="segment 1"):
        load_track(bad)
