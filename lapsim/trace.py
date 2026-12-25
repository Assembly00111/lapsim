"""Turn a line of points (GPS log, traced image) into track segments, and close a loop of segments."""

import csv
import io
import math
import xml.etree.ElementTree as ElementTree

import numpy as np

SPACING = 0.5  # m between points while smoothing
SEGMENT = 1.0  # m, length of the arcs written to the track file
EARTH_RADIUS = 6_371_000.0  # m


def spaced(x, y, spacing, closed):
    """The same line with equally spaced points. A closed line does not repeat its first point."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    if closed:
        x, y = np.append(x, x[0]), np.append(y, y[0])
    keep = np.append(True, np.hypot(np.diff(x), np.diff(y)) > 1e-9)
    x, y = x[keep], y[keep]
    distance = np.append(0.0, np.cumsum(np.hypot(np.diff(x), np.diff(y))))
    if len(x) < 3 or distance[-1] < 10:
        raise ValueError("the line is too short to be a track (less than 10 m)")
    count = max(8, round(distance[-1] / spacing))
    at = np.linspace(0, distance[-1], count + 1)
    x, y = np.interp(at, distance, x), np.interp(at, distance, y)
    return (x[:-1], y[:-1]) if closed else (x, y)


def smooth(x, y, closed, length):
    """Remove wiggles shorter than about `length` metres.

    Equivalent to a smoothing spline: slow bends pass unchanged, so corners keep their radius
    much better than with a moving average, which would cut every corner.
    """
    if length <= 0:
        return x, y
    points = x + 1j * y
    n = len(points)
    if not closed:  # continue the line past both ends, turned by half a circle, so the ends stay put
        points = np.concatenate([2 * points[0] - points[:0:-1], points, 2 * points[-1] - points[-2::-1]])
        slope = (points[-1] - points[0]) / (len(points) - 1)
        ramp = points[0] + slope * np.arange(len(points))
        points = points - ramp
    spacing = np.median(np.hypot(np.diff(x), np.diff(y)))
    waves = np.fft.fftfreq(len(points), spacing)  # 1/m
    points = np.fft.ifft(np.fft.fft(points) / (1 + (waves * length) ** 6))
    if not closed:
        points = (points + ramp)[n - 1 : 2 * n - 1]
    return points.real, points.imag


def segments_from_points(x, y, closed, smoothing=10.0, length=None):
    """[(length m, signed radius m), ...] that follow the points.

    `length` rescales the result to a known total length. The direction is kept as given.
    """
    x, y = smooth(*spaced(x, y, SPACING, closed), closed, smoothing)
    x, y = spaced(x, y, SEGMENT, closed)
    points = x + 1j * y
    if closed:
        chords = np.diff(np.append(points, points[0]))
        turns = np.angle(chords / np.roll(chords, 1))  # at the start of each chord
        turns = 0.5 * (turns + np.roll(turns, -1))  # shared by the two chords that meet there
    else:
        chords = np.diff(points)
        corners = np.angle(chords[1:] / chords[:-1])
        turns = 0.5 * (np.append(0.0, corners) + np.append(corners, 0.0))
    half = np.abs(turns) / 2
    lengths = np.abs(chords) * np.where(half > 1e-9, half / np.sin(np.maximum(half, 1e-9)), 1.0)
    if length:
        lengths = lengths * (length / lengths.sum())
    return [(float(d), float(d / a) if abs(a) > 1e-6 else math.inf) for d, a in zip(lengths, turns)]


def track_file(name, segments, closed, note="", endurance=False):
    """The text of a track CSV. parse_track() reads it back."""
    clean = lambda text: " ".join(str(text).split())
    lines = [f"# name: {clean(name)}", f"# closed: {'yes' if closed else 'no'}"]
    if closed and endurance:
        lines.append("# endurance: yes")
    if note:
        lines.append(f"# note: {clean(note)}")
    lines.append("length_m,radius_m")
    lines += [f"{length:.6g},{'inf' if math.isinf(radius) else format(radius, '.6g')}" for length, radius in segments]
    return "\n".join(lines) + "\n"


# --- GPS logs ---


def read_gps(text, name):
    """(x, y) in metres, east and north, from a GPX file or a CSV with latitude and longitude columns."""
    text = text.lstrip("\ufeff \r\n\t")
    points = _gpx(text, name) if text.startswith("<") else _gps_table(text, name)
    lat, lon = np.array(points, float).reshape(-1, 2).T
    good = np.isfinite(lat) & np.isfinite(lon) & (np.abs(lat) <= 90) & (np.abs(lon) <= 180) & ((lat != 0) | (lon != 0))
    lat, lon = np.radians(lat[good]), np.radians(lon[good])
    if len(lat) < 10:
        raise ValueError(f"{name}: needs at least 10 GPS points, found {len(lat)}")
    middle = np.median(lat)
    x = EARTH_RADIUS * math.cos(middle) * (lon - lon[0])
    y = EARTH_RADIUS * (lat - lat[0])
    if max(np.ptp(x), np.ptp(y)) > 30_000:
        raise ValueError(f"{name}: the points spread over more than 30 km, so this is not one track")
    return x, y


def _gpx(text, name):
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError(f"{name}: not a plain GPX file")
    try:
        root = ElementTree.fromstring(text)
        return [
            (float(node.get("lat")), float(node.get("lon")))
            for node in root.iter()
            if node.tag.rsplit("}", 1)[-1] in ("trkpt", "rtept")
        ]
    except (ElementTree.ParseError, TypeError, ValueError):
        raise ValueError(f"{name}: not a readable GPX file") from None


def _gps_table(text, name):
    lines = text.splitlines()
    for start, line in enumerate(lines[:200]):  # loggers often write some lines before the table
        for delimiter in ",;\t":
            header = [cell.strip().strip('"').lower() for cell in line.split(delimiter)]
            lat = [i for i, cell in enumerate(header) if cell.startswith(("lat", "gps lat", "gps_lat"))]
            lon = [i for i, cell in enumerate(header) if cell.startswith(("lon", "lng", "gps lon", "gps_lon", "long"))]
            if lat and lon:
                points = []
                for row in csv.reader(io.StringIO("\n".join(lines[start + 1 :])), delimiter=delimiter):
                    try:
                        points.append((float(row[lat[0]]), float(row[lon[0]])))
                    except (IndexError, ValueError):
                        continue  # units row, gap in the signal
                return points
    raise ValueError(f"{name}: needs a GPX file, or a CSV with latitude and longitude columns in degrees")


def find_laps(x, y, near=10.0, shortest=40.0):
    """Split a log into laps: [(x, y), ...], or [] if it never passes the same place twice.

    Tries places along the log and keeps the one passed most often in the same direction.
    Laps that differ by more than 5% from the typical length (in-lap, out-lap) are left out.
    """
    x, y = spaced(x, y, 1.0, False)
    heading = np.unwrap(np.angle(np.gradient(x) + 1j * np.gradient(y)))
    best, best_rank = [], (1, 0.0)
    for place in np.linspace(0, len(x) - 1, 60).astype(int):
        apart = np.hypot(x - x[place], y - y[place])
        close = (apart < near) & (np.cos(heading - heading[place]) > 0.7)
        runs = np.flatnonzero(np.diff(np.concatenate([[False], close, [False]]).astype(int)))
        passes = [start + int(np.argmin(apart[start:end])) for start, end in zip(runs[::2], runs[1::2])]
        kept = passes[:1]
        for at in passes[1:]:
            if at - kept[-1] > shortest:
                kept.append(at)
        lengths = np.diff(kept)
        if not len(lengths):
            continue
        usual = np.abs(lengths / np.median(lengths) - 1) < 0.05
        rank = (int(usual.sum()), -float(np.std(lengths[usual])))
        if not best or rank > best_rank:
            best_rank = rank
            best = [(x[a:b], y[a:b]) for a, b, ok in zip(kept, kept[1:], usual) if ok]
    return best


# --- building by hand ---


def through_points(x, y, closed):
    """A smooth curve through a few hand-placed points (centripetal Catmull-Rom)."""
    points = np.asarray(x, float) + 1j * np.asarray(y, float)
    points = points[np.append(True, np.abs(np.diff(points)) > 1e-9)]
    if closed and len(points) > 1 and abs(points[0] - points[-1]) < 1e-9:
        points = points[:-1]
    if len(points) < 4:
        raise ValueError("mark at least 4 different points")
    if closed:
        points = np.concatenate([points[-1:], points, points[:2]])
    else:
        points = np.concatenate([[2 * points[0] - points[1]], points, [2 * points[-1] - points[-2]]])
    knots = np.append(0.0, np.cumsum(np.sqrt(np.abs(np.diff(points)))))
    curve = []
    for i in range(1, len(points) - 2):
        (t0, t1, t2, t3), (p0, p1, p2, p3) = knots[i - 1 : i + 3], points[i - 1 : i + 3]
        t = np.linspace(t1, t2, 24, endpoint=False)
        a1 = p0 + (p1 - p0) * (t - t0) / (t1 - t0)
        a2 = p1 + (p2 - p1) * (t - t1) / (t2 - t1)
        a3 = p2 + (p3 - p2) * (t - t2) / (t3 - t2)
        b1 = a1 + (a2 - a1) * (t - t0) / (t2 - t0)
        b2 = a2 + (a3 - a2) * (t - t1) / (t3 - t1)
        curve.append(b1 + (b2 - b1) * (t - t1) / (t2 - t1))
    curve = np.concatenate(curve if closed else [*curve, points[-2:-1]])
    return curve.real, curve.imag


def closing_segments(segments, radius):
    """The shortest arc, straight, arc with this radius that leads from the end back to the start."""
    if not (radius > 0 and math.isfinite(radius)):
        raise ValueError("the closing radius must be more than zero")
    position, heading = 0j, 0.0
    for length, r in segments:
        if math.isinf(r):
            position += length * np.exp(1j * heading)
        else:
            turned = heading + length / r
            position += r * 1j * (np.exp(1j * heading) - np.exp(1j * turned))
            heading = turned
    options = []
    for first in (1, -1):
        for last in (1, -1):
            from_centre = position + first * radius * 1j * np.exp(1j * heading)
            to_centre = last * radius * 1j
            between, apart = to_centre - from_centre, abs(to_centre - from_centre)
            if first == last:
                straight = apart
                along = np.angle(between) if apart > 1e-9 else heading
            elif apart >= 2 * radius:
                straight = math.sqrt(apart**2 - 4 * radius**2)
                along = np.angle(between) + first * math.asin(2 * radius / apart)
            else:
                continue
            turn = lambda angle: 0.0 if angle % (2 * math.pi) > 2 * math.pi - 1e-6 else angle % (2 * math.pi)
            arcs = turn(first * (along - heading)) * radius, turn(last * (0.0 - along)) * radius
            options.append((arcs[0] + straight + arcs[1], [(arcs[0], first * radius), (straight, math.inf), (arcs[1], last * radius)]))
    _, best = min(options, key=lambda option: option[0])
    return [(float(length), float(r)) for length, r in best if length > 0.005]
