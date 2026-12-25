"""Tracks screen in a real browser: built-in tracks, building, GPS logs and pictures."""

import json
import re

import pytest
from pictures import gps, gpx, outline, picture, png

from lapsim.car import load_car
from lapsim.solver import simulate
from lapsim.track import SAMPLE_TRACKS, load_track, parse_track

AUTOCROSS = load_track("autocross")
EXACT = simulate(load_car(), AUTOCROSS).time


def upload(page, selector, name, data):
    page.set_input_files(selector, {"name": name, "mimeType": "application/octet-stream", "buffer": data})


def draft_ready(page):
    page.wait_for_selector("#draft:not([hidden]):not(.is-stale) #draft-save:not([disabled])")


def saved_track(page):
    """The text of the track saved last."""
    return json.loads(page.evaluate("localStorage.getItem('lapsim:v1')"))["tracks"][-1]["text"]


def lap_time_after_saving(site):
    site.page.click("#draft-save")
    site.page.click("#tracks-notice a")
    site.settled("lap")
    return site.value("Lap time")


def click_picture(page, at):
    """Click a pixel of the 900 x 800 picture."""
    box = page.locator("#picture-canvas").bounding_box()
    page.locator("#picture-canvas").click(position={"x": at[0] * box["width"] / 900, "y": at[1] * box["height"] / 800})


def test_every_built_in_track_can_be_chosen(site):
    page = site.open("tracks")
    assert page.locator("#track-select option").count() == len(SAMPLE_TRACKS)
    for name in SAMPLE_TRACKS:
        page.select_option("#track-select", name)
        page.wait_for_selector(f"#shape-map[data-track={name}]")
        track = load_track(name)
        assert page.inner_text("#track-facts").startswith(track.name)
        assert ("not a real circuit" in page.inner_text("#track-facts")) == ("INVENTED" in track.note)
    page.select_option("#track-select", "endurance")
    site.go("lap")
    site.settled("lap")
    page.wait_for_selector("#screen-lap .results:has-text('Invented endurance')")
    assert site.value("Lap time") == pytest.approx(simulate(load_car(), load_track("endurance")).time, rel=1e-4)
    with_file = page.locator("#track-download")
    site.go("tracks")
    with page.expect_download() as download:
        with_file.click()
    assert parse_track(open(download.value.path()).read(), "x") == load_track("endurance")
    site.check()


def test_build_from_pieces(site):
    page = site.open("tracks")
    page.click("#way-pieces")
    draft_ready(page)
    assert "closed lap" in page.inner_text("#draft-facts")
    page.click("#add-right")
    page.wait_for_selector("#draft-facts:has-text('marked as a lap, but it ends')")
    page.click("#close-loop")
    page.wait_for_selector("#draft-notice:has-text('to lead back to the start')")
    page.wait_for_selector("#draft-facts:has-text('closed lap')")
    assert page.locator(".pieces tbody tr").count() > 5

    # A bad number is explained and cannot be saved.
    size = page.locator(".pieces tbody tr").first.locator("input").first
    size.fill("-3")
    size.press("Tab")
    page.wait_for_selector("#draft-notice.is-error:has-text('Piece 1, length')")
    assert page.locator("#draft").is_hidden()
    size.fill("60")
    size.press("Tab")
    draft_ready(page)

    page.fill("#draft-name", "Test pad <b>1</b>")
    page.locator("#draft-name").press("Tab")
    page.check("#draft-endurance")
    draft_ready(page)
    time = lap_time_after_saving(site)
    assert time == pytest.approx(simulate(load_car(), parse_track(saved_track(page), "x")).time, rel=1e-4)
    assert page.locator("[data-name='Endurance energy']").count() == 1
    page.reload()
    site.wait_ready()
    site.settled("lap")
    assert page.locator("#track-select option:checked").inner_text() == "Test pad <b>1</b>"
    site.check()


def test_change_a_copy_of_a_built_in_track(site):
    page = site.open("tracks")
    page.click("#way-pieces")
    page.click("#copy-track")
    page.wait_for_selector("#draft-facts:has-text('663 m')")
    draft_ready(page)
    assert page.locator(".pieces tbody tr").count() == len(AUTOCROSS.segments)
    assert page.input_value("#draft-name") == "Invented autocross, changed"
    assert lap_time_after_saving(site) == pytest.approx(EXACT, rel=1e-3)
    site.check()


def test_gps_log(site):
    page = site.open("tracks")
    page.click("#way-gps")
    upload(page, "#gps-file", "Test day.gpx", gpx(*gps(*outline(AUTOCROSS), laps=4, noise=0.2)).encode())
    draft_ready(page)
    assert re.search(r"Found \d similar laps", page.inner_text("#gps-note"))
    assert page.locator("#gps-lap option").count() >= 3
    assert page.input_value("#draft-name") == "Test day"
    page.hover("#way-gps")
    colours = page.evaluate("(({color, backgroundColor}) => [color, backgroundColor])(getComputedStyle(document.querySelector('#way-gps')))")
    assert colours[0] != colours[1] and colours == ["rgb(255, 255, 255)", "rgb(34, 49, 64)"]
    site.shot("tracks-gps")
    assert lap_time_after_saving(site) == pytest.approx(EXACT, rel=0.04)
    # Neither the log nor its coordinates are kept.
    assert "trkpt" not in page.evaluate("JSON.stringify(localStorage)")
    site.check()


@pytest.mark.parametrize("name, data, message", [
    ("notes.csv", b"a,b\n1,2\n", "latitude and longitude"),
    ("broken.gpx", b"<gpx><trk>", "not a readable GPX"),
    ("photo.gpx", bytes(range(256)) * 20, "latitude and longitude"),
])
def test_bad_gps_file(site, name, data, message):
    page = site.open("tracks")
    page.click("#way-gps")
    upload(page, "#gps-file", name, data)
    page.wait_for_selector("#draft-notice.is-error")
    assert message in page.inner_text("#draft-notice")
    site.check()


def test_picture_by_length(sized_site):
    site = sized_site
    page = site.open("tracks")
    site.shot("tracks")
    page.click("#way-picture")
    image, metres, _ = picture(*outline(AUTOCROSS), markers=(0, 900))
    upload(page, "#picture-file", "Lap map.png", png(image))
    page.wait_for_selector("#picture-note:has-text('Found a closed line')")
    assert "bridges 2 covered places" in page.inner_text("#picture-note")
    assert "Enter the track length" in page.inner_text("#draft-notice")
    page.fill("#picture-length", "662.5")
    page.locator("#picture-length").press("Tab")
    draft_ready(page)
    assert f"{metres:.2f}" in page.inner_text("#draft-facts")
    site.shot("tracks-picture")
    site.check()
    assert lap_time_after_saving(site) == pytest.approx(EXACT, rel=0.03)
    stored = page.evaluate("JSON.stringify(localStorage)")
    assert len(stored) < 100_000 and "base64" not in stored  # the picture is not kept
    site.check()


def test_photo_with_a_click_and_a_scale(site):
    page = site.open("tracks")
    page.click("#way-picture")
    image, metres, line = picture(*outline(AUTOCROSS), kind="photo")
    upload(page, "#picture-file", "satellite.png", png(image))
    page.wait_for_selector("#picture-note:has-text('trace it by hand')")
    click_picture(page, line[300])
    page.wait_for_selector("#picture-note:has-text('Found a closed line')")
    page.check("input[name=picture-tool][value=marks]")
    click_picture(page, (100, 780))
    click_picture(page, (500, 780))
    page.fill("#picture-distance", f"{400 * metres:.1f}")
    page.locator("#picture-distance").press("Tab")
    draft_ready(page)
    assert lap_time_after_saving(site) == pytest.approx(EXACT, rel=0.06)
    site.check()


def test_trace_by_hand(site):
    page = site.open("tracks")
    page.click("#way-picture")
    image, metres, line = picture(*outline(AUTOCROSS))
    image[:] = 200 + image // 8  # so faint that nothing is found by itself
    upload(page, "#picture-file", "faint.png", png(image))
    page.wait_for_selector("#picture-note:not(:has-text('Looking'))")
    page.check("input[name=picture-tool][value=hand]")
    for i in range(0, len(line), 45):
        click_picture(page, line[i])
        if i == 45:
            assert "2 so far" in page.inner_text("#draft-notice")
    page.fill("#picture-length", "662.5")
    page.locator("#picture-length").press("Tab")
    draft_ready(page)
    made = lap_time_after_saving(site)
    assert made == pytest.approx(EXACT, rel=0.05)
    site.go("tracks")
    for _ in range(100):
        page.click("#picture-undo")
    page.wait_for_selector("#draft-notice:has-text('0 so far')")
    site.check()


def test_file_that_is_not_a_picture(site):
    page = site.open("tracks")
    page.click("#way-picture")
    upload(page, "#picture-file", "notes.png", b"not a picture")
    page.wait_for_selector("#draft-notice.is-error:has-text('cannot open it as a picture')")
    upload(page, "#picture-file", "blank.png", png(picture(*outline(AUTOCROSS))[0] * 0 + 255))
    page.wait_for_selector("#picture-note:has-text('No line was found')")
    site.check()
