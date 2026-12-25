"""Sensitivity screen in a real browser."""

import re
import subprocess
import sys

import numpy as np
import pytest
from conftest import ROOT

from lapsim.car import load_car
from lapsim.solver import simulate
from lapsim.study import PARAMETERS, aero_grid, per_percent, slopes
from lapsim.track import load_track


def finish(site):
    """Run the study and wait for the map."""
    site.page.click("#study-run")
    site.page.wait_for_selector("#aero-maps:not([hidden])", timeout=90_000)
    site.page.wait_for_selector("#study-run")
    site.page.wait_for_selector("#energy-map .contourlayer", state="attached")


@pytest.mark.parametrize("name", ["autocross", "acceleration"])
def test_study_matches_command_line(site, tmp_path, name):
    # The command takes a while, so it runs next to the browser.
    command = subprocess.Popen(
        [sys.executable, "-m", "lapsim", "sweep", "--track", name, "--out", tmp_path], cwd=ROOT, stdout=subprocess.PIPE, text=True)
    page = site.open("sensitivity")
    page.select_option("#track-select", name)
    finish(site)
    car, track = load_car(), load_track(name)
    exact = per_percent(car, slopes(car, track, 0.25))
    for parameter in PARAMETERS:
        seconds, joules = exact[parameter]
        assert site.value(f"{parameter} seconds", "sensitivity") == pytest.approx(seconds, rel=1e-4, abs=1e-8)
        assert site.value(f"{parameter} energy", "sensitivity") == pytest.approx(joules, rel=1e-4, abs=1e-3)

    drawn = page.evaluate("(({x, y, z}) => ({x, y, z}))(document.querySelector('#time-map').data[0])")
    assert drawn["x"] == pytest.approx(np.linspace(0, 5, 11))
    assert drawn["y"] == pytest.approx(np.linspace(0.4, 2.4, 9))
    corners = [(0, 0), (0, 10), (8, 0), (8, 10), (4, 5)]
    for row, column in corners:  # the map's coarser step must not matter at the precision shown
        time, _ = aero_grid(car, track, 0.25, [drawn["x"][column]], [drawn["y"][row]])
        change = time[0, 0] - simulate(car, track).time
        assert drawn["z"][row][column] == pytest.approx(change, abs=0.01)

    printed = command.communicate(timeout=90)[0]
    assert command.returncode == 0
    for parameter in PARAMETERS:
        found = re.search(rf"^  {parameter}\s+\S+\s+([+-][\d.]+)\s+([+-][\d.]+)", printed, re.M)
        assert float(found[1]) == pytest.approx(site.value(f"{parameter} seconds", "sensitivity"), abs=5.1e-5)
        assert float(found[2]) == pytest.approx(site.value(f"{parameter} energy", "sensitivity") / 3600, abs=0.051)
    text = page.inner_text("#break-even").replace("\u00a0", " ")
    if name == "autocross":
        CdA, mass = re.search(r"Alone, ([\d.]+) m\^2 more CdA or ([\d.]+) kg", printed).groups()
        assert f"about {float(CdA):.2f} m² more CdA or about {mass} kg more mass would cancel that" in text
    else:
        assert "does not save a useful amount of time (−0.001 s per run)" in text
    site.check()


def test_sensitivity_looks_right(sized_site):
    page = sized_site.open("sensitivity")
    page.click("#study-run")
    page.wait_for_selector("#screen-sensitivity table")
    sized_site.shot("sensitivity-running")
    page.wait_for_selector("#aero-maps:not([hidden])", timeout=90_000)
    page.wait_for_selector("#energy-map .contourlayer", state="attached")
    assert page.locator("#aero-maps .legend").count() == 0
    sized_site.shot("sensitivity")
    sized_site.check()


def test_cancel_and_carry_on(site):
    page = site.open("sensitivity")
    page.click("#study-run")
    page.wait_for_selector("#study-progress span:text-matches('[1-9][0-9] of 104')", timeout=30_000)
    assert "s left" in page.inner_text("#study-progress")
    page.click("#study-cancel")
    assert "Cancelled" in page.inner_text("#sensitivity-notice")
    assert page.locator("#study-progress").is_hidden() and page.locator("#aero-maps").is_hidden()
    assert page.locator("#screen-sensitivity .effects").is_visible()  # what was finished stays
    page.wait_for_timeout(1500)
    assert page.locator("#aero-maps").is_hidden()  # it really stopped
    page.select_option("#track-select", "skidpad")
    assert "before your last change" in page.inner_text("#sensitivity-notice")
    finish(site)
    assert page.inner_text("#sensitivity-notice") == ""
    site.check()


def test_change_while_running_stops_the_study(site):
    page = site.open("sensitivity")
    page.click("#study-run")
    page.wait_for_selector("#study-progress span:text-matches('[5-9] of 104|[1-9][0-9] of 104')", timeout=30_000)
    page.select_option("#track-select", "acceleration")
    assert "the study stopped" in page.inner_text("#sensitivity-notice")
    finish(site)
    assert "Acceleration" in page.inner_text("#screen-sensitivity .results")
    site.check()


def test_study_continues_while_another_screen_is_open(site):
    page = site.open("sensitivity")
    page.select_option("#track-select", "skidpad")
    page.click("#study-run")
    page.wait_for_selector("#study-progress:not([hidden])")
    site.go("lap")
    site.settled("lap")
    site.go("sensitivity")
    page.wait_for_selector("#aero-maps:not([hidden])", timeout=60_000)
    box = page.locator("#time-map .plot-container").bounding_box()
    assert box["width"] > 400
    # Changing a value makes the shown results out of date.
    site.go("setup")
    page.locator("[data-field=mass] input").fill("275")
    page.locator("[data-field=mass] input").press("Tab")
    site.go("sensitivity")
    page.wait_for_selector("#screen-sensitivity .results.is-stale")
    assert "before your last change" in page.inner_text("#sensitivity-notice")
    site.check()


def test_car_outside_the_usual_map_range(site):
    page = site.open("setup")
    for field, value in (("ClA", "-0.4"), ("CdA", "0.3")):
        page.locator(f"[data-field={field}] input").fill(value)
        page.locator(f"[data-field={field}] input").press("Tab")
    site.go("sensitivity")
    page.select_option("#track-select", "skidpad")
    finish(site)
    x, y = page.evaluate("(({x, y}) => [x, y])(document.querySelector('#time-map').data[0])")
    assert x[0] < -0.4 < x[-1] and 0 < y[0] < 0.3 < y[-1]
    site.check()


def test_study_that_cannot_run(site):
    page = site.open("setup")
    page.locator("[data-field=motor_max_torque] input").fill("0.1")
    page.locator("[data-field=motor_max_torque] input").press("Tab")
    site.go("sensitivity")
    page.click("#study-run")
    page.wait_for_selector("#sensitivity-notice.is-error")
    assert "cannot keep moving" in page.inner_text("#sensitivity-notice")
    assert page.locator("#study-run").is_visible()
    site.check()
