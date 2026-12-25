"""Tracks: a list of (length, signed radius) segments, resampled to a uniform step."""

import csv
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

TRACK_DIR = Path(__file__).resolve().parent.parent / "tracks"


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


def load_track(path):
    """Read a track CSV.

    Lines '# key: value' before the table set name, closed (yes/no), start_speed (m/s),
    endurance (yes/no) and note. The table has the columns length_m and radius_m;
    left turns are positive, right turns negative, straights 'inf'.
    """
    path = Path(path)
    if not path.exists() and (TRACK_DIR / f"{path}.csv").exists():
        path = TRACK_DIR / f"{path}.csv"
    settings, rows = {}, []
    for line in path.read_text().splitlines():
        if line.startswith("#"):
            key, _, value = line[1:].partition(":")
            settings[key.strip()] = value.strip()
        elif line.strip():
            rows.append(line)

    segments = []
    for number, row in enumerate(csv.DictReader(rows), start=1):
        length, radius = float(row["length_m"]), float(row["radius_m"])
        if not (length > 0 and math.isfinite(length)) or radius == 0 or math.isnan(radius):
            raise ValueError(f"{path}: segment {number} has a bad length or radius")
        segments.append((length, radius))
    if not segments:
        raise ValueError(f"{path}: no segments")
    if settings.get("closed") not in ("yes", "no"):
        raise ValueError(f"{path}: needs a line '# closed: yes' or '# closed: no'")
    return Track(
        name=settings.get("name", path.stem),
        segments=tuple(segments),
        closed=settings["closed"] == "yes",
        start_speed=float(settings.get("start_speed", 0.0)),
        endurance=settings.get("endurance") == "yes",
        note=settings.get("note", ""),
    )
