"""The bridge used by the website, without a browser."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from lapsim import web
from lapsim.car import UNITS, load_car, parse_car
from lapsim.solver import simulate
from lapsim.track import load_track, parse_track

ROOT = Path(__file__).resolve().parent.parent
DEFAULTS = web.defaults()
BASE, EXAMPLE = DEFAULTS["setups"]
AUTOCROSS = {"track_text": DEFAULTS["tracks"][0]["text"], "track_name": "autocross"}


def call(op, **args):
    return json.loads(web.handle(json.dumps({"op": op, "args": args})))


def test_model_and_bridge_do_not_need_matplotlib():
    code = "import sys; sys.modules['matplotlib'] = None; import lapsim.web, lapsim.study"
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)


def test_every_car_value_has_a_field():
    assert [f["name"] for f in DEFAULTS["fields"]] and set(web.FIELDS) == set(UNITS)
    assert {f["group"] for f in DEFAULTS["fields"]} == {"Aero", "Mass", "Tyres", "Powertrain", "Battery"}
    for setup in DEFAULTS["setups"]:
        for f in DEFAULTS["fields"]:
            if f["usual"]:
                assert f["usual"][0] <= setup[f["name"]]["value"] <= f["usual"][1], f["name"]


def test_lap_equals_the_model():
    got = call("lap", setup=BASE, **AUTOCROSS)["result"]
    exact = simulate(load_car(), load_track("autocross"))
    assert (got["time"], got["energy"]) == (exact.time, exact.energy)
    assert got["speed"] == pytest.approx(exact.speed, abs=1e-5)
    assert sum(got["limitShares"]) == pytest.approx(1)
    assert "mu" in got["placeholders"]


def test_compare_adds_up():
    got = call("compare", setup_a=BASE, setup_b=EXAMPLE, **AUTOCROSS)["result"]
    a, b = got["laps"]
    difference = b["time"] - a["time"]
    assert got["faster"] == 1 and difference < 0
    assert got["gained"][-1] == pytest.approx(difference, abs=1e-5)
    assert sum(got["parts"].values()) == pytest.approx(difference)
    assert got["parts"]["corners"] < 0  # more downforce is faster in corners
    assert 0 < got["gripLoss"] < 20
    same = call("compare", setup_a=BASE, setup_b=BASE, **AUTOCROSS)["result"]
    assert same["faster"] is None and same["gripLoss"] is None


def test_drag_alone_costs_time_mainly_while_accelerating():
    draggy = json.loads(json.dumps(BASE))
    draggy["CdA"]["value"] = 1.8
    parts = call("compare", setup_a=BASE, setup_b=draggy, **AUTOCROSS)["result"]["parts"]
    assert parts["accelerating"] > 0
    assert parts["accelerating"] > abs(parts["corners"])


def test_grip_loss_is_missing_when_grip_does_not_matter():
    grippy, draggy = json.loads(json.dumps([BASE, EXAMPLE]))
    for setup in (grippy, draggy):
        setup["mu"]["value"] = 5
    straight = "# closed: no\nlength_m,radius_m\n75,inf\n"
    got = call("compare", setup_a=grippy, setup_b=draggy, track_text=straight, track_name="s")["result"]
    assert got["faster"] == 0 and got["gripLoss"] is None


def test_sensitivity_and_map_match_the_study_code():
    got = {p: call("sensitivity", setup=BASE, parameter=p, **AUTOCROSS)["result"] for p in ("ClA", "CdA", "mass", "mu")}
    assert got["ClA"]["seconds"] < 0 < got["CdA"]["seconds"]
    CdA, mass = call("cancels", slope={p: r["slope"] for p, r in got.items()}, extra_ClA=0.1)["result"]
    assert CdA > 0 and mass > 0
    point = call("map_point", setup=BASE, ClA=2.5, CdA=1.2, step=0.25, **AUTOCROSS)["result"]
    assert point["time"] == simulate(load_car(), load_track("autocross")).time


def test_setup_survives_export_and_import(tmp_path):
    setup = json.loads(json.dumps(BASE))
    setup["name"] = "Wing v2: test"
    setup["mass"] = {"value": 281.5, "unit": "kg", "source": "user-entered"}
    text = call("write_setup", setup=setup)["result"]
    assert call("read_setup", text=text, name="file")["result"] == setup
    (tmp_path / "car.local.yaml").write_text(text)  # the command line reads the same file
    car = load_car(tmp_path / "car.local.yaml")
    assert car.mass == 281.5 and "mass" not in car.placeholders


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "not a car file"),
        ("just words", "not a car file"),
        ("a: [1", "not a valid car file"),
        ("mass: 3", "missing"),
        ("!!python/object/apply:os.system ['true']", "not a valid car file"),
    ],
)
def test_bad_setup_files_are_explained(text, message):
    assert message in call("read_setup", text=text, name="bad.yaml")["error"]


def test_out_of_range_value_is_rejected():
    for name, value in (("mass", -5), ("mass", "heavy"), ("mass", None), ("drivetrain_efficiency", 85), ("mu", 0)):
        setup = json.loads(json.dumps(BASE))
        setup[name]["value"] = value
        assert name in call("lap", setup=setup, **AUTOCROSS)["error"]


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "header row"),
        ("# closed: yes\nlength,radius\n1,2\n", "header row"),
        ("# closed: yes\nlength_m,radius_m\n", "no segments"),
        ("# closed: yes\nlength_m,radius_m\n10,abc\n", "segment 1 needs a number"),
        ("# closed: yes\nlength_m,radius_m\n10,5\n10\n", "segment 2 needs a number"),
        ("# closed: yes\nlength_m,radius_m\n-10,5\n", "segment 1 has a bad"),
        ("length_m,radius_m\n10,5\n", "closed: yes"),
        ("# closed: no\n# start_speed: fast\nlength_m,radius_m\n10,5\n", "start_speed"),
        ("# closed: no\nlength_m,radius_m\n40000,inf\n", "too long"),
        ("\x89PNG\x00\x01", "header row"),
    ],
)
def test_bad_track_files_are_explained(text, message):
    assert message in call("read_track", text=text, name="bad.csv")["error"]


def test_track_saved_by_a_spreadsheet_still_loads():
    text = '\ufeff# closed: yes,\r\n"# note: a, b",\r\nlength_m,radius_m\r\n"40","inf"\r\n15.7,10\r\n,\r\n'
    track = parse_track(text, "sheet")
    assert track.closed and track.note == "a, b" and len(track.segments) == 2 and track.name == "sheet"


def test_outline_draws_what_the_file_says():
    square = "# closed: yes\nlength_m,radius_m\n" + "30,inf\n15.70796,10\n" * 4
    x, y = parse_track(square, "square").outline(0.25)
    assert np.hypot(x[-1], y[-1]) < 0.01 and max(x) - min(x) == pytest.approx(50, abs=0.05)
    assert call("lap", setup=BASE, track_text=square, track_name="square")["result"]["map"]["closes"]

    open_shape = "# closed: yes\nlength_m,radius_m\n30,inf\n15.70796,10\n30,inf\n"
    shape = call("lap", setup=BASE, track_text=open_shape, track_name="L")["result"]["map"]
    assert not shape["closes"] and shape["gap"] == pytest.approx(np.hypot(40, 40), abs=0.1)
    assert shape["angle"] == pytest.approx(90, abs=0.01)
    for name in ("autocross", "skidpad"):
        gap, angle = load_track(name).closing_error(0.25)
        assert gap < 0.1 and angle < 0.5


def test_parse_car_ignores_only_the_name():
    parse_car(BASE)
    with pytest.raises(ValueError, match="unknown colour"):
        parse_car(BASE | {"colour": "red"})
