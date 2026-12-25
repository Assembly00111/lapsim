"""Tracks made from pieces, GPS logs and pictures, checked against tracks that are known."""

import base64
import json
import math

import numpy as np
import pytest
from pictures import gps, gpx, outline, picture
from PIL import Image

from lapsim import vision, web
from lapsim.car import load_car
from lapsim.solver import simulate
from lapsim.trace import closing_segments, find_laps, read_gps, segments_from_points
from lapsim.track import SAMPLE_TRACKS, Track, load_track, parse_track
from lapsim.vision import find_line, label, thin

CAR = load_car()
AUTOCROSS = load_track("autocross")
EXACT = simulate(CAR, AUTOCROSS, 0.5).time


def call(op, **args):
    return json.loads(web.handle(json.dumps({"op": op, "args": args})))


def time_of(segments, closed=True):
    return simulate(CAR, Track("t", tuple(segments), closed), 0.5).time


# --- built-in tracks ---


def test_built_in_tracks_close_and_say_they_are_invented():
    names = set()
    for name in SAMPLE_TRACKS:
        track = load_track(name)
        names.add(track.name)
        if track.closed:
            gap, angle = track.closing_error(0.25)
            assert gap < 0.1 and angle < 0.2, name
        if "autocross" in name or name == "endurance":
            assert "INVENTED" in track.note and "not a real circuit" in track.note
            assert track.name.startswith("Invented")
    assert len(names) == len(SAMPLE_TRACKS)


def test_built_in_layouts_really_differ():
    slowest = {n: simulate(CAR, load_track(n), 0.5).speed.min() * 3.6 for n in ("tight_autocross", "autocross", "fast_autocross")}
    assert slowest["tight_autocross"] < slowest["autocross"] < slowest["fast_autocross"]


# --- points to segments ---


def test_circle_from_points_has_the_right_radius_and_length():
    angle = np.linspace(0, 2 * np.pi, 400, endpoint=False)
    for direction in (1, -1):
        segments = segments_from_points(20 * np.cos(angle), direction * 20 * np.sin(angle), True)
        assert sum(length for length, _ in segments) == pytest.approx(2 * np.pi * 20, rel=2e-3)
        assert [r for _, r in segments] == pytest.approx([direction * 20] * len(segments), rel=5e-3)


@pytest.mark.parametrize("name", ["autocross", "fast_autocross", "endurance"])
def test_known_track_survives_the_round_trip(name):
    track = load_track(name)
    segments = segments_from_points(*outline(track), True)
    made = Track("t", tuple(segments), True)
    assert made.length == pytest.approx(track.length, rel=0.01)
    gap, angle = made.closing_error(0.25)
    assert gap < 0.5 and angle < 0.1  # not forced: the arcs follow a line that closes
    assert time_of(segments) == pytest.approx(simulate(CAR, track, 0.5).time, rel=0.03)


def test_open_line_keeps_its_ends_and_stays_straight():
    x = np.linspace(0, 75, 200)
    segments = segments_from_points(x, 0 * x, False)
    assert sum(length for length, _ in segments) == pytest.approx(75, abs=0.01)
    assert all(math.isinf(r) or abs(r) > 1e4 for _, r in segments)


# --- closing a loop ---


def test_closing_pieces_lead_back_to_the_start():
    random = np.random.default_rng(0)
    for _ in range(200):
        segments = [
            (float(random.uniform(1, 60)), math.inf if random.random() < 0.4 else float(random.choice([-1, 1]) * random.uniform(6, 40)))
            for _ in range(random.integers(1, 9))
        ]
        closed = Track("t", tuple(segments + closing_segments(segments, float(random.uniform(5, 20)))), True)
        gap, angle = closed.closing_error(0.02)
        assert gap < 0.02 and angle < 0.01


def test_closing_a_closed_loop_adds_nothing():
    circle = [(2 * math.pi * 10, 10.0)]
    assert closing_segments(circle, 10.0) == []


def test_pieces_are_never_changed():
    pieces = [[40, None], [15.708, 10], [30, None]]
    open_loop = call("track_from_pieces", pieces=pieces, closed=True, name="L")["result"]
    assert open_loop["segments"] == pieces and not open_loop["map"]["closes"] and open_loop["added"] == []
    closed = call("track_from_pieces", pieces=pieces, closed=True, name="L", closing_radius=8)["result"]
    assert closed["segments"][:3] == pieces and closed["added"] and closed["map"]["closes"]
    assert parse_track(closed["text"], "x").name == "L"


def test_bad_pieces_are_explained():
    assert "bad length" in call("track_from_pieces", pieces=[[-1, None]], closed=True, name="x")["error"]
    assert "radius" in call("track_from_pieces", pieces=[[10, None]], closed=True, name="x", closing_radius=0)["error"]


def test_a_name_cannot_add_lines_to_the_file():
    text = call("track_from_pieces", pieces=[[50, None]], closed=False, name="a\n# closed: yes\n1,2")["result"]["text"]
    assert len(parse_track(text, "x").segments) == 1 and not parse_track(text, "x").closed


# --- GPS ---


def test_gps_laps_give_the_known_lap_time():
    text = gpx(*gps(*outline(AUTOCROSS), laps=4, noise=0.2))
    log = call("read_gps", text=text, name="log.gpx")["result"]
    assert len(log["laps"]) >= 2
    for lap in log["laps"]:
        assert lap["length"] == pytest.approx(AUTOCROSS.length, rel=0.06)  # noise makes the raw line longer
    lap = log["laps"][0]
    made = call("track_from_points", x=lap["x"], y=lap["y"], closed=True, name="g", metres=1)["result"]
    assert made["length"] == pytest.approx(AUTOCROSS.length, rel=0.01)
    assert simulate(CAR, parse_track(made["text"], "g"), 0.5).time == pytest.approx(EXACT, rel=0.04)


def test_gps_table_with_preamble_units_and_gaps():
    lat, lon = gps(*outline(AUTOCROSS), laps=1)
    rows = [f"{i};{a:.8f};{b:.8f}" for i, (a, b) in enumerate(zip(lat, lon))]
    rows[5] = "5;;"
    x, y = read_gps("Logger X\nDate;today\nTime;Latitude;Longitude\ns;deg;deg\n" + "\n".join(rows), "log.csv")
    assert len(x) == len(lat) - 1
    assert np.hypot(np.diff(x), np.diff(y)).sum() == pytest.approx(AUTOCROSS.length, rel=0.01)
    assert len(find_laps(x, y)) == 1
    assert find_laps(x[: len(x) // 2], y[: len(y) // 2]) == []


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "latitude and longitude"),
        ("length_m,radius_m\n1,2\n", "latitude and longitude"),
        ("lat,lon\n1,2\n", "at least 10"),
        ("<gpx><trk>", "not a readable GPX"),
        ("<gpx></gpx>", "at least 10"),
        ('<!DOCTYPE x [<!ENTITY a "b">]><gpx/>', "not a plain GPX"),
        ("lat,lon\n" + "10,20\n" * 20, "do not move"),
        ("lat,lon\n" + "".join(f"{i},20\n" for i in range(20)), "30 km"),
    ],
)
def test_bad_gps_files_are_explained(text, message):
    assert message in call("read_gps", text=text, name="log")["error"]


# --- pictures ---


def lap_from_picture(line, metres):
    segments = segments_from_points(line["x"] * metres, -line["y"] * metres, line["closed"], length=AUTOCROSS.length)
    return time_of(segments, line["closed"])


@pytest.mark.parametrize(
    "options, seed, limit",
    [
        ({"width": 2}, None, 0.03),
        ({"width": 5}, None, 0.03),
        ({"width": 12}, None, 0.03),
        ({"width": 5}, 700, 0.03),
        ({"kind": "speed"}, None, 0.03),
        ({"markers": (0, 900)}, None, 0.03),
        ({"markers": (0, 900)}, 300, 0.03),
        ({"kind": "photo"}, 300, 0.06),
    ],
)
def test_track_is_found_in_a_picture(options, seed, limit):
    image, metres, line = picture(*outline(AUTOCROSS), **options)
    click = None if seed is None else (line[seed][0] + 2, line[seed][1] - 2)  # a finger is not exact
    found = find_line(image, click)
    assert found["closed"] and (found["joined"] == 2) == bool(options.get("markers"))
    true = np.array(line)
    off = [np.hypot(*(true - p).T).min() for p in zip(found["x"][::20], found["y"][::20])]
    assert max(off) < 5  # pixels
    assert lap_from_picture(found, metres) == pytest.approx(EXACT, rel=limit)


@pytest.mark.parametrize("height", [15, 20, 30, 38, 45, 55, 70])
@pytest.mark.parametrize("width", [3, 4, 6, 10])
def test_a_crossing_is_driven_straight_on(height, width):
    t = np.linspace(0, 2 * np.pi, 800, endpoint=False)
    x, y = 100 * np.sin(t), height * np.sin(2 * t)
    image, metres, _ = picture(x, y, width=width)
    eight = find_line(image)
    length = np.hypot(np.diff(x), np.diff(y)).sum()
    made = segments_from_points(eight["x"] * metres, eight["y"] * metres, eight["closed"])
    assert eight["closed"] and sum(d for d, _ in made) == pytest.approx(length, rel=0.02)
    assert abs(sum(d / r for d, r in made)) < 0.05  # one loop left, one right
    true = segments_from_points(x, y, True)
    assert min(abs(r) for _, r in made) > 0.75 * min(abs(r) for _, r in true)  # no false corner


def test_side_road_and_open_line():
    x, y = outline(AUTOCROSS)
    image, metres, line = picture(x, y)
    a, b = np.array(line[1000]).astype(int)
    image[b - 2 : b + 3, a - 90 : a] = (252, 76, 2)  # a dead-end road of the same colour
    found = find_line(image, line[300])
    assert found["closed"]
    assert lap_from_picture(found, metres) == pytest.approx(EXACT, rel=0.03)

    t = np.linspace(0, 1, 500)
    image, metres, line = picture(300 * t, 60 * np.sin(9 * t), closed=False)
    wave = find_line(image)
    ends = np.array([[wave["x"][i], wave["y"][i]] for i in (0, -1)])
    assert not wave["closed"]
    assert min(np.hypot(*(ends - [line[0], line[-1]]).T).max(), np.hypot(*(ends[::-1] - [line[0], line[-1]]).T).max()) < 8


def test_pictures_without_a_track_are_refused():
    random = np.random.default_rng(0)
    blank = np.full((400, 500, 3), 255, np.uint8)
    noise = random.integers(0, 255, (400, 500, 3), dtype=np.uint8)
    for image in (blank, noise):
        for click in (None, (200, 200)):
            with pytest.raises(ValueError, match="no line was found|too short"):
                find_line(image, click)


def test_picture_bridge():
    image, metres, _ = picture(*outline(AUTOCROSS))
    pixels = base64.b64encode(image.tobytes()).decode()
    found = call("read_picture", width=900, height=800, pixels=pixels)["result"]
    y = [-v for v in found["y"]]
    by_length = call("track_from_points", x=found["x"], y=y, closed=True, name="p", length=AUTOCROSS.length)["result"]
    by_scale = call("track_from_points", x=found["x"], y=y, closed=True, name="p", metres=metres)["result"]
    assert by_length["length"] == pytest.approx(AUTOCROSS.length, rel=1e-3)
    assert by_scale["length"] == pytest.approx(AUTOCROSS.length, rel=0.02)
    # The outline is shown the same way round as the picture.
    placed = np.array([by_length["placed"]["x"], by_length["placed"]["y"]]).T
    source = np.array([by_length["source"]["x"], by_length["source"]["y"]]).T
    assert max(np.hypot(*(source - p).T).min() for p in placed[::50]) < 2
    assert by_length["metres"] == pytest.approx(metres, rel=0.02)
    assert "complete" in call("read_picture", width=901, height=800, pixels=pixels)["error"]
    assert "length" in call("track_from_points", x=found["x"], y=y, closed=True, name="p")["error"]


def test_hand_placed_points():
    angle = np.linspace(0, 2 * np.pi, 12, endpoint=False)
    points = {"x": (100 * np.cos(angle)).tolist(), "y": (100 * np.sin(angle)).tolist()}
    made = call("track_from_points", **points, closed=True, name="h", metres=0.2, by_hand=True)["result"]
    assert made["length"] == pytest.approx(2 * np.pi * 20, rel=0.01)
    assert made["tightest"] == pytest.approx(20, rel=0.05)
    turned = call("track_from_points", **points, closed=True, name="h", metres=0.2, by_hand=True, reverse=True)["result"]
    assert turned["segments"][0][1] < 0 < made["segments"][0][1]
    few = {"x": [0, 1, 2], "y": [0, 1, 0]}
    assert "at least 4" in call("track_from_points", **few, closed=True, name="h", metres=9, by_hand=True)["error"]


def test_label_and_thin():
    mask = np.zeros((12, 14), dtype=bool)
    mask[1:4, 1:12] = True  # a bar
    mask[6, 2] = mask[7, 3] = True  # touching only at a corner
    shapes, areas = label(mask)
    assert sorted(areas[1:]) == [2, 33] and shapes[6, 2] == shapes[7, 3] != 0
    assert len(label(mask, diagonal=False)[1]) == 4
    line = thin(mask)
    assert line[2, 3:10].all() and line[1:4, 3:10].sum() == 7


@pytest.mark.parametrize("name, step, miss", [("autocross", 60, 3), ("autocross", 80, 5), ("endurance", 60, 3), ("endurance", 80, 4)])
def test_clumsy_clicks_are_pulled_to_the_road(name, step, miss):
    track = load_track(name)
    image, metres, line = picture(*outline(track), kind="photo")
    clicks = np.array(line[::step]) + np.random.default_rng(1).normal(0, miss, (len(line[::step]), 2))
    road = vision.follow_road(image, *clicks.T, True)
    away = [np.hypot(*(np.array(line) - p).T).min() for p in zip(road["x"][::9], road["y"][::9])]
    assert max(away) < 3 and road["sure"] > 0.95  # pixels; the road is 16 wide
    shape = web.track_from_points(road["x"], -road["y"], True, "x", metres=metres, road_width=road["width"])
    exact = simulate(load_car(), track).time
    assert simulate(load_car(), parse_track(shape["text"], "x")).time == pytest.approx(exact, rel=0.05)


@pytest.mark.parametrize("seed", [0, 2, 5, 16, 18, 19])  # each once left the road
@pytest.mark.parametrize("extra", [0, 2])
def test_finger_sized_clicks_on_a_narrow_road(seed, extra):
    """Half of the clicks miss a road 5 pixels wide, and the lap is clicked past its start."""
    image, _, line = picture(*outline(load_track("endurance")), kind="photo", size=(1500, 1100))
    small = Image.fromarray(image).resize((495, 363), Image.LANCZOS)
    photo = Image.new("RGB", (1600, 1200), (96, 120, 70))
    photo.paste(small, (550, 420))
    line = np.array(line) * 0.33 + [550, 420]
    random = np.random.default_rng(seed)
    clicks = line[::72]
    clicks = np.concatenate([clicks, clicks[:extra]])
    clicks = np.floor((clicks + random.normal(0, 3, clicks.shape)) / 4.47) * 4.47  # a phone shows 1 pixel in 4.5
    road = vision.follow_road(np.array(photo), *clicks.T, True)
    assert max(np.hypot(*(line - p).T).min() for p in zip(road["x"], road["y"])) < 2.5


def test_an_open_road_and_a_road_that_is_not_there():
    image = np.full((400, 700, 3), (96, 120, 70), np.uint8)
    image[180:200] = (120, 120, 124)
    road = vision.follow_road(image, [50, 200, 400, 650], [184, 196, 185, 194], False)
    assert np.abs(road["y"] - 189.5).max() < 1.5 and road["sure"] > 0.95
    assert road["x"][0] < 60 and road["x"][-1] > 640
    nothing = vision.follow_road(image, [50, 200, 400, 650], [44, 56, 45, 54], False)
    assert nothing["sure"] < 0.1


def test_map_scale():
    # One degree at the equator: 111,320 m eastwards and 110,574 m northwards (WGS 84).
    east, north = web.map_scale(0, 0)
    assert east * 256 / 360 == pytest.approx(111_320, rel=1e-4)
    assert north * 256 / 360 == pytest.approx(110_574, rel=1e-4)
    # At 45 degrees a degree of longitude is 78,847 m; northwards 111,132 m, drawn 1/cos(45) taller.
    east, north = web.map_scale(45, 10)
    assert east * 256 * 1024 / 360 == pytest.approx(78_847, rel=1e-4)
    assert north * 256 * 1024 / 360 == pytest.approx(111_132 * math.cos(math.radians(45)), rel=1e-4)
    with pytest.raises(ValueError, match="outside the map"):
        web.map_scale(89, 10)
