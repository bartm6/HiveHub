"""Finds your hive on a picture of the game: how big it is, where it is, and which of its 50 slots are unlocked.

The game comes closer to a hive with fewer slots: with 25 of them everything is almost twice as big as with 50. And it also
changes a bit from time to time. So the macro measures it every time, by the golden edges around the bees.
"""
from __future__ import annotations

import cv2
import numpy as np

# The middle of the cells when the hive has its usual size, in a window that is 2160 high. Left and right are counted
# from the middle of the window. Every next row is 185.1 lower. Measured on real pictures, to a pixel exactly, because
# that is also how high the text about a bee stands.
CELL_X = (-385, -193, -1, 191, 383)
CELL_Y = (389.4, 296.9, 389.4, 296.9, 389.4)
ROW = 185.1
USUAL = (1.0, 0.0, 0.0)  # size, right, down

# How the game shows a hive with 5 rows of slots, and what every next row changes: how many rows fit in the height of the
# window, and how many rows the middle of the lowest cells is below the middle of the window.
FIT, LOW = (6.62, 1.05), (2.594, 0.521)
LOWEST = CELL_Y[0] + ROW * 9 - 1080


def usual_place(rows: float) -> tuple[float, float, float]:
    """Where the game shows a hive with so many rows."""
    size = 2160 / ROW / (FIT[0] + FIT[1] * (rows - 5))
    return size, 0.0, ((LOW[0] + LOW[1] * (rows - 5)) * ROW - LOWEST) * size


def rows_of(place) -> int:
    """How many rows a hive at this place has. Only a hive with that many has its lowest cells this far below the middle."""
    size, _, down = place[:3]
    return min(10, max(5, round(5 + ((LOWEST * size + down) / ROW / size - LOW[0]) / LOW[1])))


def _at(pixels: np.ndarray, places: np.ndarray, size: float, right=0.0, down=0.0) -> np.ndarray:
    """The colours at places that are counted from the middle of the picture, for a hive of this size.

    `right` and `down` can also be lists, to look at many shifts at once.
    """
    high, wide = pixels.shape[:2]
    zoom = high / 2160
    x = np.rint(wide / 2 + np.add.outer(places[:, 0] * size, right) * zoom)
    y = np.rint(high / 2 + np.add.outer(places[:, 1] * size, down) * zoom)
    return pixels[np.clip(y, 0, high - 1).astype(int), np.clip(x, 0, wide - 1).astype(int)].astype(np.int16)


# ---------------------------------------------------------- the golden edges


_CORNERS = np.array([(-74.5, -93), (74.5, -93), (148, 0), (74.5, 93), (-74.5, 93), (-148, 0)])
_RIM = _CORNERS * 1.007 + (0, 2.8)  # exactly where the edges end, compared with the middle of a cell


def _around(part: float, many: int) -> np.ndarray:
    """Points on the six sides of a cell, on a part of the way from its middle to its edge."""
    along = (np.arange(many) + 0.5) / many
    return np.concatenate([a + np.multiply.outer(along, b - a) for a, b in zip(_CORNERS, np.roll(_CORNERS, -1, axis=0))]) * part


_EDGES = np.concatenate([_around(0.95, 4), _around(0.89, 4)])
_INSIDES = np.concatenate([_around(0.55, 2), _around(0.3, 1), [(0, 0)]])
_POINTS = np.concatenate([_EDGES, _INSIDES])
_ENDS = [int(i) for side in (0, 1) for i in (_POINTS[:, side].argmin(), _POINTS[:, side].argmax())]  # the points that are furthest from the middle
_WEIGHTS = np.concatenate([np.full(len(_EDGES), 1 / len(_EDGES)), np.full(len(_INSIDES), -1 / len(_INSIDES))]).astype(np.float32)


def _golden(pixels: np.ndarray, high: int = 1080, strong: int = 185) -> np.ndarray:
    """Which parts of a picture have the colour of the edges around a bee, on a picture that is at most this high."""
    if pixels.shape[0] > high:
        pixels = cv2.resize(pixels, None, fx=high / pixels.shape[0], fy=high / pixels.shape[0], interpolation=cv2.INTER_AREA)
    colour, much, bright = cv2.split(cv2.cvtColor(pixels, cv2.COLOR_BGR2HSV))
    return ((colour >= 17) & (colour <= 31) & (much > strong) & (bright > 100)).astype(np.float32)


def _bees(golden: np.ndarray, size: float, right: float, downs, rows=range(10)) -> np.ndarray:
    """How much every cell looks like there is a bee in it: golden edges around something that isn't golden itself, from 0 to 1.
    As [down, column, row]. A cell that isn't completely on the picture doesn't count."""
    high, wide = golden.shape
    zoom = high / 2160
    x = np.add.outer(np.array(CELL_X, float), _POINTS[:, 0]) * size + right  # [column, point]
    y = np.add.outer(np.add.outer(np.array(CELL_Y), ROW * np.array(rows)) - 1080, _POINTS[:, 1]) * size  # [column, row, point]
    x = (wide / 2 + x * zoom + 0.5).astype(np.int32)[None, :, None]
    y = (high / 2 + np.add.outer(np.asarray(downs, float), y) * zoom + 0.5).astype(np.int32)  # [down, column, row, point]
    there = ((x[..., _ENDS] >= 0) & (x[..., _ENDS] < wide)).all(axis=-1) & ((y[..., _ENDS] >= 0) & (y[..., _ENDS] < high)).all(axis=-1)
    index = np.clip(y, 0, high - 1) * wide + np.clip(x, 0, wide - 1)
    return golden.ravel().take(index) @ _WEIGHTS * there


def _many(bees: np.ndarray) -> np.ndarray:
    """About how many bees there are. The golden edges of a bee also are on one side of the cells around it, and that doesn't count."""
    return np.clip((bees - 0.2) / 0.6, 0, 1).sum(axis=(-2, -1))


def _odd(size: float, downs, bees) -> np.ndarray:
    """How strange it is to find so many bees at these places in a hive of this size. It says as much as a few bees, so when there
    are a lot of them it doesn't matter."""
    by_size = 5 + (2160 / ROW / size - FIT[0]) / FIT[1]
    by_place = 5 + ((LOWEST + np.asarray(downs, float) / size) / ROW - LOW[0]) / LOW[1]
    away = np.minimum(np.abs(by_size - by_place) / 0.3, 3) ** 2 + np.clip((5 - by_place) / 0.15, 0, 3) ** 2
    return 0.4 * away + 0.15 * np.maximum(0, 3 * (by_size - 1) - bees) * (by_size > 5.5)  # nobody has much more slots than bees


def _by_its_bees(golden: np.ndarray) -> tuple[float, float, float, float]:
    """The place where the most bees are, and how many of them there are about."""
    soft = cv2.blur(golden, (3, 3))
    best = (-99.0, *USUAL)
    for size in np.arange(0.9, 1.92, 0.0125):
        # All rows look the same, so it only looks at different heights of one row. Which row is the lowest follows from the size.
        first = usual_place(5 + (2160 / ROW / size - FIT[0]) / FIT[1])[2] - ROW * size / 2
        downs = first + np.arange(0, ROW * size, 12)
        found = _many(_bees(soft, size, 0, downs, range(-5, 12)))
        found -= _odd(size, downs, found)
        i = int(found.argmax())
        best = max(best, (float(found[i]), float(size), 0.0, float(downs[i])))
    _, size, right, down = best
    for step in (8, 4):
        tries = []
        for a in size + np.arange(-1, 2) * step / 1000:
            for b in (right - step, right, right + step):
                downs = down + np.arange(-1, 2) * step
                found = _many(_bees(soft, a, b, downs))
                found -= _odd(a, downs, found) + (b / 20) ** 2
                tries += [(float(v), float(a), float(b), float(c)) for v, c in zip(found, downs)]
        _, size, right, down = max(tries)
    return size, right, down, float(_many(_bees(golden, size, right, [down]))[0])


# ---------------------------------------------------------- the outside of the hive


def _outside(bees: np.ndarray, place) -> tuple[np.ndarray, np.ndarray]:
    """Points along the outside of the hive: wherever there is no bee next to a bee, and only at the sides that point away from
    the middle of the window, because of the others you also see how deep the hive is. And which way is out at each point."""
    size, right, down = place[:3]
    points, out = [], []
    for column, row in np.argwhere(bees):
        middle = np.array([CELL_X[column], CELL_Y[column] + ROW * row - 1080])
        for (across, up), a, b in zip(next_to(column, row), _RIM, np.roll(_RIM, -1, axis=0)):
            if 0 <= across < 5 and 0 <= up < 10 and bees[across, up]:
                continue
            away = np.array([(b - a)[1], -(b - a)[0]]) / np.hypot(*(b - a))
            if away @ ((middle + (a + b) / 2) * size + (right, down)) > 120 * size:
                points.append(middle + a + np.multiply.outer(np.linspace(0.12, 0.88, 9), b - a))
                out.append(np.tile(away, (9, 1)))
    return (np.concatenate(points), np.concatenate(out)) if points else (np.zeros((0, 2)), np.zeros((0, 2)))


def next_to(column: int, row: int) -> list[tuple[int, int]]:
    """The cells at the six sides, in the order of the corners."""
    up = row - 1 if column % 2 else row
    return [(column, row - 1), (column + 1, up), (column + 1, up + 1), (column, row + 1), (column - 1, up + 1), (column - 1, up)]


def _seen(colours: np.ndarray) -> np.ndarray:
    """How a colour looks: its tint, and how bright it is."""
    colours = colours.astype(np.float32)
    bright = colours.max(axis=-1, keepdims=True)
    return np.concatenate([colours / (bright + 12), bright / 255], axis=-1)


class _Border:
    """Tells the edges around the bees from what is beside the hive, whatever colour that has. It learns that from a place that
    is about right."""

    def __init__(self, pixels: np.ndarray, points: np.ndarray, out: np.ndarray, place) -> None:
        self._pixels, self._points, self._out = pixels, points, out
        size, right, down = place[:3]
        edge = _seen(np.concatenate([_at(pixels, points - out * far, size, right, down) for far in (10, 14)]))
        beside = _seen(np.concatenate([_at(pixels, points + out * far, size, right, down) for far in (16, 24, 32)]))
        one, other = np.median(edge, axis=0), np.median(beside, axis=0)
        spread = np.cov((edge - one).T) + np.cov((beside - other).T) + np.eye(4) * 0.002
        self._way = np.linalg.solve(spread, one - other)
        self._middle = (one + other) / 2
        self._half = max(1e-6, float((one - other) @ self._way) / 2)

    def fits(self, size: float, right, down, near: float = 6) -> np.ndarray:
        """How well the hive fits at these places, up to 1."""
        inside, beside = (
            np.clip((_seen(_at(self._pixels, self._points + self._out * far, size, right, down)) - self._middle) @ self._way / self._half, -1, 1)
            for far in (-near, near)
        )
        return (inside - beside).mean(axis=0) / 2


def _exact(border: _Border, size: float, right: float, down: float) -> tuple[float, float, float, float]:
    """A place that is about right, but now to a pixel. And how well that fits."""
    sizes, rights, downs = size * np.arange(0.97, 1.055, 0.015), right + np.arange(-8, 9, 8), down + np.arange(-32, 33, 8)
    for step in (8, 4, 2, 1, 0):
        across, up = (v.ravel().astype(float) for v in np.meshgrid(rights, downs))
        tries = []
        for a in sizes:
            fits = border.fits(a, across, up)
            i = int(fits.argmax())
            tries.append((float(fits[i]), float(a), float(across[i]), float(up[i])))
        fit, size, right, down = max(tries)
        sizes, rights, downs = (value + np.arange(-1, 2) * by for value, by in ((size, step / 1500), (right, step), (down, step)))
    return size, right, down, fit


# ---------------------------------------------------------- finding it


def _in_daylight(pixels: np.ndarray) -> np.ndarray:
    """At night everything is darker in the game. This makes the hive as bright as by day."""
    high, wide = pixels.shape[:2]
    left, right = max(0, wide // 2 - high // 4), wide // 2 + high // 4
    bright = np.percentile(pixels[::12, left:right:12].max(axis=-1), 95)
    return cv2.convertScaleAbs(pixels, alpha=min(6.0, 250 / max(1.0, bright))) if bright < 215 else pixels


POOR = 0.4  # with fewer bees than this it isn't a hive
CLEAR = 0.25  # its outside fits at least this well, unless the board behind it looks the same as the edges around the bees


def find(pixels: np.ndarray) -> tuple[float, float, float, float]:
    """The size of the hive (1 is usual), how far it is to the right and lower than usual, and about how many bees it sees."""
    pixels = _in_daylight(pixels)
    for strong in (185, 120):  # at night the colours can also be a bit gray
        golden = _golden(pixels, 720, strong)
        size, right, down, many = _by_its_bees(golden)
        if many >= 3:
            break
    if many < POOR:
        return *USUAL, many
    bees = _bees(golden, size, right, [down])[0] > 0.4
    place = size, right, down
    for zooms in ((1, 1.02, 1.04), (1,)):  # bees are deep in the hive, so by those it looks a bit too small. And the second time it knows the colours better
        tries = []
        for zoom in zooms:
            start = tuple(value * zoom for value in place)
            points, out = _outside(bees, start)
            if len(points) < 45:
                return *place, many
            *exact, fit = _exact(_Border(pixels, points, out, start), *start)
            tries.append((fit, tuple(exact)))
        fit, exact = max(tries)
        if fit < CLEAR:
            break
        place = exact
    return *place, many


def is_still_there(before: np.ndarray, now: np.ndarray, place) -> bool:
    """Whether a hive that was found on one picture is at the same place on a later one. While the game comes closer to it, it's
    somewhere else every time."""
    bees = [_bees(_golden(_in_daylight(pixels), 720, 120), *place[:2], [place[2]])[0] for pixels in (before, now)]
    return bool(np.abs(bees[0] - bees[1]).sum() < 0.1 * max(3.0, bees[0].sum()))


# ---------------------------------------------------------- what is in it


def slots(pixels: np.ndarray, place=USUAL) -> list[int]:
    """How many slots are unlocked in each of the five columns. They are filled from the bottom to the top.

    How big the game shows the hive tells how many rows it has. In the highest row not every slot has to be there.
    """
    pixels = _in_daylight(pixels)
    highest = 10 - rows_of(place)
    bees = _bees(_golden(pixels), *place[:2], [place[2]])[0]
    found = []
    for column in range(5):
        top = highest
        while top > 0 and bees[column, top - 1] > 0.6:  # so there are more rows than it thought
            top -= 1
        if top == highest < 5 and bees[column, top] < 0.6 and not _has_top(pixels, column, top, place):
            top += 1
        found.append(10 - top)
    return found


def _has_top(pixels: np.ndarray, column: int, row: int, place) -> bool:
    """Whether there is a slot with nothing above it. The golden edge around a bee and a dark, empty slot both have another colour
    than the board behind them, along their whole upper side. An empty one is a bit deeper, so closer to the middle."""
    size, right, down = place[:3]
    across = np.linspace(-45, 45, 16)
    y = CELL_Y[column] + ROW * row - 1080
    deep = -(y + down / size) * 0.07
    steps = []
    for up in np.arange(-105, -60 + deep, 4):
        above, below = (_at(pixels, np.stack([CELL_X[column] + across, np.full(16, y + up + far)], axis=1), size, right, down) for far in (-9, 9))
        steps.append(np.percentile(np.abs(above - below).max(axis=1) / (above.max(axis=1) + 25), 25))
    return max(steps) > 0.18


# Just inside the edges of a cell. Not at the left, because the level is there.
_INSIDE = np.array([
    (far * np.cos(np.radians(turn)), far * np.sin(np.radians(turn))) for turn in range(-144, 147, 4) for far in range(60, 81, 3)
])  # fmt: skip


def lit(pixels: np.ndarray, column: int, row: int, place=USUAL) -> bool:
    """Whether the edges of a cell light up. They do that when the bee in it is gifted."""
    cell = CELL_X[column], CELL_Y[column] + ROW * row - 1080
    blue, green, red = _at(pixels, _INSIDE + cell, *place[:3]).T
    return bool(((red > 225) & (green > 205) & (blue < 120)).mean() > 0.04)
