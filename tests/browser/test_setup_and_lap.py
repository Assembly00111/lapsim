"""Setup and Lap screens in a real browser."""

import re
import subprocess
import sys

import pytest
import yaml
from conftest import ROOT

from lapsim.car import load_car
from lapsim.solver import simulate
from lapsim.track import SAMPLE_TRACKS, load_track


def changed(**values):
    """car.yaml with some values replaced."""
    config = yaml.safe_load((ROOT / "car.yaml").read_text())
    for name, value in values.items():
        config[name] |= {"value": value, "source": "test"}
    return config


SETUPS = {
    "baseline": changed(),
    "big wings": changed(ClA=4.2, CdA=1.7, mass=301),
    "no wings, heavy": changed(ClA=0, CdA=0.7, mass=345, mu=1.2),
    "all-wheel drive with regen": changed(driven_axle_share=1.0, mu=1.75, motor_max_torque=260, regen_enabled=True, mass=262.5),
}


@pytest.mark.parametrize("name", SETUPS)
def test_browser_matches_command_line(site, tmp_path, name):
    car_file = tmp_path / "car.local.yaml"
    car_file.write_text(yaml.safe_dump(SETUPS[name]))
    site.open("setup")
    site.upload("#import-file", f"{name}.yaml", car_file.read_text())
    site.page.wait_for_selector("#setup-notice:has-text('Imported')")
    site.go("lap")
    for track in ("autocross", "skidpad", "acceleration"):
        site.page.select_option("#track-select", track)
        site.settled("lap")
        site.page.wait_for_selector(f"#screen-lap .results:has-text('{load_track(track).name}')")
        word = "Run" if track == "acceleration" else "Lap"
        time, energy = site.value(f"{word} time"), site.value(f"Energy per {word.lower()}")

        exact = simulate(load_car(car_file), load_track(track))
        assert time == pytest.approx(exact.time, rel=1e-4)
        assert energy == pytest.approx(exact.energy, rel=1e-4)

        # And the command itself, to the digits it prints.
        command = [sys.executable, "-m", "lapsim", "lap", "--car", car_file, "--track", track, "--out", tmp_path]
        printed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True).stdout
        assert float(re.search(r"(?:lap|run) time\s+([\d.]+) s", printed)[1]) == round(time, 3)
        assert float(re.search(r"battery energy\s+([\d.]+) kWh", printed)[1]) == pytest.approx(energy / 3.6e6, abs=5.1e-5)
    site.check()


def test_screens_look_right(sized_site):
    sized_site.open("setup")
    assert sized_site.page.locator("h1").bounding_box()["y"] > 0  # not hidden under the bar
    sized_site.shot("setup")
    sized_site.check()
    sized_site.go("lap")
    sized_site.settled("lap")
    sized_site.shot("lap-speed")
    sized_site.page.check("input[value=limit]")
    sized_site.shot("lap-limit")
    sized_site.check()


def test_works_at_the_root_too(open_site):
    site = open_site(path="")
    site.open("lap")
    site.settled("lap")
    site.check()


def test_editing_a_value(site):
    page = site.open("setup")
    assert "in use: 16" in page.inner_text("#warning")
    row = page.locator("[data-field=mass]")
    assert row.locator(".badge").inner_text() == "Placeholder"
    row.locator("input").fill("281.5")
    row.locator("input").press("Tab")
    assert row.locator(".badge").inner_text() == "User-entered"
    assert "in use: 15" in page.inner_text("#warning")

    # Confirming a placeholder that happens to be right.
    page.locator("[data-field=mu] input").press("Enter")
    assert page.locator("[data-field=mu] .badge").inner_text() == "User-entered"

    # Regen is a switch and counts as an edit too.
    page.locator("[data-field=regen_enabled] input").check()
    assert page.locator("[data-field=regen_enabled] .badge").inner_text() == "User-entered"

    page.reload()
    site.wait_ready()
    assert page.locator("[data-field=mass] input").input_value() == "281.5"
    assert page.locator("[data-field=regen_enabled] input").is_checked()
    assert "in use: 14" in page.inner_text("#warning")
    assert "281" not in page.url
    site.check()


@pytest.mark.parametrize(
    "field, text, message",
    [
        ("mass", "", "Enter a number"),
        ("mass", "heavy", "Enter a number"),
        ("mass", "1,200", "Use a point"),
        ("mass", "-5", "more than zero"),
        ("mass", "0", "more than zero"),
        ("mass", "1e999", "Enter a number"),
        ("CdA", "-0.1", "zero or more"),
        ("drivetrain_efficiency", "85", "at most 1"),
    ],
)
def test_bad_values_are_refused_and_explained(site, field, text, message):
    page = site.open("setup", ready=False)
    row = page.locator(f"[data-field={field}]")
    before = row.locator("input").input_value()
    row.locator("input").fill(text)
    row.locator("input").press("Tab")
    assert message in row.locator(".field-message").inner_text()
    assert f"still using {before}" in row.locator(".field-message").inner_text()
    page.reload()
    assert page.locator(f"[data-field={field}] input").input_value() == before


def test_unusual_value_is_kept_with_a_hint(site):
    page = site.open("setup", ready=False)
    row = page.locator("[data-field=wheel_radius]")
    row.locator("input").fill("23")
    row.locator("input").press("Tab")
    assert "Check the unit" in row.locator(".field-message").inner_text()
    assert row.locator("input").input_value() == "23"


def test_export_and_import(site, tmp_path):
    page = site.open("setup")
    page.locator("#setup-name").fill("Wing v2 / <b>test</b>")
    page.locator("#setup-name").press("Tab")
    page.locator("[data-field=ClA] input").fill("3.25")
    page.locator("[data-field=ClA] input").press("Tab")
    with page.expect_download() as download:
        page.click("#setup-export")
    assert download.value.suggested_filename == "Wing-v2-b-test-b.setup.yaml"
    saved = tmp_path / "exported.yaml"
    download.value.save_as(saved)
    assert load_car(saved).ClA == 3.25  # the command line reads the exported file

    site.upload("#import-file", "exported.yaml", saved.read_text())
    page.wait_for_selector("#setup-notice:has-text('Imported')")
    assert page.locator("#setup-name").input_value() == "Wing v2 / <b>test</b> (2)"
    assert page.locator("[data-field=ClA] input").input_value() == "3.25"
    assert page.locator("[data-field=ClA] .badge").inner_text() == "User-entered"
    site.go("lap")
    site.settled("lap")
    site.check()


@pytest.mark.parametrize("text, message", [("hello", "not a car file"), ("mass: 3", "missing"), ("a: [", "not a valid car file")])
def test_bad_setup_file(site, text, message):
    page = site.open("setup")
    count = page.locator("#setup-select option").count()
    site.upload("#import-file", "broken.yaml", text)
    page.wait_for_selector("#setup-notice.is-error")
    assert message in page.inner_text("#setup-notice")
    assert page.locator("#setup-select option").count() == count
    site.check()


def test_copy_new_and_delete(site):
    page = site.open("setup", ready=False)
    page.on("dialog", lambda dialog: dialog.accept())
    page.click("#setup-copy")
    assert page.locator("#setup-name").input_value() == "Baseline (2)"
    page.click("#setup-new")
    assert page.locator("#setup-select option").count() == 4
    for _ in range(3):
        page.click("#setup-delete")
    assert page.locator("#setup-delete").is_disabled()


def test_uploaded_track(site):
    page = site.open("lap")
    site.settled("lap")
    site.upload("#track-file", "l-shape.csv", "# closed: yes\nlength_m,radius_m\n30,inf\n15.70796,10\n30,inf\n")
    page.wait_for_selector("#lap-notice:has-text('Added')")
    page.wait_for_selector("#map-gap:not([hidden])")
    gap = page.inner_text("#map-gap")
    assert "end 56.6\u00a0m from where they start" in gap and "90°" in gap
    assert site.page.locator("[data-name='Endurance energy']").count() == 0
    site.shot("lap-not-closed")
    page.reload()
    site.wait_ready()
    site.settled("lap")
    assert page.locator("#track-select option:checked").inner_text() == "l-shape"
    page.click("#track-remove")
    site.settled("lap")
    assert page.locator("#track-select option").count() == len(SAMPLE_TRACKS)
    site.check()


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "header row"),
        ("a,b\n1,2\n", "header row"),
        ("# closed: yes\nlength_m,radius_m\n10,abc\n", "segment 1 needs a number"),
        ("# closed: yes\nlength_m,radius_m\n10,5\n10", "segment 2 needs a number"),
        ("length_m,radius_m\n10,5\n", "# closed: yes"),
        ("# closed: no\nlength_m,radius_m\n99999,inf\n", "too long"),
    ],
)
def test_malformed_track(site, text, message):
    page = site.open("lap")
    site.settled("lap")
    site.upload("#track-file", "broken.csv", text)
    page.wait_for_selector("#lap-notice.is-error")
    assert message in page.inner_text("#lap-notice")
    assert page.locator("#track-select option").count() == len(SAMPLE_TRACKS)
    assert site.value("Lap time") == pytest.approx(35.387, abs=0.001)  # the old result is still right
    site.check()


def test_setup_the_model_cannot_drive(site):
    page = site.open("setup")
    page.locator("[data-field=motor_max_torque] input").fill("0.1")
    page.locator("[data-field=motor_max_torque] input").press("Tab")
    site.go("lap")
    page.wait_for_selector("#lap-notice.is-error")
    assert "cannot keep moving" in page.inner_text("#lap-notice")
    assert page.locator("#screen-lap .results").is_hidden()
    site.check()


def test_loading_progress_and_editing_meanwhile(site):
    page = site.page
    page.route("**/*.wasm", lambda route: (page.wait_for_timeout(700), route.continue_()))
    site.open("setup", ready=False)
    page.wait_for_selector("#engine progress")
    assert "Loading the simulator" in page.inner_text("#engine")
    site.shot("loading")
    page.locator("[data-field=mass] input").fill("300")  # the form works before Python has loaded
    page.locator("[data-field=mass] input").press("Tab")
    site.wait_ready()
    assert page.locator("#engine").is_hidden()
    site.go("lap")
    site.settled("lap")
    site.check()


@pytest.mark.parametrize("missing", ["**/*.wasm", "**/numpy*", "**/model.zip", "**/worker.js"])
def test_failed_load_is_explained_and_can_be_retried(site, missing):
    page = site.page
    page.route(missing, lambda route: route.abort())
    site.open("lap", ready=False)
    page.wait_for_selector("html[data-engine=failed]", state="attached", timeout=20_000)
    assert "could not load" in page.inner_text("#engine")
    if "wasm" in missing:
        assert "pyodide.asm.wasm did not download" in page.inner_text("#engine")
        site.shot("failed")
    page.unroute(missing)
    page.click("#engine-retry")
    site.wait_ready()
    site.settled("lap")


def test_download_that_breaks_off_is_reported(site, server):
    """The server promises more bytes than it sends, like a connection that drops halfway."""
    page = site.page
    page.route("**/*.wasm", lambda route: route.fulfill(
        status=200, headers={"content-type": "application/wasm"}, body=b"\0asm" + b"\0" * 1000))
    site.open("setup", ready=False)
    page.wait_for_selector("html[data-engine=failed]", state="attached", timeout=20_000)
    assert "could not load" in page.inner_text("#engine")


def test_damaged_storage_does_not_break_the_page(site):
    page = site.open("setup")
    for damaged in ("{not json", '{"setups": [{"id": "x"}]}', "[]", "null", '{"setups": 5, "tracks": {}, "choice": 3}'):
        page.evaluate("text => localStorage.setItem('lapsim:v1', text)", damaged)
        page.reload()
        page.wait_for_selector("#setup-select")
        assert page.locator("#setup-select option").count() == 2, damaged
        site.wait_ready()  # a reload halfway through a download is logged as an error by Firefox
    site.check()
