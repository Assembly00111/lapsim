"""Find a track line in a picture: a GPS trace on a map, a satellite photo, a drawing.

Plain NumPy, so it runs in the browser without a large vision library. The steps are:
pixels of the line's colour -> connected shape -> one-pixel centre line -> ordered points.
"""

import numpy as np

from .trace import smooth, spaced, through_points

EDGE = 1  # empty border, so no step has to treat the edge of the picture specially


def find_line(picture, seed=None, tolerance=40, gap=2, any_colour=False):
    """Trace a line in an (h, w, 3) uint8 picture.

    seed: (column, row) of a pixel on the line; None tries the most line-like colours.
    any_colour: the line changes colour, as in a trace coloured by speed.
    Returns {"x", "y", "closed", "width", "coverage", "joined", "colour"} in pixels, y downwards.
    joined counts the places where a covered piece of the line was bridged.
    """
    colours, grainy = _colour_space(picture), False
    if seed is not None and not any_colour:
        grain = np.median(np.abs(np.diff(colours, axis=1)).sum(axis=2))
        if grain > 6:  # a photo: average the grain away
            colours, grainy = _blurred(colours, 2), True
        (column, row), contrast = _snap(colours, seed)
        colour = picture[row, column]
        # Asphalt and grass differ less than a drawn line and a map, so the limit follows the contrast.
        limit = tolerance if contrast < 8 else min(tolerance, 0.55 * contrast * tolerance / 40)
        mask = _like(colours, colours[row, column], limit)
        if grainy:
            mask = _box_count(mask, 2) > 12  # majority of the neighbourhood
        shape = _connected(mask, gap, (column, row))
        if shape is None:
            raise ValueError("no line was found at that place")
        return _trace(shape) | {"colour": colour.tolist()}

    candidates = [(_vivid(picture, tolerance), None)]
    if not any_colour:
        candidates += [(_like(colours, colours[r, c], tolerance), picture[r, c].tolist()) for r, c in _main_colours(picture)]
    found, best = None, 0.0
    for mask, colour in candidates:
        shape = _connected(mask, gap, seed)
        score = 0.0 if shape is None else _line_score(shape)
        if score > best:
            found, best = (shape, colour), score
    if found is None:
        raise ValueError("no line was found; click on the track line, or trace it by hand")
    shape, colour = found
    if colour is not None:
        # The choice may have been the blurred rim of the line, so look again with the colour of its core.
        core = thin(shape["mask"])
        rows, columns = (axis + offset for axis, offset in zip(np.nonzero(core), (shape["top"], shape["left"])))
        middle = np.median(colours[rows, columns], axis=0)
        at = np.argmin(((colours[rows, columns] - middle) ** 2).sum(axis=1))
        again = _connected(_like(colours, middle, tolerance), gap, (columns[at], rows[at]))
        if again is not None and _line_score(again) > 0.7 * best:
            shape, colour = again, picture[rows[at], columns[at]].tolist()
    return _trace(shape) | {"colour": colour}


# --- which pixels belong to the line ---


def _colour_space(picture):
    """Brightness counts half as much as hue, so shading and blurred edges matter less."""
    r, g, b = np.moveaxis(picture.astype(np.float32), 2, 0)
    return np.stack([(r + g + b) / 6, r - g, 0.5 * (r + g) - b], axis=2) * 0.6


def _blurred(colours, r):
    padded = np.pad(colours, ((r, r), (r, r), (0, 0)), mode="edge").astype(np.float64)
    total = np.pad(padded.cumsum(0).cumsum(1), ((1, 0), (1, 0), (0, 0)))
    n = 2 * r + 1
    return (total[n:, n:] - total[:-n, n:] - total[n:, :-n] + total[:-n, :-n]) / n**2


def _like(colours, colour, tolerance):
    return ((colours - colour) ** 2).sum(axis=2) < tolerance**2


def _vivid(picture, tolerance):
    return np.ptp(picture.astype(np.int16), axis=2) > 200 - 2 * tolerance


def _snap(colours, seed):
    """((column, row), contrast): the pixel near a click that stands out most from its surroundings.

    Lines are thin and fingers are not, so a click may miss by a few pixels.
    """
    h, w = colours.shape[:2]
    column, row = (int(np.clip(round(v), 0, size - 1)) for v, size in zip(seed, (w, h)))
    window = lambda r: (slice(max(0, row - r), row + r + 1), slice(max(0, column - r), column + r + 1))
    around = np.median(colours[window(35)].reshape(-1, 3), axis=0)
    near = window(5)
    different = ((colours[near] - around) ** 2).sum(axis=2)
    r, c = np.indices(different.shape)
    distance = np.hypot(r + near[0].start - row, c + near[1].start - column)
    if different[distance < 1][0] > 0.5 * different.max():
        return (column, row), float(np.sqrt(different[distance < 1][0]))  # already on the line
    r, c = np.unravel_index(np.argmax(different - 5 * distance**2), different.shape)
    return (c + near[1].start, r + near[0].start), float(np.sqrt(different[r, c]))


def _main_colours(picture, count=14):
    """One pixel (row, column) of each common colour; vivid colours count more."""
    coarse = (picture >> 5).astype(np.int32)
    index = (coarse[..., 0] << 6 | coarse[..., 1] << 3 | coarse[..., 2]).ravel()
    amount = np.bincount(index, minlength=512).astype(float)
    bins = np.arange(512)
    levels = np.stack([bins >> 6, bins >> 3 & 7, bins & 7])
    amount[amount < 100] = 0
    weight = amount**0.5 * (1 + np.ptp(levels, axis=0))
    chosen = [b for b in np.argsort(weight)[::-1][:count] if weight[b] > 0]
    flat = picture.reshape(-1, 3).astype(float)
    places = []
    for b in chosen:
        members = np.flatnonzero(index == b)
        middle = np.median(flat[members], axis=0)
        places.append(divmod(int(members[np.argmin(((flat[members] - middle) ** 2).sum(axis=1))]), picture.shape[1]))
    return places


# --- connected shape ---


def _box_count(mask, r):
    """Sum over the square of half-width r around each pixel; for a mask, how many pixels are set."""
    total = np.pad(np.pad(mask, r).astype(np.int64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    n = 2 * r + 1
    return total[n:, n:] - total[:-n, n:] - total[n:, :-n] + total[:-n, :-n]


def _close_gaps(mask, r):
    if r <= 0:
        return mask
    wide = _box_count(np.pad(mask, 2 * r), r) > 0
    return (_box_count(wide, r) == (2 * r + 1) ** 2)[2 * r : -2 * r, 2 * r : -2 * r]


def label(mask, diagonal=True):
    """(numbered shapes, 0 = empty; pixels in each number). Joins horizontal runs row by row."""
    h, w = mask.shape
    edges = np.diff(np.pad(mask, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    rows, starts = np.nonzero(edges == 1)
    ends = np.nonzero(edges == -1)[1]
    parent = list(range(len(rows)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first = np.searchsorted(rows, np.arange(h + 1)).tolist()
    begin, stop, reach = starts.tolist(), ends.tolist(), int(diagonal)
    for row in range(1, h):
        above, above_end, here, here_end = first[row - 1], first[row], first[row], first[row + 1]
        while above < above_end and here < here_end:
            if begin[above] < stop[here] + reach and begin[here] < stop[above] + reach:
                a, b = root(above), root(here)
                if a != b:
                    parent[max(a, b)] = min(a, b)
            if stop[above] < stop[here]:
                above += 1
            else:
                here += 1
    roots = np.array([root(i) for i in range(len(parent))], dtype=np.int64)
    _, numbers = np.unique(roots, return_inverse=True)
    lengths = ends - starts
    marks = np.zeros(h * w + 1, dtype=np.int64)
    np.add.at(marks, rows * w + starts, numbers + 1)
    np.add.at(marks, rows * w + ends, -(numbers + 1))
    areas = np.bincount(numbers + 1, weights=lengths, minlength=1) if len(rows) else np.zeros(1)
    return marks[:-1].cumsum().reshape(h, w), areas


def _connected(mask, gap, seed):
    """The shape at the seed, or the one that extends furthest, cropped, with small holes filled."""
    if not 50 < mask.sum() < 0.6 * mask.size:
        return None
    mask = _close_gaps(mask, gap)
    shapes, areas = label(mask)
    if len(areas) < 2:
        return None
    if seed is not None:
        rows, columns = np.nonzero(mask)
        near = np.argmin((columns - seed[0]) ** 2 + (rows - seed[1]) ** 2)
        if np.hypot(columns[near] - seed[0], rows[near] - seed[1]) > 15:
            return None
        chosen = shapes[rows[near], columns[near]]
    else:
        size = lambda k: np.hypot(*(np.ptp(axis) for axis in np.nonzero(shapes == k)))
        chosen = max(np.argsort(areas)[::-1][:4], key=lambda k: size(k) if areas[k] > 50 else 0)
    rows, columns = np.nonzero(shapes == chosen)
    if len(rows) < 50:
        return None
    top, left = rows.min(), columns.min()
    shape = np.zeros((np.ptp(rows) + 1 + 2 * EDGE, np.ptp(columns) + 1 + 2 * EDGE), dtype=bool)
    shape[rows - top + EDGE, columns - left + EDGE] = True
    holes, sizes = label(~shape, diagonal=False)
    small = sizes < max(12, 2 * _width(shape) ** 2)
    small[0] = False
    small[holes[0, 0]] = False
    filled = shape | small[holes]
    return {"mask": filled, "left": left - EDGE, "top": top - EDGE, "picture": mask.shape, "pieces": (shapes, areas, chosen)}


def _width(mask):
    """Average thickness: area divided by half the length of its outline."""
    outline = np.count_nonzero(mask[1:] != mask[:-1]) + np.count_nonzero(mask[:, 1:] != mask[:, :-1])
    return 2 * mask.sum() / max(1, 0.8 * outline)


def _line_score(shape):
    """Long, thin and closed scores high; blobs, frames and small marks score zero."""
    mask, (h, w) = shape["mask"], shape["picture"]
    height, width = mask.shape
    thickness, across = _width(mask), np.hypot(height, width)
    touches = (shape["left"] <= 0) + (shape["top"] <= 0) + (shape["left"] + width >= w) + (shape["top"] + height >= h)
    if thickness > 0.08 * across or across < 0.2 * np.hypot(h, w) or touches > 1:
        return 0.0
    holes, sizes = label(~mask, diagonal=False)
    sizes[0] = sizes[holes[0, 0]] = 0
    enclosed = sizes.max() / mask.size
    length = mask.sum() / thickness
    if length > 12 * across:  # a street network, not a track
        return 0.0
    # Thicker is better up to a point: the blurred rim of a line has the same shape as the line.
    return across * (4 if enclosed > 0.05 else 1) * (1 - thickness / (0.1 * across)) * min(thickness, 10) ** 0.5


# --- centre line ---


def _around(m):
    """The eight neighbours of every inner pixel, clockwise from above."""
    return [m[:-2, 1:-1], m[:-2, 2:], m[1:-1, 2:], m[2:, 2:], m[2:, 1:-1], m[2:, :-2], m[1:-1, :-2], m[:-2, :-2]]


def thin(mask):
    """One-pixel centre line (Zhang and Suen, 1984)."""
    mask = np.pad(mask, 1)
    while True:
        changed = False
        for first in (True, False):
            n = _around(mask)
            count = sum(p.astype(np.int8) for p in n)
            steps = sum((~a & b).astype(np.int8) for a, b in zip(n, n[1:] + n[:1]))
            up, right, down, left = n[0], n[2], n[4], n[6]
            sides = ~(up & right & down) & ~(right & down & left) if first else ~(up & right & left) & ~(up & down & left)
            remove = mask[1:-1, 1:-1] & (count >= 2) & (count <= 6) & (steps == 1) & sides
            if remove.any():
                mask[1:-1, 1:-1] &= ~remove
                changed = True
        if not changed:
            return mask[1:-1, 1:-1]


def _centred(mask, rows, columns, width):
    """Move each point to the middle of the line around it. Averages out ragged edges."""
    r = max(1, round(0.5 * width))
    at = lambda values: _box_count(values, r)[rows, columns]
    row, column = np.indices(mask.shape)
    count = at(mask)
    return at(mask * row) / count, at(mask * column) / count


def _trace(shape):
    points, closed, width, coverage = _centre_line(shape["mask"])
    if coverage < 0.2:  # a web of roads and roofs of one colour, not a track line
        raise ValueError("no single line stands out there; trace it by hand")
    points += (shape["top"], shape["left"])
    joined = 0
    if not closed:
        points, closed, joined = _join_pieces(points, shape, width)
    if len(points) < 20:
        raise ValueError("the line found is too short; click on the track line, or trace it by hand")
    return {
        "x": points[:, 1], "y": points[:, 0], "closed": bool(closed), "width": float(width),
        "coverage": coverage, "joined": joined,
    }


def _join_pieces(points, shape, width):
    """Bridge places where a marker or a label covers the line: (points, closed, bridges)."""
    shapes, areas, chosen = shape["pieces"]
    jump, joined = 6 * width + 20, 0
    pieces = []
    for k in np.argsort(areas)[::-1][:30]:
        if k == chosen or areas[k] < max(30, 0.02 * areas[chosen]):
            continue
        rows, columns = np.nonzero(shapes == k)
        top, left = rows.min() - EDGE, columns.min() - EDGE
        mask = np.zeros((np.ptp(rows) + 1 + 2 * EDGE, np.ptp(columns) + 1 + 2 * EDGE), dtype=bool)
        mask[rows - top, columns - left] = True
        if not 0.5 * width < _width(mask) < 2 * width:
            continue
        piece, loop, _, _ = _centre_line(mask)
        if not loop and len(piece) > 3:
            pieces.append(piece + (top, left))
    apart = lambda a, b: float(np.hypot(*(a - b)))
    while pieces:
        options = []
        for i, piece in enumerate(pieces):
            options += [(apart(points[-1], piece[0]), i, 0), (apart(points[-1], piece[-1]), i, 1),
                        (apart(points[0], piece[-1]), i, 2), (apart(points[0], piece[0]), i, 3)]
        distance, i, how = min(options)
        if distance > jump or distance > apart(points[0], points[-1]) and joined:
            break
        piece = pieces.pop(i)
        piece = piece[::-1] if how in (1, 3) else piece
        points = np.concatenate([points, piece] if how < 2 else [piece, points])
        joined += 1
    closed = len(points) > 20 and apart(points[0], points[-1]) < jump and 4 * jump < len(points)
    return points, closed, joined + int(closed)


def _centre_line(shape_mask):
    """(points as rows and columns, closed, width, share of the line used) for one connected shape.

    The thin line is cut at its junctions into branches. At each junction the branches that point
    most directly at each other are joined, so a crossing is driven straight on and a side road is
    left out. The longest chain of branches is the track.
    """
    width = _width(shape_mask)
    line = np.pad(thin(shape_mask), 1)
    n = _around(line)
    steps = sum((~a & b).astype(np.int8) for a, b in zip(n, n[1:] + n[:1]))
    junctions = np.zeros_like(line)
    junctions[1:-1, 1:-1] = line[1:-1, 1:-1] & (steps >= 3)
    # An exact crossing thins to a 2 x 2 block in which no single pixel has three branches.
    junctions[:-1, :-1] |= line[:-1, :-1] & line[1:, :-1] & line[:-1, 1:] & line[1:, 1:]
    size = int(0.6 * width + 3)
    zones, _ = label(_box_count(junctions, size) > 0)
    branches = _branches(line & (zones == 0))
    look = int(2 * width + 10)

    # Which junction, if any, each end of each branch reaches.
    ends, touched = {}, [set() for _ in branches]
    for k, branch in enumerate(branches):
        for side, (r, c) in ((0, branch[0]), (1, branch[-1])):
            near = [
                (abs(a) + abs(b), int(zones[r + a, c + b]))
                for a in range(-2, 3)
                for b in range(-2, 3)
                if 0 <= r + a < zones.shape[0] and 0 <= c + b < zones.shape[1] and zones[r + a, c + b]
            ]
            if near:
                ends[k, side] = min(near)[1]
                touched[k] |= {zone for _, zone in near}
    # A short branch between two junctions is one crossing at a flat angle: treat it as one junction.
    group = list(range(int(zones.max()) + 1))

    def root(i):
        while group[i] != i:
            i = group[i]
        return i

    dropped = set()
    for k, branch in enumerate(branches):
        joins = {root(zone) for zone in touched[k]}
        if len(branch) < 3 * width + 6 and len(joins) > 1:
            for zone in joins:
                group[zone] = min(joins)
            dropped.add(k)
        elif ((k, 0) in ends) != ((k, 1) in ends) and len(branch) < 1.5 * width + 6:
            dropped.add(k)  # a spur left by thinning
    meeting = {}
    for (k, side), zone in ends.items():
        if k not in dropped:
            meeting.setdefault(root(zone), []).append((k, side))

    def leaving(k, side):
        branch = branches[k] if side == 0 else branches[k][::-1]
        way = branch[min(look, len(branch) - 1)] - branch[0]
        return way / (np.hypot(*way) or 1.0)

    partner = {}
    for members in meeting.values():
        pairs = sorted(
            (float(leaving(*p) @ leaving(*q)), p, q) for i, p in enumerate(members) for q in members[i + 1 :]
        )
        for _, p, q in pairs:  # most opposite directions first
            if p not in partner and q not in partner:
                partner[p], partner[q] = q, p

    def chain(k, side):
        """Branches driven after leaving branch k through this side: (list of (branch, entry side), closed)."""
        path, here = [], (k, side)
        while here in partner:
            here = partner[here]
            if here[0] == k:
                return path, here[1] != side
            path.append(here)
            here = (here[0], 1 - here[1])
        return path, False

    best, best_length, best_closed, seen = None, 0, False, set(dropped)
    for k in sorted(range(len(branches)), key=lambda k: -len(branches[k])):
        if k in seen:
            continue
        onward, closed = chain(k, 1)
        parts = [branches[k]] + [branches[j] if side == 0 else branches[j][::-1] for j, side in onward]
        if not closed:
            back, _ = chain(k, 0)
            parts = [branches[j][::-1] if side == 0 else branches[j] for j, side in back][::-1] + parts
            seen |= {j for j, _ in back}
        seen |= {k} | {j for j, _ in onward}
        length = sum(len(part) for part in parts)
        if length > best_length:
            best, best_length, best_closed = np.concatenate(parts), length, closed
    if best is None:
        raise ValueError("the line found is too short; click on the track line, or trace it by hand")
    if not ends and max(abs(best[0] - best[-1])) <= 2 and len(best) > 20:
        best_closed = True  # a plain ring
    coverage = float(min(1.0, best_length / max(1, sum(len(b) for b in branches))))
    rows, columns = (best - 1).T
    return np.stack(_centred(shape_mask, rows, columns, width), axis=1), best_closed, width, coverage


def _branches(line):
    """The pixels of each separate piece of a thin line without junctions, in order."""
    numbers, _ = label(line)
    rows, columns = np.nonzero(line)
    order = np.argsort(numbers[rows, columns], kind="stable")
    rows, columns = rows[order], columns[order]
    cuts = np.flatnonzero(np.diff(numbers[rows, columns])) + 1
    result = []
    beside = [(0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)]
    for r, c in zip(np.split(rows, cuts), np.split(columns, cuts)):
        left = set(zip(r.tolist(), c.tolist()))
        # The pixel reached last when spreading out from anywhere is an end of the piece.
        front, reached = [(int(r[0]), int(c[0]))], {(int(r[0]), int(c[0]))}
        while front:
            here = front[-1]
            front = [p for q in front for a, b in beside if (p := (q[0] + a, q[1] + b)) in left and p not in reached and not reached.add(p)]
        path, best = [here], []
        left.remove(here)
        while path:
            here = next((p for a, b in beside if (p := (path[-1][0] + a, path[-1][1] + b)) in left), None)
            if here is not None:
                path.append(here)
                left.remove(here)
                continue
            if len(path) > len(best):
                best = path.copy()
            if len(best) - len(path) > 8 or not left:  # more than a spur: this was the other end
                break
            path.pop()
        result.append(np.array(best))
    return result


# --- following a road between clicks ---


def follow_road(picture, x, y, closed):
    """Pull a rough line, clicked along a road, to the middle of that road.

    For photos, where the road has the same colour as other roads and roofs, so colour alone cannot
    find it. Across the line, look for a band of the road's colour with something else on both sides;
    then take the best continuous path through all those cross-sections (dynamic programming).
    Returns {"x", "y", "width", "sure"}: sure is the share of the line where the band stands out.
    """
    reach = REACH * max(picture.shape[:2])
    x, y = np.asarray(x, float), np.asarray(y, float)
    if closed:
        # People finish a lap by clicking on or past the start; the line would then double back on itself.
        start = x[:4] + 1j * y[:4]
        while len(x) > 5 and _distance(x[-1] + 1j * y[-1], start) < reach:
            x, y = x[:-1], y[:-1]
    colours = _blurred(_colour_space(picture), 1).astype(np.float32)
    # Many clicks may miss a narrow road, so try each colour that was clicked: only the colour of the
    # road makes a band with something else on both sides.
    choices = _groups(_at(colours, x, y))
    x, y = spaced(*through_points(x, y, closed), 1.0, closed)
    road = max(choices, key=lambda colour: _pull(colours, colour, x, y, closed, reach)[3].mean())
    for reach in (reach, 0.7 * reach):
        x, y, half, clear = _pull(colours, road, x, y, closed, reach)
        x, y = smooth(x, y, closed, 3 * half)  # a road cannot wiggle faster than its own width
        x, y = spaced(x, y, 1.0, closed)
        # Light and tarmac change along the lap, so compare with the road's own colour nearby.
        along = _at(colours, x, y)
        n = min(60, len(along) // 4)
        padded = np.pad(along, ((n, n), (0, 0)), mode="wrap" if closed else "edge")
        road = np.median(np.lib.stride_tricks.sliding_window_view(padded, 2 * n + 1, axis=0), axis=2)
    return {"x": x, "y": y, "width": 2 * half, "sure": float((clear > 3).mean())}


REACH = 0.016  # how far from the clicked line to look, as a share of the picture's longer side



def _groups(clicked, near=8.0, most=3):
    """The main colours among the clicked ones, largest group first, each as a 1 x 3 array."""
    groups = []
    while len(clicked) and len(groups) < most:
        alike = ((clicked[:, None] - clicked) ** 2).sum(axis=2) < near**2
        members = alike[alike.sum(axis=1).argmax()]
        groups.append(np.median(clicked[members], axis=0)[None])
        clicked = clicked[~members]
    return groups


def _distance(point, line):
    """From a point to a line through a few points, all as complex numbers."""
    along = np.diff(line)
    share = np.clip(((point - line[:-1]) * along.conj()).real / np.maximum(np.abs(along) ** 2, 1e-9), 0, 1)
    return np.abs(point - line[:-1] - share * along).min()


def _at(colours, x, y):
    h, w = colours.shape[:2]
    return colours[np.clip(np.rint(y), 0, h - 1).astype(int), np.clip(np.rint(x), 0, w - 1).astype(int)]


def _pull(colours, road, x, y, closed, reach):
    step = 0.5
    halves = np.geomspace(1.5, 1.6 * reach, 11)
    margin = 1.5 * halves[-1] + 3
    offsets = np.arange(-round(reach / step), round(reach / step) + 1) * step
    wide = np.arange(-round((reach + margin) / step), round((reach + margin) / step) + 1) * step

    points = x + 1j * y
    if closed:
        ahead = np.roll(points, -4) - np.roll(points, 4)
    else:
        ahead = np.gradient(points)
    across = 1j * ahead / np.maximum(np.abs(ahead), 1e-9)
    places = points[:, None] + across[:, None] * wide
    road = np.broadcast_to(road, (len(points), 3)) if len(road) != len(points) else road
    unlike = np.sqrt(((_at(colours, places.real, places.imag) - road[:, None]) ** 2).sum(axis=2))
    total = np.pad(np.minimum(unlike, 25.0).cumsum(axis=1), ((0, 0), (1, 0)))
    middle = np.arange(len(offsets)) + round(margin / step)

    def mean(low, high):  # over the offsets middle+low .. middle+high, in steps
        return (total[:, middle + high + 1] - total[:, middle + low]) / (high - low + 1)

    def band(half):
        inner = round(half / step)
        outer = round(1.5 * half / step) + 2
        # The weaker side counts most: beside a run-off or a joining road only one side stands out.
        left, right = mean(-outer, -inner - 1), mean(inner + 1, outer)
        return 0.7 * np.minimum(left, right) + 0.3 * np.maximum(left, right) - mean(-inner, inner)

    bands = [band(half) for half in halves]
    # Slightly narrower and wider bands agree only in the middle of the road.
    contrast = np.stack([(a + 2 * b + c) / 4 for a, b, c in zip(bands, bands[1:], bands[2:])], axis=1)
    path, worth = _best_paths(contrast - 6.0 * (offsets / reach) ** 2, closed)
    best = int(worth.argmax())
    path = path[:, best]
    moved = points + across * offsets[path]
    return moved.real, moved.imag, float(halves[best + 1]), contrast[np.arange(len(path)), best, path]


def _best_paths(gain, closed):
    """The best path along the rows for each width, moving at most one column per row.

    gain is (rows, widths, columns). Returns (rows, widths) column numbers and the mean gain of each width.
    """
    n = len(gain)
    lead = min(n, 80) if closed else 0
    rows = np.arange(-lead, n + lead) % n
    total, back = gain[rows[0]].copy(), np.zeros((len(rows), *gain.shape[1:]), dtype=np.int8)
    side = 1.5  # cost of moving sideways, so noise does not make the line wander
    for i, row in enumerate(rows[1:], 1):
        from_left, from_right = np.full((2, *total.shape), -np.inf)
        from_left[:, 1:], from_right[:, :-1] = total[:, :-1] - side, total[:, 1:] - side
        best = np.maximum(np.maximum(from_left, from_right), total)
        back[i] = np.where(best == total, 0, np.where(best == from_left, -1, 1))
        total = best + gain[row]
    widths = np.arange(gain.shape[1])
    path = np.empty((len(rows), len(widths)), dtype=int)
    path[-1] = total.argmax(axis=1)
    for i in range(len(rows) - 1, 0, -1):
        path[i - 1] = path[i] + back[i, widths, path[i]]
    path = path[lead : lead + n]
    return path, gain[np.arange(n)[:, None], widths, path].mean(axis=0)
