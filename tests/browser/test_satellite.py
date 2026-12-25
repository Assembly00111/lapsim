"""The satellite map, with a stand-in for the map servers: the tests never contact the real ones."""

import io
import json
import math
import re
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pytest
from PIL import Image
from pictures import outline, picture

from lapsim.car import load_car
from lapsim.solver import simulate
from lapsim.track import load_track
from lapsim.web import map_scale

PLACES, TILES = "https://photon.komoot.io/", "https://ibasemaps-api.arcgis.com/"
KEY = "test-key-123"
LAT, LON, ZOOM = -31.2347, 5.4321, 18  # out at sea
WIDTH, HEIGHT = 1600, 1200
TRACK = load_track("endurance")


class World:
    """An invented photo of a known track, lying around one place at one zoom."""

    def __init__(self):
        self.calls = []
        east, north = map_scale(LAT, ZOOM)
        x, y = outline(TRACK)
        # The picture is drawn at its own scale; shrink the track's photo to the scale of the map.
        image, metres, line = picture(x, y, kind="photo", size=(1500, 1100))
        factor = metres / east, metres / north
        size = round(1500 * factor[0]), round(1100 * factor[1])
        self.image = np.array(Image.fromarray(image).resize(size, Image.LANCZOS))
        world = 256 * 2**ZOOM
        self.left = round((LON + 180) / 360 * world) - size[0] // 2
        self.top = round((0.5 - math.asinh(math.tan(math.radians(LAT))) / (2 * math.pi)) * world) - size[1] // 2
        corner = np.array([(WIDTH - size[0]) / 2, (HEIGHT - size[1]) / 2])
        self.line = np.array(line) * factor + corner  # in pixels of the map on the page

    def tile(self, route):
        url = urlsplit(route.request.url)
        self.calls.append(route.request)
        headers = {"access-control-allow-origin": "*"}
        if parse_qs(url.query).get("token") != [KEY]:
            body = {"error": {"code": 498, "message": "Token Invalid.", "details": []}}
            return route.fulfill(status=200, json=body, headers=headers)
        zoom, row, column = map(int, url.path.split("/")[-3:])
        tile = np.full((256, 256, 3), (96, 120, 70), np.uint8)
        if zoom == ZOOM:
            x, y = column * 256 - self.left, row * 256 - self.top
            h, w = self.image.shape[:2]
            a, b, c, d = max(x, 0), min(x + 256, w), max(y, 0), min(y + 256, h)
            if a < b and c < d:
                tile[c - y : d - y, a - x : b - x] = self.image[c:d, a:b]
        file = io.BytesIO()
        Image.fromarray(tile).save(file, "PNG")
        return route.fulfill(status=200, body=file.getvalue(), content_type="image/png", headers=headers)

    def place(self, route):
        self.calls.append(route.request)
        text = parse_qs(urlsplit(route.request.url).query)["q"][0]
        features = [] if text == "nowhere" else [
            {"properties": {"name": "Sea Ring <i>", "country": country}, "geometry": {"coordinates": [LON, LAT]}}
            for country in ("Atlantic", "Atlantic", "Elsewhere")
        ]
        route.fulfill(status=200, json={"features": features}, headers={"access-control-allow-origin": "*"})


@pytest.fixture
def world(sized_site):
    made = World()
    sized_site.context.route(PLACES + "**", made.place)
    sized_site.context.route(TILES + "**", made.tile)
    sized_site.outside = (PLACES, TILES)
    made.site = sized_site
    return made


def enter_key(page, key=KEY):
    page.fill("#map-key", key)
    page.click("#map-key-form button")


def loaded(page):
    page.wait_for_selector("#trace-view:not([disabled])")


def click_road(site, points):
    page = site.page
    box = page.locator("#picture-canvas").bounding_box()
    for x, y in points:
        page.locator("#picture-canvas").click(position={"x": x * box["width"] / WIDTH, "y": y * box["height"] / HEIGHT})


def test_find_and_trace_a_circuit(world):
    site, page = world.site, world.site.open("tracks")
    page.click("#way-satellite")
    assert page.locator("#place-form").is_hidden()
    enter_key(page)
    page.wait_for_selector("#place-form")
    assert world.calls == []  # nothing is contacted before a place is chosen
    page.fill("#place", "sea ring")
    page.click("#place-find")
    page.wait_for_selector("#places button")
    assert page.locator("#places button").all_inner_texts() == ["Sea Ring <i>, Atlantic", "Sea Ring <i>, Elsewhere"]
    page.locator("#places button").first.click()
    loaded(page)
    page.click("#zoom-in")
    loaded(page)
    site.shot("satellite-map")
    page.click("#trace-view")
    page.wait_for_selector("#maker-picture:not([hidden]) #map-scale:has-text('Esri')")
    assert page.locator("#picture-length").is_hidden() and page.locator("[value=marks]").is_hidden()

    clumsy = np.random.default_rng(4).normal(0, 3, (200, 2))
    points = world.line[::72]
    points = np.concatenate([points, points[:2]])  # a little past the start, as people do
    click_road(site, (points + clumsy[: len(points)])[:3])
    page.wait_for_selector("#draft-notice:has-text('3 so far')")
    click_road(site, (points + clumsy[: len(points)])[3:])
    page.wait_for_selector("#draft:not([hidden]):not(.is-stale) #draft-save:not([disabled])", timeout=60_000)
    facts = page.inner_text("#draft-facts")
    assert "closed lap" in facts and f"{map_scale(LAT, ZOOM)[1]:.2f}" in facts
    length = float(re.match(r"([\d.,]+)", facts)[1].replace(",", ""))
    assert length == pytest.approx(TRACK.length, rel=0.02)
    site.shot("satellite-trace")
    page.click("#draft-save")
    page.click("#tracks-notice a")
    site.settled("lap")
    assert site.value("Lap time") == pytest.approx(simulate(load_car(), TRACK).time, rel=0.06)

    # What left the page: one place name, tile numbers and the key. No car, no track, no page address.
    for request in world.calls:
        assert request.method == "GET" and request.post_data is None
        assert request.headers.get("referer", "").count("/") <= 3
        query = parse_qs(urlsplit(request.url).query)
        assert query == ({"token": [KEY]} if request.url.startswith(TILES) else {"q": ["sea ring"], "limit": ["5"], "lang": ["en"]})
    # The key is apart from what gets exported, and neither pictures nor places are kept.
    saved = page.evaluate("Object.entries(localStorage)")
    assert {name for name, _ in saved} == {"lapsim:v1", "lapsim:map-key"}
    text = json.loads(dict(saved)["lapsim:v1"])["tracks"][-1]["text"]
    assert KEY not in dict(saved)["lapsim:v1"] and "Esri" in text and "31.2347" not in text and "5.4321" not in text
    site.check()


def test_coordinates_moving_and_a_refused_key(world):
    site, page = world.site, world.site.open("tracks")
    page.click("#way-satellite")
    enter_key(page, "wrong")
    page.fill("#place", f"{LAT}, {LON}")
    page.locator("#place").press("Enter")
    page.wait_for_selector("#satellite-notice.is-error:has-text('did not accept the key')")
    assert page.locator("#trace-view").is_disabled()
    page.click("#map-key-forget")
    page.wait_for_selector("#map-key-form")
    assert page.evaluate("localStorage.getItem('lapsim:map-key')") is None
    enter_key(page)
    loaded(page)
    assert all(request.url.startswith(TILES) for request in world.calls)  # coordinates need no search

    # Dragging and arrow keys move the map.
    before = len(world.calls)
    page.locator("#satellite-map").focus()
    for _ in range(4):
        page.keyboard.press("ArrowRight")
    box = page.locator("#satellite-map").bounding_box()
    page.mouse.move(box["x"] + 200, box["y"] + 100)
    page.mouse.down()
    page.mouse.move(box["x"] + 20, box["y"] + 20, steps=4)
    page.mouse.up()
    loaded(page)
    assert len(world.calls) > before

    page.fill("#place", "nowhere")
    page.click("#place-find")
    page.wait_for_selector("#satellite-notice.is-error:has-text('Nothing found')")
    page.fill("#place", "91, 10")
    page.click("#place-find")
    page.wait_for_selector("#satellite-notice.is-error:has-text('latitude first')")
    page.reload()
    site.wait_ready()
    page.click("#way-satellite")
    page.wait_for_selector("#map-key-forget")
    site.check()


def test_map_servers_out_of_reach(sized_site):
    site, page = sized_site, sized_site.open("tracks")
    site.context.route(PLACES + "**", lambda route: route.abort())
    site.context.route(TILES + "**", lambda route: route.abort())
    site.outside = (PLACES, TILES)
    page.click("#way-satellite")
    enter_key(page)
    page.fill("#place", "sea ring")
    page.click("#place-find")
    page.wait_for_selector("#satellite-notice.is-error:has-text('did not answer')")
    page.fill("#place", f"{LAT} {LON}")
    page.click("#place-find")
    page.wait_for_selector("#satellite-notice.is-error:has-text('could not be loaded')")
    site.problems.clear()  # the browser itself reports each failed request
    site.check()
