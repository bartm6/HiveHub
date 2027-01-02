"""Reading words, and finding the hive on the screen."""
import cv2
import numpy as np
import pytest

from hivehub import comb
from hivehub.check import _drawn
from hivehub.draw import PICTURES
from hivehub.reader import Reader


def test_words(app):
    reader = Reader()
    for text in ("Spicy Bee (Lvl 15)", "Photon Bee (Lvl 7)", "+22% Gather Amount", "132,364 / 450M"):
        assert reader.line(_drawn(text)).replace(" ", "") == text.replace(" ", "")


BOARDS = {"blue": (209, 205, 155), "yellow": (45, 200, 240), "dark": (62, 58, 60)}
FACES = [(110, 225, 255), (235, 225, 230), (255, 180, 205), (235, 240, 120), (60, 130, 190)]


def middle_of(column, row, wide, high, place):
    """Where the middle of a cell is, in a window that is this big."""
    size, right, down = place[:3]
    x, y = comb.CELL_X[column], comb.CELL_Y[column] + comb.ROW * row - 1080
    return wide / 2 + (x * size + right) * high / 2160, high / 2 + (y * size + down) * high / 2160


def draw_hive(wide, high, place, slots, empty=(), board="blue", light=1.0):
    """A hive like the game shows it: golden edges around the bees, and dark slots without a bee, in front of a board."""
    pixels = np.full((high, wide, 3), BOARDS[board], np.uint8)
    zoom = high / 2160 * place[0]
    hexagon = np.array([(-74.5, -93), (74.5, -93), (148, 0), (74.5, 93), (-74.5, 93), (-148, 0)])
    for column in range(5):
        for row in range(10 - slots[column], 10):
            middle = np.array(middle_of(column, row, wide, high, place))
            shapes = [(1, (0, 160, 238)), (0.86, (0, 128, 195)), (0.7, FACES[(column * 3 + row) % 5])]
            if (column, row) in empty:
                shapes = [(0.82, np.array(BOARDS[board]) * 0.62)]
                middle = (middle - (wide / 2, high / 2)) * 0.95 + (wide / 2, high / 2)  # those are a bit further away
            for part, colour in shapes:
                cv2.fillPoly(pixels, [np.rint(hexagon * part * zoom + middle).astype(np.int32)], [int(v) for v in colour])
    return (pixels * light).astype(np.uint8)


def seen_at(rows, zoom=1.0, right=0, down=0):
    """Where the game shows a hive with so many rows, when it's a bit off."""
    size, _, low = comb.usual_place(rows)
    return size * zoom, right, low * zoom + down


@pytest.mark.parametrize("slots, empty", [
    ([5] * 5, []),
    ([5] * 5, [(0, 5), (0, 6), (4, 5), (4, 6), (1, 5), (3, 5)]),  # like a real one
    ([5] * 5, [(c, r) for c in range(5) for r in range(5, 9)]),  # only just started
    ([6, 5, 5, 5, 5], []),
    ([7, 7, 7, 7, 7], [(4, 3)]),
    ([8, 8, 8, 7, 7], [(2, 2)]),
    ([10, 10, 9, 9, 9], []),
    ([10] * 5, []),
])  # fmt: skip
@pytest.mark.parametrize("wide, high, zoom, right, down, board, light", [
    (3840, 2160, 1.0, 0, 0, "blue", 1.0),
    (1920, 1080, 1.0, 2, 4, "yellow", 1.0),
    (1920, 1009, 1.03, -2, 0, "dark", 1.0),
    (1366, 705, 0.97, 0, -4, "yellow", 1.0),
    (1080, 1920, 1.0, 0, 0, "blue", 0.4),
])  # fmt: skip
def test_the_hive_is_found(wide, high, zoom, right, down, board, light, slots, empty):
    """With 25 slots the game shows a hive almost twice as big as with 50, and every window has another size."""
    place = seen_at(max(slots), zoom, right, down)
    pixels = draw_hive(wide, high, place, slots, empty, board, light)
    found = comb.find(pixels)
    bees = [(c, r) for c in range(5) for r in range(10 - slots[c], 10) if (c, r) not in empty]
    assert found[3] > 0.6 * len(bees) and comb.rows_of(found) == max(slots)
    for column, row in bees:
        there = middle_of(column, row, wide, high, place)
        assert np.hypot(*np.subtract(there, middle_of(column, row, wide, high, found))) < 20 * place[0] * high / 2160 + 0.5
    assert comb.slots(pixels, found) == slots


def test_there_is_no_hive():
    for board in BOARDS:
        assert comb.find(np.full((1080, 1920, 3), BOARDS[board], np.uint8))[3] < comb.POOR


def test_the_game_is_still_coming_closer():
    before = draw_hive(1920, 1080, seen_at(5), [5] * 5)
    found = comb.find(before)
    assert comb.is_still_there(before, before, found)
    for zoom in (0.9, 0.95, 1.05):
        assert not comb.is_still_there(before, draw_hive(1920, 1080, seen_at(5, zoom), [5] * 5), found)


@pytest.mark.parametrize("name", ["Soft Wax", "Hard Wax", "Swirled Wax", "Caustic Wax"])
@pytest.mark.parametrize("zoom", [0.67, 1.0, 1.33])
def test_waxes(name, zoom):
    """In a slot of the beequip screen, with the green check over a corner of it."""
    slot = np.full((73, 69, 3), (148, 136, 125), np.uint8)
    icon = cv2.imdecode(np.frombuffer((PICTURES / "rewards" / f"{name}.png").read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
    wide = round(65 * icon.shape[1] / icon.shape[0])
    icon = cv2.resize(icon, (wide, 65), interpolation=cv2.INTER_AREA)
    left, solid = 33 - wide // 2, icon[:, :, 3:] / 255
    slot[4:69, left : left + wide] = icon[:, :, :3] * solid + slot[4:69, left : left + wide] * (1 - solid)
    cv2.polylines(slot, [np.array([(41, 51), (52, 64), (69, 38)])], False, (14, 182, 32), 9)
    reader = Reader()
    assert reader.wax(cv2.resize(slot, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_AREA)) == name
    assert reader.wax(np.full((73, 69, 3), (148, 136, 125), np.uint8)) == ""


def test_the_edges_of_a_gifted_bee_light_up():
    place = (0.985, 0, -12)
    pixels = draw_hive(3840, 2160, place, [10] * 5)
    pixels[(pixels == (110, 225, 255)).all(axis=2)] = (255, 180, 205)  # what is in the cells
    x, y = middle_of(3, 4, 3840, 2160, place)
    cv2.polylines(pixels, [np.rint([(x - 45, y + 70), (x + 45, y + 70), (x + 80, y)]).astype(np.int32)], False, (70, 255, 255), 9)
    assert [(c, r) for c in range(5) for r in range(10) if comb.lit(pixels, c, r, place)] == [(3, 4)]
