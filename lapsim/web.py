"""Bridge between the website and the model.

The website runs this file in the browser with Pyodide. Everything goes in and out as JSON,
and all physics comes from the same modules the command line uses. No matplotlib here.
"""

import base64
import json
import math
from copy import deepcopy

import numpy as np
import yaml

from . import vision
from .car import DEFAULT_CAR, FRACTIONS, MAY_BE_ZERO, UNITS, parse_car, read_config
from .solver import BRAKING, DEFAULT_STEP, LIMITS, simulate
from .study import (
    PARAMETERS,
    TIE,
    aero_grid,
    break_even,
    endurance_energy,
    grip_loss_to_cancel,
    per_percent,
    slopes,
)
from .trace import (
    closing_segments,
    find_laps,
    read_gps as gps_points,
    segments_from_points,
    spaced,
    through_points,
    track_file,
)
from .track import SAMPLE_TRACKS, TRACK_DIR, parse_track

MAX_TRACK_LENGTH = 30_000  # m; longer files would keep a phone busy for minutes
CLOSED_WITHIN = (1.0, 5.0)  # m, degrees: larger gaps are reported as "does not close"

# name: (group, label, usual low, usual high, help). The usual range only triggers a hint to
# check the unit. Hard limits come from car.py.
FIELDS = {
    "ClA": ("Aero", "Downforce area ClA", -1, 8, "Positive is downforce. From CFD or a track test."),
    "CdA": ("Aero", "Drag area CdA", 0.3, 3, "From CFD or a coast-down test."),
    "air_density": ("Aero", "Air density", 0.9, 1.3, "From temperature and pressure at the venue."),
    "mass": ("Mass", "Total mass", 150, 500, "Car, driver and aero package, on corner scales."),
    "gravity": ("Mass", "Gravity", 9.7, 9.9, "Standard value. Rarely worth changing."),
    "mu": ("Tyres", "Grip coefficient mu", 0.8, 2.2, "Whole-car lateral grip. From a timed skidpad."),
    "longitudinal_grip_ratio": ("Tyres", "Longitudinal / lateral grip", 0.7, 1.3, "1.0 means equal grip in both directions."),
    "rolling_resistance": ("Tyres", "Rolling resistance", 0.005, 0.04, "Rolling force / normal load. From a coast-down test."),
    "driven_axle_share": ("Powertrain", "Load on driven wheels", 0.4, 1, "Share while accelerating. 1.0 for all-wheel drive."),
    "motor_max_torque": ("Powertrain", "Motor torque, maximum", 20, 1000, "All motors together, at the motor shaft."),
    "motor_max_speed": ("Powertrain", "Motor speed, maximum", 2000, 25000, "From the motor data sheet."),
    "gear_ratio": ("Powertrain", "Gear ratio", 1, 20, "Motor speed / wheel speed."),
    "wheel_radius": ("Powertrain", "Wheel radius, loaded", 0.15, 0.35, "Measured with the car's weight on the tyre."),
    "drivetrain_efficiency": ("Powertrain", "Drivetrain efficiency", 0.6, 0.98, "Wheel power / battery power."),
    "battery_power_limit": ("Battery", "Battery power limit", 5, 200, "Check the current rulebook."),
    "endurance_distance": ("Battery", "Endurance distance", 1, 50, "Check the current rulebook."),
    "regen_enabled": ("Battery", "Regenerative braking", None, None, "Changes energy, never lap time."),
    "regen_efficiency": ("Battery", "Regen efficiency", 0.2, 0.95, "Wheel to battery. Used only with regen on."),
    "regen_power_limit": ("Battery", "Regen power limit", 1, 100, "Maximum charging power. Used only with regen on."),
}


def defaults():
    """Everything the page needs before Python has loaded. Written to a JSON file at build time."""
    fields = [
        {
            "name": name,
            "group": group,
            "label": label,
            "unit": UNITS[name][0],
            "help": text,
            "usual": None if low is None else [low, high],
            "minimum": None if name in ("ClA", "regen_enabled") else 0,
            "zeroAllowed": name in MAY_BE_ZERO,
            "maximum": 1 if name in FRACTIONS else None,
        }
        for name, (group, label, low, high, text) in FIELDS.items()
    ]
    baseline = {"name": "Baseline", **read_config(DEFAULT_CAR.read_text(encoding="utf-8"), "car.yaml")}
    example = deepcopy(baseline)
    example["name"] = "Example: bigger wings"
    for name, value in (("ClA", 3.5), ("CdA", 1.5), ("mass", 296)):
        example[name] |= {"value": value, "source": "PLACEHOLDER - invented example package"}
    tracks = []
    for name in SAMPLE_TRACKS:
        text = (TRACK_DIR / f"{name}.csv").read_text(encoding="utf-8")
        tracks.append({"id": name, "text": text, **read_track(text, name)})
    return {"fields": fields, "setups": [baseline, example], "tracks": tracks, "tie": TIE}


def read_setup(text, name):
    """Check an imported car file and return it as a setup."""
    config = read_config(text, name)
    parse_car(config, name)
    title = config.get("name")
    return {"name": str(title) if title else name, **{key: config[key] for key in FIELDS}}


def write_setup(setup):
    """The setup as a car file, which `python -m lapsim --car` also accepts."""
    parse_car(setup, setup.get("name", "setup"))
    ordered = {"name": setup.get("name", "setup"), **{key: setup[key] for key in UNITS}}
    return yaml.safe_dump(ordered, sort_keys=False, allow_unicode=True)


def read_track(text, name):
    """Check a track file and describe it."""
    track = _track(text, name)
    return {
        "name": track.name,
        "note": track.note,
        "closed": track.closed,
        "endurance": track.endurance,
        "length": track.length,
    }


def lap(setup, track_text, track_name):
    """One lap with traces and the track map."""
    car, track = parse_car(setup, setup.get("name", "setup")), _track(track_text, track_name)
    return _describe(car, track, simulate(car, track)) | {"map": _map(track)}


def compare(setup_a, setup_b, track_text, track_name):
    """Two setups on one track. All differences are B minus A."""
    cars = [parse_car(s, s.get("name", "setup")) for s in (setup_a, setup_b)]
    track = _track(track_text, track_name)
    a, b = laps = [simulate(car, track) for car in cars]
    local = b.cell_time - a.cell_time
    corner = np.abs(a.curvature) > 1e-9
    braking = ~corner & ((a.limit == BRAKING) | (b.limit == BRAKING))

    fast = None if abs(b.time - a.time) < TIE else int(b.time < a.time)
    loss = None
    if fast is not None:
        loss = grip_loss_to_cancel(cars[fast], track, DEFAULT_STEP, abs(b.time - a.time))
    return {
        "laps": [_describe(car, track, result) for car, result in zip(cars, laps)],
        "map": _map(track),
        "faster": fast,
        "gained": _numbers(np.concatenate([[0.0], np.cumsum(local)]), 6),
        "pace": _numbers(1000 * local / np.diff(a.distance), 5),  # ms lost per metre by B
        "parts": {
            "corners": float(local[corner].sum()),
            "braking": float(local[braking].sum()),
            "accelerating": float(local[~corner & ~braking].sum()),
        },
        "gripLoss": loss if loss is not None and math.isfinite(loss) else None,
    }


def brief(setups, track_text, track_name):
    """Only time and energy for several setups on one track."""
    track = _track(track_text, track_name)
    laps = [simulate(parse_car(s, s.get("name", "setup")), track) for s in setups]
    return [{"time": result.time, "energy": result.energy} for result in laps]


def sensitivity(setup, track_text, track_name, parameter):
    """Effect of 1% more of one parameter, and the slope used for the break-even amounts."""
    if parameter not in PARAMETERS:
        raise ValueError(f"unknown parameter {parameter}")
    car, track = parse_car(setup, setup.get("name", "setup")), _track(track_text, track_name)
    slope = slopes(car, track, DEFAULT_STEP, [parameter])
    seconds, joules = per_percent(car, slope)[parameter]
    return {"parameter": parameter, "seconds": seconds, "energy": joules, "slope": slope[parameter]}


def cancels(slope, extra_ClA):
    """CdA and mass that would each cancel extra_ClA; null if no amount would."""
    amounts = break_even(slope, extra_ClA)
    return [amount if math.isfinite(amount) else None for amount in amounts]


def map_point(setup, track_text, track_name, ClA, CdA, step):
    """One point of the ClA-CdA map."""
    car, track = parse_car(setup, setup.get("name", "setup")), _track(track_text, track_name)
    time, energy = aero_grid(car, track, step, [ClA], [CdA])
    return {"time": float(time[0, 0]), "energy": float(energy[0, 0])}


# --- making tracks ---


def track_shape(track_text, track_name):
    """Map and key figures of a track, without a car."""
    return _shape(track_text, _track(track_text, track_name))


def track_from_pieces(pieces, closed, name, endurance=False, closing_radius=None):
    """A track from [[length, signed radius or null for a straight], ...].

    With closing_radius, pieces that lead back to the start are added at the end.
    """
    segments = [(float(length), math.inf if radius is None else float(radius)) for length, radius in pieces]
    added = closing_segments(segments, float(closing_radius)) if closing_radius is not None else []
    text = track_file(name, segments + added, closed, "Built by hand", endurance)
    added = [[length, None if math.isinf(radius) else radius] for length, radius in added]
    return _shape(text, _track(text, name)) | {"added": added}


def read_gps(text, name):
    """Laps found in a GPS log, in metres, and how far apart its points are."""
    x, y = gps_points(text, name)
    steps = np.hypot(np.diff(x), np.diff(y))
    moving = steps[steps > 0.05]
    if not len(moving):
        raise ValueError(f"{name}: the points do not move")
    line = lambda x, y: {"x": _numbers(x, 2), "y": _numbers(y, 2), "length": float(np.hypot(np.diff(x), np.diff(y)).sum())}
    whole = spaced(x, y, 1.0, False)
    if len(whole[0]) > 500_000:
        raise ValueError(f"{name}: longer than 500 km")
    ends_meet = math.hypot(whole[0][-1] - whole[0][0], whole[1][-1] - whole[1][0]) < 15
    return {
        "laps": [line(*lap) for lap in find_laps(x, y)[:60]],
        "whole": line(*whole),
        "closed": ends_meet,
        "spacing": float(np.median(moving)),
    }


def read_picture(width, height, pixels, seed=None, tolerance=40, any_colour=False):
    """Trace the track line in a picture. pixels: base64 of width x height x RGB."""
    line = vision.find_line(_pixels(width, height, pixels), seed, tolerance, any_colour=any_colour)
    return line | {"x": _numbers(line["x"], 1), "y": _numbers(line["y"], 1)}


def follow_road(width, height, pixels, x, y, closed):
    """Pull points clicked along a road in a photo to the middle of that road."""
    line = vision.follow_road(_pixels(width, height, pixels), x, y, closed)
    return line | {"x": _numbers(line["x"], 1), "y": _numbers(line["y"], 1)}


def _pixels(width, height, pixels):
    data = np.frombuffer(base64.b64decode(pixels), dtype=np.uint8)
    if len(data) != width * height * 3:
        raise ValueError("the picture did not arrive complete")
    return data.reshape(height, width, 3)


def map_scale(latitude, zoom):
    """Metres per pixel (eastwards, northwards) of a web map with 256-pixel tiles.

    Web maps treat the Earth as a sphere. The ground is an ellipsoid (WGS 84), which makes the two
    directions differ by up to 0.7 %.
    """
    if not (abs(latitude) < 85 and 0 <= zoom <= 24):
        raise ValueError("that place is outside the map")
    a, e2 = 6_378_137.0, 0.00669437999014
    pixel = 2 * math.pi / (256 * 2**zoom)  # radians of longitude
    phi = math.radians(latitude)
    bend = 1 - e2 * math.sin(phi) ** 2
    return pixel * math.cos(phi) * a / bend**0.5, pixel * math.cos(phi) * a * (1 - e2) / bend**1.5


def track_from_points(
    x, y, closed, name, note="", smoothing=15.0, metres=None, length=None, reverse=False, endurance=False,
    by_hand=False, view=None, road_width=None,
):
    """A track that follows points.

    The scale is metres per unit, or the total length, or the view [latitude, zoom] of a web map.
    road_width: width in units of the road that was followed. A road cannot wiggle faster than it is
    wide, so the smoothing is then at least twice that width.
    """
    x, y = np.array(x, float), np.array(y, float)
    if by_hand:
        x, y = through_points(x, y, closed)
    if reverse:
        x, y = x[::-1], y[::-1]
    if view is not None:
        east, metres = map_scale(*view)
        x = x * (east / metres)
    if metres is None:
        if not (length and length > 0 and math.isfinite(length)):
            raise ValueError("enter the length of the track, or mark a known distance")
        across = max(np.ptp(x), np.ptp(y), 1e-9)
        px, py = spaced(1000 * x / across, 1000 * y / across, 5.0, closed)
        px, py = (np.append(p, p[0]) if closed else p for p in (px, py))
        metres = length / (np.hypot(np.diff(px), np.diff(py)).sum() * across / 1000)
    size = max(np.ptp(x), np.ptp(y)) * metres
    if not 0 < size < MAX_TRACK_LENGTH:
        raise ValueError("that scale makes the track larger than 30 km")
    x, y = x * metres, y * metres
    smoothing = float(smoothing)
    if road_width:
        smoothing = max(smoothing, min(60.0, 2 * road_width * metres))
    segments = segments_from_points(x, y, closed, smoothing, length)
    text = track_file(name, segments, closed, note, endurance)
    shape = _shape(text, _track(text, name))

    # A track file has no direction on the map, so turn its outline back onto the points for checking.
    drawn = np.array(shape["map"]["x"]) + 1j * np.array(shape["map"]["y"])
    at = np.linspace(0, 1, len(drawn))
    sx, sy = spaced(x, y, 0.5, closed)
    source = sx + 1j * sy
    if closed:
        source = np.append(source, source[0])
    along = np.linspace(0, 1, len(source))
    beside = np.interp(at, along, source.real) + 1j * np.interp(at, along, source.imag)
    turn = np.angle(np.vdot(drawn - drawn.mean(), beside - beside.mean()))
    placed = (drawn - drawn.mean()) * np.exp(1j * turn)
    source = source - beside.mean()
    return shape | {
        "metres": float(metres),
        "smoothing": smoothing,
        "placed": {"x": _numbers(placed.real, 2), "y": _numbers(placed.imag, 2)},
        "source": {"x": _numbers(source.real, 2), "y": _numbers(source.imag, 2)},
    }


def _shape(text, track):
    radii = [abs(radius) for _, radius in track.segments if not math.isinf(radius)]
    return read_track(text, track.name) | {
        "text": text,
        "map": _map(track),
        "tightest": min(radii) if radii else None,
        "pieces": len(track.segments),
        "segments": [[length, None if math.isinf(r) else r] for length, r in track.segments[:200]],
    }


def _track(text, name):
    track = parse_track(text, name)
    if track.length > MAX_TRACK_LENGTH:
        raise ValueError(
            f"{name}: {track.length / 1000:.0f} km is too long for the browser "
            f"(limit {MAX_TRACK_LENGTH / 1000:.0f} km). Use the command line."
        )
    return track


def _map(track):
    x, y = track.outline(DEFAULT_STEP)
    gap, angle = track.closing_error(DEFAULT_STEP)
    return {
        "x": _numbers(x, 3),
        "y": _numbers(y, 3),
        "gap": gap,
        "angle": angle,
        "closes": not track.closed or (gap <= CLOSED_WITHIN[0] and angle <= CLOSED_WITHIN[1]),
    }


def _describe(car, track, result):
    names = list(LIMITS)
    return {
        "track": track.name,
        "note": track.note,
        "closed": track.closed,
        "length": result.length,
        "time": result.time,
        "energy": result.energy,
        "endurance": endurance_energy(car, result) if track.endurance else None,
        "enduranceDistance": car.endurance_distance,
        "distance": _numbers(result.distance, 3),
        "speed": _numbers(result.speed, 5),
        "limit": [names.index(limit) for limit in result.limit],
        "limitNames": names,
        "limitShares": [result.limit_share(name) for name in names],
        "placeholders": car.placeholders,
        "verify": car.verify_in_rulebook,
    }


def _numbers(array, digits):
    return np.round(array, digits).tolist()


OPERATIONS = {
    f.__name__: f
    for f in (
        read_setup, write_setup, read_track, lap, compare, brief, sensitivity, cancels, map_point,
        track_shape, track_from_pieces, read_gps, read_picture, follow_road, track_from_points,
    )
}


def handle(request):
    """Run one JSON request {"op": ..., "args": {...}} and return {"result": ...} or {"error": ...}."""
    request = json.loads(request)
    try:
        return json.dumps({"result": OPERATIONS[request["op"]](**request["args"])}, allow_nan=False)
    except (ValueError, RuntimeError) as error:
        return json.dumps({"error": str(error)})
