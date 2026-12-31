"""Finds and numbers a track's corners from the path driven around it.

The game does not share corner positions. A corner is where the path bends; a long
bend with two separate tight points counts as two corners. Several laps are combined
so that one driver's mistake does not invent a corner.
"""
import math
from statistics import median

STEP = 5.0                  # metres between points
SMOOTH = 3                  # points either side to average over
BEND = 1 / 400              # curvature that counts as turning (1 / radius in metres)
MIN_ANGLE = 12              # degrees: smaller bends are not numbered
DIP = 0.6                   # bend must relax to this share of the peak to split

# Official numbers, as distances (m) of each corner, for tracks where the automatic
# count differs because of gentle bends or several corners run together. {(track, layout): (track length, [distances])}
OFFICIAL = {
    ("Spielberg", "Spielberg_Modern"): (4307, [465, 1140, 1405, 2235, 2420, 2710, 3030, 3240, 3830, 4000]),
    ("Interlagos", "Interlagos_GP"): (4295, [380, 490, 620, 1455, 1630, 2080, 2210, 2360, 2490, 2780,
                                             2980, 3290, 3490, 3660, 4060]),
}


def _resample(data, count, length):
    ds, xs, zs = data["d"], data["x"], data["z"]
    points, j = [], 0
    for i in range(count):
        at = i * length / count
        while j < len(ds) - 2 and ds[j + 1] < at:
            j += 1
        span = ds[j + 1] - ds[j]
        f = min(1.0, max(0.0, (at - ds[j]) / span)) if span > 0 else 0.0
        points.append((xs[j] + f * (xs[j + 1] - xs[j]), zs[j] + f * (zs[j + 1] - zs[j])))
    return points


def _curvature(points):
    """Signed bend at each point; positive is a left turn as seen on the map."""
    n = len(points)
    turn = [0.0] * n        # no turning is measured across the finish line itself
    for i in range(1, n - 1):
        (ax, az), (bx, bz), (cx, cz) = points[i - 1], points[i], points[i + 1]
        if math.dist((ax, az), (bx, bz)) < 0.2 * STEP or math.dist((bx, bz), (cx, cz)) < 0.2 * STEP:
            continue        # the lap has no data here, so it has no direction either
        a = math.atan2(bz - az, bx - ax)
        b = math.atan2(cz - bz, cx - bx)
        turn[i] = (b - a + math.pi) % (2 * math.pi) - math.pi
    return [sum(turn[(i + k) % n] for k in range(-SMOOTH, SMOOTH + 1)) / ((2 * SMOOTH + 1) * STEP)
            for i in range(n)]


def _split(values, first, last):
    """Cuts one bend into parts, each with its own clear tightest point."""
    peak = max(range(first, last + 1), key=lambda i: values[i])
    for side in (range(peak, last + 1), range(peak, first - 1, -1)):
        low = peak
        for i in side:
            if values[i] < values[low]:
                low = i
            elif values[low] < DIP * values[i]:
                cut = low
                return _split(values, first, cut) + _split(values, cut + 1, last)
    return [(first, peak, last)]


def find(laps, length, name=None):
    """laps: list of column data. Returns corners in driving order."""
    count = max(20, round(length / STEP))
    paths = [_resample(data, count, length) for data in laps]
    bend = [median(values) for values in zip(*map(_curvature, paths))]
    size = [abs(v) for v in bend]
    parts, i = [], 0
    while i < count:
        if size[i] < BEND:
            i += 1
            continue
        j = i
        while j + 1 < count and size[j + 1] >= BEND and (bend[j + 1] > 0) == (bend[i] > 0):
            j += 1
        parts += _split(size, i, j)
        i = j + 1
    degrees = lambda a, b: math.degrees(sum(size[a:b + 1]) * STEP)
    parts = [p for p in parts if degrees(p[0], p[2]) >= MIN_ANGLE]

    official = OFFICIAL.get(name)
    if official and abs(official[0] - length) < 0.01 * length:
        numbered = []
        for at in official[1]:
            i = round(at / STEP)
            inside = next((p for p in parts if p[0] <= i <= p[2]), None)
            numbered.append((max(i - 8, inside[0]) if inside else i - 8, i,
                             min(i + 8, inside[2]) if inside else i + 8))
        parts = numbered

    path, corners = paths[0], []
    for number, (a, peak, b) in enumerate(parts, 1):
        (px, pz), (qx, qz) = path[(peak - 3) % count], path[(peak + 3) % count]
        dx, dz = qx - px, qz - pz
        long = math.hypot(dx, dz) or 1
        out = 1 if bend[peak % count] > 0 else -1      # labels go on the outside of the bend
        x, z = path[peak % count]
        corners.append({"n": number, "start": a * STEP, "apex": peak * STEP, "end": b * STEP,
                        "side": "left" if bend[peak % count] > 0 else "right",
                        "x": round(x, 1), "z": round(z, 1),
                        "ox": round(out * dz / long, 3), "oz": round(-out * dx / long, 3)})
    return corners
