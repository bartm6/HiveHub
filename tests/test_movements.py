"""The mouse goes to every place once, clicks there once, and every card gets a bit more time than it needs. It plays the real
macro in a pretend hive that reacts like the game does, with a clock of its own, so that it doesn't have to wait."""
import threading
import time

import numpy as np
import pytest
from test_reading import middle_of

from hivehub import files
from hivehub.macro import Macro
from hivehub.tools import Finished, Tools

YELLOW, BLACK, RED, CROSS, LABEL = (255, 232, 93), (18, 17, 10), (224, 62, 52), (252, 75, 60), (223, 193, 133)
PLACE = (1, 0, 0)  # where the hive is
CARD = 805, 270  # the left top corner of the card, in a window of 1920 x 1080
MIDDLE = CARD[0] + 155, CARD[1] + 204  # and its middle. The fourth bee of the third column is right behind that

PRETEND = """
def nothing():
    return None

go_to_hive = look_at_equipment = nothing

def equipment_problems():
    return []

def honey():
    return 5

def collect_stickers():
    return True

case_beequips = storage_beequips = collect_stickers

def find_hive():
    return [look(), 1, 0, 0, slots_there]

def level_in(column, row, before=True):
    return 0

def combo_colour(p, column, row):
    return None

def is_plain(column, row):
    return (column, row) not in bees

def has_level(column, row):
    return (column, row) in bees

def bond_on(p):
    return colour(p, panel_left + 160 * u, p.y + 290 * u)[0]

def add_beequip(column, row, p):
    add(Row=row + 1, Column=column + 1, Modifiers=[line(p), colour(p, 90 * s, 440 * s)[0]])

"""


class Hive:
    """`bees` are [text about it, bond, beequip] by their (column, row). `answer` is how long the game's server needs, `old`
    how long the last card is still there after that, `deaf` how long the game doesn't notice the mouse after a card, and `closing`
    how long a card gets smaller until it's gone in its middle."""

    def __init__(self, bees, answer=0.12, old=0.0, deaf=0.0, closing=0.15):
        self.bees, self.answer, self.old, self.deaf, self.closing = bees, answer, old, deaf, closing
        self.words = sorted({word for text, _, beequip in bees.values() for word in (text, beequip) if word})
        self.now, self.mouse, self.over, self.since = 100.0, (0, 0), None, 0.0
        self.card = self.last_card = self.beequip = self.last_beequip = None
        self.opened = self.shut = self.asked = 0.0
        self.moves, self.clicks, self.times, self.seconds = [], [], [], []

    # ---------- the window, and its clock

    in_front = find = bring_to_front = lambda self: True
    stop_key_pressed = mouse_up = let_go = close = lambda self: None
    area = lambda self: (0, 0, 1920, 1080)
    scale = lambda self: 1.0

    def clock(self):
        return self.now

    def wait(self, seconds):
        time.sleep(0)
        self.now += max(0.0002, seconds)

    # ---------- the mouse

    def cell(self, x, y):
        for place in self.bees:
            middle = middle_of(*place, 1920, 1080, PLACE)
            if abs(middle[0] - x) < 40 and abs(middle[1] - y) < 40:
                return place
        return None

    def left_of_it(self):
        """How big a card still is that is closing, from 1 to 0."""
        return max(0, 1 - (self.now - self.shut) / self.closing) if self.card is None else 0

    def move_mouse(self, x, y):
        self.moves.append((x, y))
        self.mouse = x, y
        on_it = abs(x - MIDDLE[0]) < 155 * self.left_of_it() and abs(y - MIDDLE[1]) < 204 * self.left_of_it()
        if self.now > self.shut + self.deaf and self.card is None and not on_it:
            place = self.cell(x, y)
            if place != self.over:
                self.over, self.since = place, self.now

    def mouse_down(self):
        x, y = self.mouse
        what = "nothing"
        if self.beequip and self.now > self.asked and 268 < x < 300 and 177 < y < 207:
            what, self.last_beequip, self.beequip = "X of the beequip", self.beequip, None
        elif self.card and CARD[0] < x < CARD[0] + 38 and CARD[1] < y < CARD[1] + 38:
            what = f"X of {self.card}"
            self.seconds.append(self.now - self.opened - (self.old if self.last_card else 0))
            self.last_card, self.card, self.over, self.shut = self.card, None, None, self.now
        elif self.card and 690 < x < 770 and 480 < y < 580:
            what, self.beequip, self.asked = f"beequip of {self.card}", self.card, self.now + self.answer
        elif self.beequip and self.cell(x, y):
            what = "a bee while a beequip is open"  # then the game could do something else with it
        elif self.cell(x, y):
            self.card, self.opened = self.cell(x, y), self.now + self.answer
            what = f"bee {self.card}"
        self.clicks.append(what)
        self.times.append(self.now)

    # ---------- what it looks like

    def picture(self, x, y, wide, high):
        self.now += 1 / 60
        pixels = np.full((high, wide, 3), (209, 205, 155), np.uint8)

        def box(left, top, w, h, colour, words=""):
            left, top, w, h = int(left) - x, int(top) - y, int(w), int(h)
            pixels[max(0, top) : max(0, top + h), max(0, left) : max(0, left + w)] = colour[::-1]
            if words:  # every text has its own colour, so that nothing has to be read
                box(left + x + 30, top + y + 6, 100, h - 11, (0, 40 + 15 * self.words.index(words), 200))

        if self.card and self.now > self.opened:
            shown = self.last_card if self.last_card and self.now < self.opened + self.old else self.card
            text, bond, beequip = self.bees[shown]
            box(*CARD, 310, 408, (255, 234, 109))
            box(*CARD, 38, 38, RED)
            box(CARD[0] + 46, CARD[1], 260, 38, YELLOW, text)
            box(CARD[0] + 98, CARD[1] + 184, 200, 24, (bond, 90, 90))
            if beequip:
                box(665, 460, 145, 40, LABEL)
        elif self.card is None and self.over and self.now > self.since + 0.2:
            text, _, beequip = self.bees[self.over]
            left, middle = 693 if self.over[0] < 3 else 1227, middle_of(*self.over, 1920, 1080, PLACE)[1]
            left -= 200 if self.over[0] < 3 else 0
            tall = 70 if beequip else 32
            box(left, middle - tall / 2, 200, tall, (97, 88, 51))
            box(left + 2, middle - tall / 2 + 2, 196, 28, YELLOW, text)
            if beequip:
                box(left, middle - tall / 2 + 32, 200, 38, BLACK)
                box(left + 8, middle - tall / 2 + 38, 184, 28, (150, 110, 80), beequip)
        k = self.left_of_it()
        if k:
            box(MIDDLE[0] - 155 * k, MIDDLE[1] - 204 * k, 310 * k, 408 * k, (255, 234, 109))
            box(MIDDLE[0] - 155 * k, MIDDLE[1] - 204 * k, 38 * k, 38 * k, RED)
        if self.beequip and self.now > self.asked:
            box(0, 169, 306, 760, (150, 160, 170))
            box(268, 177, 32, 30, CROSS)
            _, bond, beequip = self.bees[self.last_beequip if self.last_beequip and self.now < self.asked + self.old else self.beequip]
            box(6, 172, 250, 40, (210, 230, 243), beequip)
            box(50, 400, 80, 80, (bond, 250, 0))  # every beequip is different, also with the same name
        return pixels

    def line(self, picture, sure=False):
        """What a text says, by its colour."""
        found = picture.pixels[(picture.pixels[:, :, 2] == 0) & (picture.pixels[:, :, 0] == 200)]
        return self.words[(int(found[0][1]) - 40) // 15] if len(found) else ""


def collect(hive, slots=(2, 2, 2, 2, 2)):
    """What the window knows about every bee after the macro. `slots` are how many are unlocked in every column."""
    cells = {}

    def tell(name, **details):
        values = details.get("values", {})
        if "Row" in values:
            cells.setdefault((values["Column"] - 1, values["Row"] - 1), {}).update(values)

    tools = Tools(hive, hive, None, threading.Event(), tell)
    tools.clock, tools.wait, tools.line, tools.lit = hive.clock, hive.wait, hive.line, lambda *_: False
    first, last = files.built_in().split("# ---------- what it does")
    macro = Macro(f"{first}{PRETEND}\nbees, slots_there = {list(hive.bees)}, {list(slots)}\n{last}", Tools.names())
    with pytest.raises(Finished) as end:
        macro.play(tools.words(), lambda: None, tools.close)
    assert not tools.mishaps and (end.value.ok, end.value.detail) == (True, "")
    return {place: cell for place, cell in cells.items() if place[1] > 9 - slots[place[0]]}


BEES = {
    (0, 8): ["Rad Bee (Lvl 9)", 20, ""],
    (0, 9): ["Rad Bee (Lvl 9)", 60, ""],  # only its bond is different
    (1, 8): ["Shy Bee (Lvl 12)", 100, "Kazoo"],
    (1, 9): ["Fire Bee (Lvl 9)", 100, "Beret"],  # with the same bond, and also a beequip
    (2, 8): ["Cool Bee (Lvl 4)", 140, ""],
    (3, 9): ["Lion Bee (Lvl 16)", 180, ""],  # there is no bee above this one
    (4, 8): ["Honey Bee (Lvl 16)", 220, "Kazoo"],
    (4, 9): ["Bear Bee (Lvl 10)", 250, "Kazoo"],
}


@pytest.mark.parametrize("answer, old", [(0.12, 0), (0.35, 0), (0.12, 0.3), (0.35, 0.3), (0.6, 0.1)])
def test_every_place_once(answer, old):
    hive = Hive(BEES, answer, old)
    cells = collect(hive)
    for place, (text, bond, beequip) in BEES.items():
        cell = cells[place]
        assert f"{cell['Bee']} Bee (Lvl {cell['Level']})" == text
        assert (cell["Bond"], cell["Beequip"], cell.get("Modifiers")) == (bond, beequip, [beequip, bond] if beequip else None)
    expected = []
    for place, (_, _, beequip) in BEES.items():
        expected += [f"bee {place}", *([f"beequip of {place}", "X of the beequip"] if beequip else []), f"X of {place}"]
    assert hive.clicks == expected
    moves = [there for before, there in zip([None, *hive.moves], hive.moves) if there != before]
    assert len(moves) == len(hive.clicks) + 4  # before the first bee, to the two empty slots, and after the last one
    assert min(np.hypot(*np.subtract(a, b)) for a, b in zip(moves, moves[1:])) > 5  # none of them is just a tiny bit
    assert min(hive.seconds) > 0.1  # that long the right card was there, before the click on its red X


def test_a_game_that_does_not_notice_the_mouse_right_after_a_card():
    """Then a tiny push helps, and from then on the mouse stays at the red X a bit longer."""
    hive = Hive(BEES, deaf=0.2)
    cells = collect(hive)
    assert {place: cell["Bond"] for place, cell in cells.items() if "Bond" in cell} == {place: bee[1] for place, bee in BEES.items()}
    assert len(hive.clicks) == 2 * len(BEES) + 2 * 4
    tiny = [n for n, (a, b) in enumerate(zip(hive.moves, hive.moves[1:])) if 0 < np.hypot(*np.subtract(a, b)) < 5]
    assert 1 <= len(tiny) <= 3 and tiny[-1] < 12  # only at the first bees


@pytest.mark.parametrize("closing", [0.1, 0.2, 0.3])
def test_the_bee_behind_the_middle_of_the_card(closing):
    """There the last bit of a card that closes is still in front of it. So the mouse waits for that, and not much longer than for the others."""
    names = "Rad", "Shy", "Fire", "Cool", "Lion", "Honey", "Bear", "Demo"
    hive = Hive({(2, row): [f"{name} Bee (Lvl {row + 4})", 25 * row, ""] for row, name in enumerate(names, 2)}, closing=closing)
    cells = collect(hive, (2, 2, 8, 2, 2))
    assert [cells[2, row]["Bee"] for row in range(2, 10)] == list(names)
    assert not [1 for a, b in zip(hive.moves, hive.moves[1:]) if 0 < np.hypot(*np.subtract(a, b)) < 5]  # so no tiny push was needed
    waits = [after - before for before, after in zip(hive.times[1::2], hive.times[2::2])]  # from the red X to the next bee
    assert max(waits) < min(waits) + max(0.1, closing)
