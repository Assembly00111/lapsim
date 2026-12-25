"""Compare screen in a real browser."""

import re
import subprocess
import sys

import pytest
from conftest import ROOT

from lapsim.car import load_car
from lapsim.solver import simulate
from lapsim.study import with_package
from lapsim.track import load_track


def edit(page, setup_column, field, value):
    box = page.locator(f"#compare-package [data-field={field}] input").nth(setup_column)
    box.fill(str(value))
    box.press("Tab")


def test_compare_matches_command_line(site):
    page = site.open("compare")
    site.settled("compare")
    packages = {"a": (2.2, 1.1, 288), "b": (3.9, 1.65, 299)}
    for column, values in enumerate(packages.values()):
        for field, value in zip(("ClA", "CdA", "mass"), values):
            edit(page, column, field, value)
    base = load_car()
    cars = [with_package(base, ClA, CdA, mass - base.mass) for ClA, CdA, mass in packages.values()]
    for name in ("skidpad", "acceleration", "autocross"):
        page.select_option("#track-select", name)
        site.settled("compare")
        a, b = (simulate(car, load_track(name)) for car in cars)
        word = "Run" if name == "acceleration" else "Lap"
        page.wait_for_selector(f"[data-name='{word} time A'][data-value^='{str(a.time)[:8]}']")
        for letter, lap in (("A", a), ("B", b)):
            assert site.value(f"{word} time {letter}", "compare") == pytest.approx(lap.time, rel=1e-4)
            assert site.value(f"Energy per {word.lower()} {letter}", "compare") == pytest.approx(lap.energy, rel=1e-4)
        page.wait_for_selector("#compare-tracks:not(.is-stale) table")
        assert site.value(f"{name} time", "compare") == pytest.approx(b.time - a.time, abs=1e-6)
        assert page.inner_text("#verdict").startswith("B is" if b.time < a.time else "A is")

    command = [sys.executable, "-m", "lapsim", "compare", "--track", "autocross", "--a", "2.2", "1.1", "-2", "--b", "3.9", "1.65", "9"]
    printed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True).stdout
    change = float(re.search(r"time \(s\).*B - A ([+-][\d.]+)", printed)[1])
    assert change == round(site.value("Lap time change", "compare"), 3)
    loss = re.search(r"about ([\d.]+)% less mu", printed)[1]
    assert f"about {loss}% lower" in page.inner_text("#grip-loss")
    parts = [site.value(part, "compare") for part in ("corners", "braking", "accelerating")]
    assert sum(parts) == pytest.approx(change, abs=6e-4)
    site.check()


def test_compare_looks_right(sized_site):
    page = sized_site.open("compare")
    sized_site.settled("compare")
    page.wait_for_selector("#compare-tracks:not(.is-stale) table")
    assert "in “Baseline”" in page.inner_text("#warning") and "in “Example: bigger wings”" in page.inner_text("#warning")
    sized_site.shot("compare")
    page.select_option("#track-select", "acceleration")
    sized_site.settled("compare")
    page.wait_for_selector("#verdict:has-text('A is')")
    sized_site.shot("compare-acceleration")
    sized_site.check()


def test_same_setup_twice_then_copy(site):
    page = site.open("compare")
    site.settled("compare")
    page.select_option("#compare-b", label="Baseline")
    page.wait_for_selector("#compare-copy")
    assert page.locator("#screen-compare .results").is_hidden()
    page.click("#compare-copy")
    site.settled("compare")
    assert page.inner_text("#verdict") == "Too close to call"
    edit(page, 1, "ClA", 3)
    page.wait_for_selector("#verdict:has-text('B is')")
    site.settled("compare")
    page.reload()
    site.wait_ready()
    site.settled("compare")
    assert page.locator("#compare-b option:checked").inner_text() == "Baseline, changed"
    assert page.inner_text("#verdict").startswith("B is")
    assert page.locator("#compare-package input").nth(1).input_value() == "3"
    site.check()


def test_bad_value_on_compare(site):
    page = site.open("compare")
    site.settled("compare")
    before = page.inner_text("#verdict")
    edit(page, 1, "CdA", "abc")
    assert "Enter a number" in page.inner_text("#compare-package")
    assert page.inner_text("#verdict") == before
    edit(page, 1, "CdA", 1.4)
    page.wait_for_selector(f"#verdict:not(:has-text('{before}'))")
    site.check()


def test_strange_setup_names_are_shown_as_text(site):
    page = site.open("setup")
    page.locator("#setup-name").fill("<img src=x onerror=alert(1)> & <b>bold</b>")
    page.locator("#setup-name").press("Tab")
    site.go("compare")
    site.settled("compare")
    assert "<img src=x onerror" in page.locator("#compare-chart .legend").first.text_content()
    assert page.locator("#screen-compare img").count() == 0
    site.check()


def test_quick_edits_end_on_the_last_value(site):
    """Several edits while the model is busy: the result shown belongs to the last one."""
    page = site.open("compare")
    for value in (2.6, 2.8, 3.0, 3.2, 3.4):
        edit(page, 1, "ClA", value)
    base = load_car()
    exact = simulate(with_package(base, 3.4, 1.5, 6), load_track("autocross")).time
    page.wait_for_selector(f"[data-name='Lap time B'][data-value^='{str(exact)[:8]}']")
    site.settled("compare")
    site.check()
