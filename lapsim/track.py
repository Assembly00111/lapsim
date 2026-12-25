"""Tracks: a list of (length, signed radius) segments, resampled to a uniform step."""

import csv
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

TRACK_DIR = Path(__file__).resolve().parent.parent / "tracks"
SAMPLE_TRACKS = ("autocross", "tight_autocross", "fast_autocross", "endurance", "skidpad", "acceleration")


@dataclass(frozen=True)
class Track:
    name: str
    segments: tuple  # ((length m, signed radius m), ...); straight = infinite radius
    closed: bool  # True: flying lap. False: standing or rolling start, free finish
    start_speed: float = 0.0  # m/s, open tracks only
    endurance: bool = False  # True: use this lap to estimate endurance energy
    note: str = ""

    @property
    def length(self):
        return sum(length for length, _ in self.segments)

    def resample(self, step):
        """Return (cell length, signed curvature of each cell).

        The cell length is the closest to `step` that fits a whole number of cells.
        A cell that spans two segments gets the length-weighted average of their
        curvature magnitudes. Averaging signed values would turn the middle of a
        left-right change of direction into a short straight that does not exist.
        """
        lengths = np.array([length for length, _ in self.segments])
        curvatures = np.array([0.0 if math.isinf(r) else 1.0 / r for _, r in self.segments])
        distance = np.concatenate([[0.0], np.cumsum(lengths)])
        heading = np.concatenate([[0.0], np.cumsum(lengths * curvatures)])
        turning = np.concatenate([[0.0], np.cumsum(lengths * np.abs(curvatures))])
        cells = max(1, round(distance[-1] / step))
        nodes = np.linspace(0.0, distance[-1], cells + 1)
        ds = distance[-1] / cells
        magnitude = np.diff(np.interp(nodes, distance, turning)) / ds
        direction = np.diff(np.interp(nodes, distance, heading))
        return ds, np.copysign(magnitude, direction)

    def outline(self, step):
        """Map of the driven line: x and y (m) at the nodes used by resample().

        Drawn exactly as the segments describe it, starting at the origin and heading along x.
        """
        lengths = np.array([length for length, _ in self.segments])
        curvatures = np.array([0.0 if math.isinf(r) else 1.0 / r for _, r in self.segments])
        distance = np.concatenate([[0.0], np.cumsum(lengths)])
        heading = np.concatenate([[0.0], np.cumsum(lengths * curvatures)])
        nodes = np.linspace(0.0, distance[-1], max(1, round(distance[-1] / step)) + 1)
        middle = np.interp(0.5 * (nodes[:-1] + nodes[1:]), distance, heading)
        ds = np.diff(nodes)
        x = np.concatenate([[0.0], np.cumsum(ds * np.cos(middle))])
        y = np.concatenate([[0.0], np.cumsum(ds * np.sin(middle))])
        return x, y

    def closing_error(self, step):
        """(distance m, angle degrees) between the end of the last segment and the start."""
        x, y = self.outline(step)
        turning = math.degrees(sum(0.0 if math.isinf(r) else length / r for length, r in self.segments))
        return math.hypot(x[-1], y[-1]), abs((turning + 180) % 360 - 180)


def load_track(path):
    """Read a track CSV by path, or a sample track by name."""
    path = Path(path)
    if not path.exists() and (TRACK_DIR / f"{path}.csv").exists():
        path = TRACK_DIR / f"{path}.csv"
    return parse_track(path.read_text(encoding="utf-8-sig"), path.stem)


def parse_track(text, name):
    """Turn the text of a track CSV into a Track. `name` is used if the file has none.

    Lines '# key: value' before the table set name, closed (yes/no), start_speed (m/s),
    endurance (yes/no) and note. The table has the columns length_m and radius_m;
    left turns are positive, right turns negative, straights 'inf'.
    """
    settings, rows = {}, []
    for line in text.lstrip("\ufeff").splitlines():
        line = line.strip()
        if line.lstrip('"').startswith("#"):
            line = line.strip('",')
            key, _, value = line[1:].partition(":")
            settings[key.strip().lower()] = value.strip().rstrip(",").strip()  # Excel adds commas
        elif line.strip(","):
            rows.append(line)

    table = csv.DictReader(rows, skipinitialspace=True)
    if not {"length_m", "radius_m"} <= set(table.fieldnames or ()):
        raise ValueError(f"{name}: needs a header row with length_m and radius_m")
    segments = []
    for number, row in enumerate(table, start=1):
        try:
            length, radius = float(row["length_m"]), float(row["radius_m"])
        except (TypeError, ValueError):
            raise ValueError(f"{name}: segment {number} needs a number for length_m and radius_m") from None
        if not (length > 0 and math.isfinite(length)) or radius == 0 or math.isnan(radius):
            raise ValueError(f"{name}: segment {number} has a bad length or radius")
        segments.append((length, radius))
    if not segments:
        raise ValueError(f"{name}: no segments")
    if settings.get("closed") not in ("yes", "no"):
        raise ValueError(f"{name}: needs a line '# closed: yes' or '# closed: no'")
    try:
        start_speed = float(settings.get("start_speed", 0.0))
    except ValueError:
        start_speed = math.nan
    if not (0 <= start_speed < math.inf):
        raise ValueError(f"{name}: start_speed must be a number in m/s, zero or more")
    return Track(
        name=settings.get("name") or name,
        segments=tuple(segments),
        closed=settings["closed"] == "yes",
        start_speed=start_speed,
        endurance=settings.get("endurance") == "yes",
        note=settings.get("note", ""),
    )
