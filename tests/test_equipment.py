"""The buffs that stay, your vouchers, what you wear, your badges and your stats. It plays the real macro in pretend menus with a clock of
their own, and then there is the tab Equipment that shows it."""
import json
import re
import threading
import time

import cv2
import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtTest import QTest
from test_storage import Pretend

from hivehub import equipment, facts, files, gear, hover
from hivehub.draw import PICTURES, grayed, picture
from hivehub.gear import Gear
from hivehub.mine import Mine
from hivehub.tools import Line, Picture, Tools

PALE, CREAM, LIME, TO_GO = (203, 218, 241), (255, 244, 223), (110, 255, 96), (244, 108, 85)
SILVER, ORANGE, GREEN = (190, 190, 192), (243, 148, 25), (50, 225, 50)
TOP, BOTTOM = 169, 1080 - 69  # where a menu is, in a window of 1920 x 1080
STATS = [name for names in facts.gear_names().stats.values() for name in names]
WORN = [["Demon Mask", "x1.5 Red Pollen", "+25% Pollen"], ["Silver Cog Amulet", "+45,500 Capacity"], ["Gummy Boots", "+6 Movespeed"], ["Petal Belt"], ["Cobalt Guard", "+10% Defense"]]
VOUCHERS = [["x2 Bee Gather Voucher", "x2 Bee Gather Pollen"], ["x2 Convert Speed Voucher"]]


# ---------------------------------------------------------- what the program knows about the names


def is_up(numbers):
    numbers = list(numbers)
    return all(one < other for one, other in zip(numbers, numbers[1:]))


def how_many(need):
    """"2.5M Pollen" is 2500000, and "30 Days" is so many hours."""
    number, size = re.match(r"([\d.,]+)(\w*)", need).groups()
    days = 24 if " Day" in need else 1
    return float(number.replace(",", "")) * 1000 ** ["", "K", "M", "B", "T", "Qa"].index(size) * days


def test_every_name_is_there():
    known = facts.gear_names()
    assert (len(STATS), len(known.badges), len(known.worn), len(known.amulets)) == (58, 26, 35, 7)
    for names in (STATS, known.worn):
        assert len(set(names)) == len(names)
    for gives, amounts, needs in known.badges.values():  # every next rank gives more, and needs more
        assert facts.spelled(gives) == gives and len(amounts) == len(needs) == 5 and len({re.sub(r"[\d.]+", "", one) for one in amounts}) == 1
        assert is_up(float(one.strip("x+%k")) for one in amounts) and is_up(how_many(one) for one in needs)


@pytest.mark.parametrize("read, right", [
    ("+5% Poilen", "+5% Pollen"), ("+47% Bond From Battie", "+47% Bond From Battle"), ("x1.25 Bee \u00c1bility Rate", "x1.25 Bee Ability Rate"),
    ("Siiver Cog Amulet", "Silver Cog Amulet"), ("Mondo B. B. M. Mask", "Mondo B.B.M. Mask"), ("Super Crit Chance", "Super-Crit Chance"),
    ("+35%Defense", "+35% Defense"), ("+ Ability: Red Boost", "+Ability: Red Boost"), ("x1.15 Critical ower", "x1.15 Critical Power"), ("+45.500 Capacity", "+45,500 Capacity"),
    ("x2 Bee \u0120ather Voucher", "x2 Bee Gather Voucher"), ("+104% Go0", "+104% Goo"), ("P\u00f3lar Power", "Polar Power"), ("x3 Poilen From S\u00f3mething", "x3 Pollen From Something"),
])  # fmt: skip
def test_a_letter_that_was_misread(read, right):
    assert facts.spelled(read) == right == facts.spelled(right)


@pytest.mark.parametrize("text", [
    "+Passive: X-Flame", "1h 23m left", "x1.125 Pollen", "33.35", "Red Attack", "Bee Attack", "+Buzz Bomb+", "+1 Ant Challenge Time", "Something Else", "", "1.49M / 5M Ability Tokens", "Focus lobs Buzz Bomb+",
])  # fmt: skip
def test_what_is_right_stays(text):
    assert facts.spelled(text) == text


@pytest.mark.parametrize("text, part", [
    ("39.8M / 120M", 0.3317), ("329,400 / 450M", 0.0007), ("100K / 1M", 0.1), ("500 / 1K", 0.5), ("7 / 3", 1), ("1 / 0", None), ("1.2.3 / 5", None), ("Unlimited", None), ("", None),
])  # fmt: skip
def test_how_full_a_bar_is(text, part):
    found = facts.part_of(text)
    assert found == part if part is None else round(found, 4) == part


# ---------------------------------------------------------- what is at the edges of the game


def noise(high, wide, seed=1):
    """The game behind everything: big spots in all kinds of colours."""
    small = np.random.default_rng(seed).integers(0, 256, (high // 40 + 2, wide // 40 + 2, 3), np.uint8)
    return cv2.resize(small, (wide, high), interpolation=cv2.INTER_CUBIC)


def draw_icon(pixels, x, y, scale, colour):
    cv2.circle(pixels, (round(x), round(y)), round(12.5 * scale), (40, 45, 50), -1, cv2.LINE_AA)
    cv2.circle(pixels, (round(x), round(y)), round(12.2 * scale), colour[::-1], max(2, round(2.6 * scale)), cv2.LINE_AA)
    cv2.circle(pixels, (round(x), round(y)), round(6 * scale), (90, 160, 90), -1, cv2.LINE_AA)


@pytest.mark.parametrize("scale", [1, 1.25, 1.5, 2])
def test_the_round_icons(scale):
    """From the top left one to the bottom right one, and nothing else. What is behind them can have any colour, also that of a ring."""
    wide, high = round(400 * scale), round(240 * scale)
    for behind in (noise(high, wide), np.full((high, wide, 3), SILVER[::-1], np.uint8), np.zeros((high, wide, 3), np.uint8)):
        pixels = behind.copy()
        draw_icon(pixels, 277.4 * scale, high - 108.6 * scale, scale, (100, 95, 90))  # something round and dark is none of them
        assert hover.round_icons(pixels, scale, 0, high) == []
        wanted = []
        for row, column, colour in ((2, 0, SILVER), (2, 1, SILVER), (1, 0, ORANGE), (1, 3, SILVER), (0, 0, GREEN), (0, 2, ORANGE)):
            x, y = (277.4 + 30.9 * column) * scale, high - (15.3 + 31.1 * row) * scale
            draw_icon(pixels, x, y, scale, colour)
            wanted.append((x, y, colour == GREEN))
        found = hover.round_icons(pixels, scale, 0, high)
        assert [one[2] for one in found] == [one[2] for one in wanted]
        assert all(abs(a[0] - b[0]) < 2 * scale and abs(a[1] - b[1]) < 2 * scale for a, b in zip(found, wanted))


def test_only_the_letters():
    """White ones on something dark stay, and what shines through the box doesn't."""
    pixels = noise(200, 400)
    pixels[60:140, 100:300] = pixels[60:140, 100:300] // 5 + 11
    box = pixels.copy()
    cv2.putText(pixels, "+25% Pollen", (115, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    left, without = hover.white_text(pixels, 1.5), hover.white_text(box, 1.5)
    letters = np.abs(pixels.astype(int) - box).max(axis=2) > 200
    assert (left[letters] < 60).mean() > 0.95 and (left[~cv2.dilate(letters.astype(np.uint8), np.ones((5, 5))).astype(bool)] > 200).mean() > 0.99
    assert (without > 200).mean() > 0.99


@pytest.mark.parametrize("scale", [1, 1.25, 1.5, 2, 3])
def test_the_buffs_that_stay(scale):
    size = round(38 * scale)
    for name in facts.gear_names().buffs:
        known = cv2.imdecode(np.frombuffer((PICTURES / "buffs" / f"{name}.png").read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        square = cv2.resize(known, (size, size), interpolation=cv2.INTER_AREA)
        cv2.putText(square, "x316", (2, size - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.35 * scale, (255, 255, 255), 2)
        which = lambda pixels: Tools.buff(None, Picture(pixels, 0, 0))
        assert which(square) == name == which(np.roll(square, 1, axis=0))  # also a pixel lower
        assert which(np.full_like(square, known[0, 0])) == "" == which(cv2.flip(square, 0))


# ---------------------------------------------------------- the macro


class Game(Pretend):
    """The menus and the icons. Every text starts with a colour of its own, so that nothing has to be read: blue is 77, and the rest is its
    number.

    `grid` is whether the check at Grid View is there, `at` how far the menus are scrolled when you open them, `wheel` how far one notch
    goes, `deaf` which one out of so many things the game misses, `misses` what it doesn't notice the first time (a click on one of those, or
    the mouse on that icon), `lag` how long everything takes, `slow` how much longer a text takes, and `gone` how long the buffs aren't there."""

    HEAD, CARD, NEXT = 82, 107, 114  # above the first badge, how high one is, and from one to the next one
    beside, numbers = False, {0: "x31", 38: "x1000", 76: "x316"}  # of the buffs
    ICONS = [(2, 0, SILVER), (1, 0, ORANGE), (1, 1, ORANGE), (1, 2, ORANGE), (1, 3, ORANGE), (0, 0, GREEN), (0, 1, GREEN)]

    def __init__(self, grid=False, at=0, wheel=100, deaf=0, lag=0.05, badges=26, stats=STATS, silent=(), known_wheel=0, misses=(), slow=0, gone=0):
        self.grid, self.at, self.wheel, self.deaf, self.lag, self.silent, self.known_wheel = grid, {"badges": at, "settings": at}, wheel, deaf, lag, silent, known_wheel
        self.misses, self.turns, self.since, self.slow, self.pointed, self.spot, self.on = list(misses), [], 0, slow, [], (0, 0), None
        self.back, self.tip, self.covered, self.has_read = self.now + gone, None, None, []
        self.names, self.stats = list(facts.gear_names().badges)[:badges], list(stats)
        self.texts, self.mouse, self.over, self.tab, self.events, self.calls, self.clicks, self.pictures = [], (0, 0), None, None, [], 0, [], 0
        self.says = [WORN[1], WORN[0], *WORN[2:], *VOUCHERS]
        self.icons = [(960 + 277.4 + 30.9 * column, 1080 - 15.3 - 31.1 * row, colour) for row, column, colour in self.ICONS]
        self.lines = [line for one in self.says for line in one]
        self.behind = noise(1080, 1920).clip(10)
        self.menus = {"grid": self.draw_grid(), "badges": self.draw_badges(), "settings": self.draw_settings()}
        self.box = np.full((52, 200, 3), (40, 40, 45), np.uint8)
        for i, text in enumerate(("tle Badge - Master", "0% Critical Power", "/ 500,000 Battle Points")):
            self.write(self.box, 84, 8 + 17 * i, text, 100)

    # ---------- the game does what you did a moment later, and sometimes it misses that

    def wait(self, seconds):
        super().wait(seconds)
        self.catch_up()

    def catch_up(self):
        while self.events and min(self.events, key=lambda one: one[0])[0] <= self.now and threading.current_thread() is threading.main_thread():
            self.events.sort(key=lambda one: one[0])
            self.events.pop(0)[1]()

    def soon(self, what):
        self.calls += 1
        if not self.deaf or self.calls % self.deaf:
            self.events.append((self.now + self.lag, what))

    def move_mouse(self, x, y):
        self.mouse = x, y
        over = next((i for i, (left, top, _) in enumerate(self.icons) if np.hypot(x - left, y - top) < 13), None)
        self.pointed.append(over)
        if over in self.misses:
            self.misses.remove(over)
        else:
            self.soon(lambda: self.point(x, y, over))

    def point(self, x, y, over):
        self.spot, self.on = (x, y), over
        on_a_badge = self.tab == "badges" and not self.grid and 4 <= x < 301 and y > TOP and (y - TOP + self.at["badges"] - self.HEAD) % self.NEXT < self.CARD
        self.tip = (round(x), round(y)) if on_a_badge else None  # and that stays when it scrolls
        self.events.append((self.now + self.slow, lambda: self.say(over)))

    def say(self, over):
        if over == self.on and over != self.over:
            self.over, self.since = over, self.now

    def scroll(self, up):
        if self.tab and self.mouse[0] < 306 and self.mouse[1] > TOP:
            self.turns.append((self.tab, up, self.now))
            self.soon(lambda: self.at.__setitem__(self.tab, min(max(0, len(self.menu()) - (BOTTOM - TOP)), max(0, self.at[self.tab] - self.wheel * up))))

    def mouse_down(self):
        x, y = self.mouse
        tab = {196: "badges", 252: "settings"}.get(round(x)) if 110 < y < 140 else None
        check = self.tab == "badges" and abs(x - 15.7) < 8 and abs(y + self.at["badges"] - 228.5) < 8
        self.clicks.append(tab or ("check" if check else f"something else at {x:.0f}, {y:.0f}"))
        if self.clicks[-1] in self.misses:
            self.misses.remove(self.clicks[-1])
        elif tab:
            self.soon(lambda: setattr(self, "tab", None if self.tab == tab else tab))
        elif check:
            self.soon(lambda: (setattr(self, "grid", not self.grid), self.at.__setitem__("badges", 0)))

    # ---------- what it looks like

    def menu(self):
        return self.menus["grid" if self.tab == "badges" and self.grid else self.tab][0]

    def write(self, pixels, x, y, text, wide=40):
        self.texts.append(text)
        pixels[y - 5 : y + 5, x : x + wide] = 255 * np.random.default_rng(len(self.texts)).integers(0, 2, (10, wide, 1), np.uint8)
        pixels[y - 5 : y + 5, x : x + 6] = (77, *divmod(len(self.texts) - 1, 250))

    @staticmethod
    def words(pixels):
        return (pixels[:, :, 0] == 77) & (pixels[:, :, 1] < 5)

    def draw_grid(self):
        pixels = np.full((800, 306, 3), (40, 120, 170), np.uint8)
        pixels[52:68, 8:24] = (89, 83, 73)
        pixels[57:63, 11:21] = 255
        self.write(pixels, 40, 60, "Grid View")
        self.write(pixels, 200, 60, f"{sum(map(self.rank, range(len(self.names))))} / {5 * len(self.names)} Badges")
        return pixels, np.zeros(800, bool)

    @staticmethod
    def rank(i):
        return (5, 4, 2, 0)[i % 4]

    def on_the_bar(self, i):
        """As much as it's green."""
        return f"Complete! (Total: {i + 1},000,000)" if self.rank(i) == 5 else f"{self.rank(i)},{i:03} / 5,000 Things"

    def draw_badges(self):
        high = self.HEAD + self.NEXT * len(self.names) + 20
        pixels, solid = np.full((high, 306, 3), (40, 120, 170), np.uint8), np.zeros(high, bool)
        pixels[:68] = self.menus_head()
        for i, name in enumerate(self.names):
            top, rank = self.HEAD + self.NEXT * i, self.rank(i)
            pixels[top : top + self.CARD, 4:301], solid[top : top + self.CARD] = CREAM[::-1], True
            pixels[top : top + self.CARD, 4:80] = (i * 9, 90, 200)
            self.write(pixels, 95, top + 19, name)
            self.write(pixels, 150, top + 19, gear.RANKS[rank])
            self.write(pixels, 90, top + 40, f"Badge Bonus: Thing{i}")
            for one in range(5):
                left = 91 + 41 * one
                pixels[top + 50 : top + 67, left : left + 37] = LIME[::-1] if one + 1 == rank else (178, 195, 204)
                self.write(pixels, left + 10, top + 58, f"x{i}.{one}", 15)
            pixels[top + 72 : top + 102, 91 : 91 + 202] = TO_GO[::-1]
            pixels[top + 72 : top + 102, 91 : 91 + round(202 * rank / 5)] = LIME[::-1]
            self.write(pixels, 100, top + 87, self.on_the_bar(i))
        return pixels, solid

    def menus_head(self):
        head, _ = self.draw_grid()
        head[57:63, 11:21] = (89, 83, 73)
        return head[:68]

    def draw_settings(self):
        rows, y = [(20, 80), (130, 41), (186, 41)], 300  # the options above it
        pixels, solid = np.full((4000, 306, 3), (150, 140, 120), np.uint8), np.zeros(4000, bool)
        sections = {names[0] for names in facts.gear_names().stats.values()}
        for i, name in enumerate(self.stats):
            y += 72 if name in sections and i else 36
            rows.append((y, 26))
            pixels[y : y + 26, :300] = PALE[::-1]
            self.write(pixels, 8, y + 13, f"{name}:", 120)
            self.write(pixels, 214, y + 13, self.value(name))
        for top, high in rows:
            solid[top : top + high] = True
            pixels[top : top + high, :6] = PALE[::-1]
            if high != 26:
                pixels[top : top + high, 6:300] = PALE[::-1]
                pixels[top + 8 : top + 20, 30 : 30 + top] = 0
        return pixels[: y + 37], solid[: y + 37]

    def value(self, name):
        return "33.35" if name == "Movespeed" else f"{self.stats.index(name) * 37 % 1000}%"

    def picture(self, x, y, wide, high):
        self.now += 1 / 60
        self.catch_up()
        self.pictures += 1
        whole = np.roll(self.behind, -37 * self.pictures, axis=1)  # everything moves
        for left, name in ((28, "items"), (196, "badges"), (252, "settings")):
            shape = np.full((34, 34, 3), 255 if self.tab == name else 120, np.uint8)
            shape[13:21, 13:21] = 100
            whole[108:142, left - 17 : left + 17] = shape
        if self.tab in ("badges", "settings"):
            pixels, solid = self.menus["grid" if self.tab == "badges" and self.grid else self.tab]
            far = self.at[self.tab]
            shown, rows = pixels[far : far + BOTTOM - TOP], solid[far : far + BOTTOM - TOP, None, None]
            under = whole[TOP : TOP + len(shown), :306]
            whole[TOP : TOP + len(shown), :306] = np.where(rows | self.words(shown)[:, :, None] | (far < 80 and np.arange(len(shown))[:, None, None] < 70 - far), shown, shown // 2 + under // 2)
        for left, top in filter(None, (self.tip, self.covered if self.tab == "badges" else None)):  # what it says about a badge, and something else
            whole[top : top + 52, left : left + 200] = self.box
        for left, top, colour in self.icons:
            draw_icon(whole, left, top, 1, colour)
        if self.over is not None and self.over not in self.silent:
            self.draw_text(whole, *map(round, self.spot), self.says[self.over][-1 - int((self.now - self.since) / 0.02) :])  # one line after the other
        return whole[y : y + high, x : x + wide].copy()

    def draw_text(self, whole, x, y, lines):
        """What the game says about something, with the bottom right corner at the mouse."""
        top, left, middle = y - 16 * len(lines) - 6, x - 160, x - 80
        whole[top:y, left:x] = whole[top:y, left:x] // 5 + 11
        beside = ["Petal Belt"] if self.beside else []  # something else that the game says there
        whole[top - 20 : top, left - 80 : left + 20] //= 5 if beside else 1
        for i, text in enumerate(beside + lines, -len(beside)):
            line_y = y - 9 - 16 * (len(lines) - 1 - i)
            middle = x - 80 if i >= 0 else x - 190
            number = self.lines.index(text)
            for bit in range(8):  # its number, in white stripes. The first and the last one are always there
                if bit in (0, 7) or number >> bit - 1 & 1:
                    whole[line_y - 6 : line_y + 6, middle - 30 + 8 * bit : middle - 27 + 8 * bit] = 255
            if i >= 0:  # and something that looks different in every line
                whole[line_y - 6 : line_y + 6, x - 44 : x - 4] |= 255 * np.random.default_rng(number).integers(0, 2, (12, 40, 1), np.uint8) | 255 * (np.arange(40) > 37)[None, :, None].astype(np.uint8)

    # ---------- and what it says

    def read(self, picture, shortest=0, longest=99999):
        pixels = picture.pixels
        if (pixels == pixels[:, :, :1]).all():  # only the letters of a text about something that you wear
            dark = pixels[:, :, 0] < 128
            found, y = [], 0
            while y < len(dark):
                if dark[y].sum() >= 6:
                    across = np.flatnonzero(dark[y + 3])
                    left = across[0]
                    number = sum(1 << bit - 1 for bit in range(1, 7) if dark[y + 3, left + 8 * bit + 1])
                    found.append(Line(self.lines[number], picture.x + int(left), picture.y + y, int(across[-1] - left), 12))
                    y += 12
                y += 1
            return found
        _, _, boxes, _ = cv2.connectedComponentsWithStats(self.words(pixels).astype(np.uint8), connectivity=4)
        found = [Line(self.texts[250 * int(pixels[y, x, 1]) + int(pixels[y, x, 2])], picture.x + int(x), picture.y + int(y), int(w), int(h)) for x, y, w, h, _ in boxes[1:]]
        self.has_read += [one.text for one in found]
        return sorted(found, key=lambda one: (one.y, one.x))

    def line(self, picture, sure=False):
        if picture.y < 100:
            return "View Hive" if picture.w > 100 else self.numbers.get(picture.x, "")
        found = [one.text for one in self.read(picture)]
        text = ("" if found and found[-1] in gear.RANKS[1::2] else " ").join(found)  # the space in front of your rank isn't always seen
        if "Things" in text and picture.w > 180:
            text += " x40"  # there is a ticket behind it
        return text[: picture.w // 6] if text.startswith("Complete") else text  # and that one is so long that it goes on there

    def buff(self, picture):
        return {0: "Science Enhancement", 38: "Tabby Love"}.get(picture.x, "") if self.now > self.back else ""

    def go(self, question="look_at_equipment()\nsettings(False)\nproblems = equipment_problems()\nadd(Problems=problems)"):
        notes = []
        found = self.play(f"wheel = {self.known_wheel}\n{question}", read=self.read, line=self.line, buff=self.buff, note=notes.append)
        return found, notes


def seen(found, name):
    """Without how much of its bar is green: that is only about right."""
    return [[one[0], one[1], one[3]] for one in found[name]] if name == "Badges" else found[name]


def right(game):
    """What it has to find."""
    return {
        "Badges": [[name, game.rank(i), game.on_the_bar(i)] for i, name in enumerate(game.names)],
        "Stats": [[name, game.value(name)] for name in game.stats],
        "Items": game.says[:5], "Vouchers": game.says[5:], "Buffs": {"Science Enhancement": 31, "Tabby Love": 1000}, "Problems": [],
    }  # fmt: skip


@pytest.mark.parametrize("more", [
    {}, {"grid": True}, {"at": 1500}, {"grid": True, "deaf": 9}, {"wheel": 37}, {"wheel": 300, "grid": True}, {"lag": 0.2}, {"known_wheel": 100},
    {"lag": 0.2, "known_wheel": 100}, {"lag": 0.2, "known_wheel": 100, "grid": True},
    {"known_wheel": 60, "wheel": 100}, {"known_wheel": 250, "wheel": 100}, {"deaf": 5, "at": 700, "known_wheel": 100}, {"badges": 12},
    {"stats": [*STATS[:20], "Something New", *STATS[20:]]},
])  # fmt: skip
def test_all_of_your_equipment(more):
    """Everything is found once and in the right order, and it only clicks on the tabs and on that check. That is like it was in the end."""
    game = Game(**more)
    found, notes = game.go()
    for name, wanted in right(game).items():
        assert seen(found, name) == wanted, name
    assert all(abs(one[2] - one[1] / 5) < 0.01 and len(one) == 4 for one in found["Badges"])
    assert set(game.clicks) <= {"badges", "settings", "check"} and game.grid == more.get("grid", False) and game.tab is None
    assert "check" in game.clicks or not game.grid
    assert "deaf" in more or len(game.clicks) == 4 + 2 * game.grid  # so nothing had to be done once more


def test_only_what_is_yours_is_read():
    """What a badge gives is the same for everybody, so that isn't read at all."""
    game = Game(known_wheel=100)
    game.go("collect_badges()\neverything_read()")
    bars = [game.on_the_bar(i) for i in range(26)]
    assert set(game.has_read) == {"Grid View", f"{sum(map(game.rank, range(26)))} / 130 Badges", *game.names, *(gear.RANKS[game.rank(i)] for i in range(4)), *bars}


@pytest.mark.parametrize("breaks, clicks", [
    ("", 2), ("badges_told = [1, 130]", 4), ("badges.pop(5)", 4), ("badges.pop(0)\nbadges_told = None", 4), ("badges_seen = False", 4), ("badges = []", 4), ("says.pop(3)", 2), ("buffs.pop('Tabby Love')", 2),
    ("stats.pop(30)", 2), ("stats_seen = False", 2), ("stats[7][2] = ''", 2),
])  # fmt: skip
def test_what_is_not_complete_is_done_once_more(breaks, clicks):
    game = Game(known_wheel=100)
    found, _ = game.go(f"look_at_equipment()\nsettings(False)\neverything_read()\n{breaks}\nproblems = equipment_problems()\nadd(Problems=problems)")
    for name, wanted in right(game).items():
        assert seen(found, name) == wanted, name
    assert game.clicks.count("badges") == clicks and game.clicks.count("settings") == (4 if "stats" in breaks else 2)


def test_when_the_second_time_is_worse():
    """What it found the first time stays."""
    game = Game(known_wheel=100)
    found, _ = game.go(
        "look_at_equipment()\nsettings(False)\neverything_read()\nbadges.pop(5)\nstats.pop(30)\n"
        "def open_tab():\n    return None\ndef settings_open():\n    return False\nproblems = equipment_problems()\nadd(Problems=problems)"
    )
    assert (len(found["Badges"]), len(found["Stats"])) == (25, 57)
    assert found["Problems"] == ["not all badges could be read", "not all stats could be read"]


@pytest.mark.parametrize("covered", [(40, 520), (120, 505), (120, 545)])
def test_something_in_front_of_a_badge(covered):
    """It's always at the same place on the screen: in front of the whole badge, of most of its texts, or only of its bar. So it looks once
    more, in smaller steps, and then that badge is somewhere else."""
    game = Game(known_wheel=100)
    game.covered = covered
    found, notes = game.go("collect_badges()\neverything_read()\nadd(First=sure_badges())\nadd(Problems=equipment_problems())")
    assert seen(found, "Badges") == right(game)["Badges"] and found["Problems"] == [] and found["First"] < 26
    assert all(abs(one[2] - one[1] / 5) < 0.01 for one in found["Badges"])


def test_how_many_ranks_you_have():
    """The game says that at the top. When it isn't the same in the end, something went wrong, but what it has is still there."""
    for says, problems in (("66 / 120 Badges", []), ("67 / 120 Badges", ["not all badges could be read"]), ("Badges", [])):
        game = Game(known_wheel=100, badges=24)
        game.texts = [says if text.endswith("/ 120 Badges") else text for text in game.texts]
        found, _ = game.go()
        assert seen(found, "Badges") == right(game)["Badges"] and found["Problems"] == problems, says


def test_badges_that_it_is_not_sure_about():
    """When your rank can't be read, it looks once more, and it keeps what it has when that is no better. Then it only goes by the colours."""
    for lost in gear.RANKS[:5]:  # also the one for who doesn't have it yet
        game = Game(known_wheel=100)
        game.read = lambda *about, lost=lost, read=game.read: [one for one in read(*about) if one.text != lost]
        found, notes = game.go()
        there = any(gear.RANKS[game.rank(i)] == lost for i in range(26))
        assert game.clicks.count("badges") == 2 + 2 * there and seen(found, "Badges") == right(game)["Badges"] and found["Problems"] == []
    game = Game(known_wheel=100)
    top = game.HEAD + game.NEXT * 4  # the green one of its ranks is in front of nothing, but its color is another one
    game.menus["badges"][0][top + 50 : top + 67][(game.menus["badges"][0][top + 50 : top + 67] == LIME[::-1]).all(axis=2)] = (178, 195, 204)
    found, notes = game.go()
    assert found["Badges"][4][:2] == [game.names[4], 5] and game.clicks.count("badges") == 4 and found["Problems"] == []  # then it's what the word says


@pytest.mark.parametrize("which, looks, misread, says", [
    (5, "first", "4,205 / 5,000 Things", "4,005 / 5,000 Things"), (5, "second", "", "4,005 / 5,000 Things"), (5, "both", "1,005 / 5,000 Things", ""), (5, "both", "4,0055,000 Things", ""),
    (4, "first", "Complete! (Total: 8,000,000)", "Complete! (Total: 5,000,000)"), (4, "both", "Complete! (Total; 5,000,000)", "Complete! (Total; 5,000,000)"), (4, "both", "", ""),
    (5, "both", "27:21:44 / 30:00:00", "27:21:44 / 30:00:00"),
])  # fmt: skip
def test_a_number_that_was_misread(which, looks, misread, says):
    """How much of the bar is green shows that. Then it looks once more, and when that isn't better there is no number. Of a total and of a
    time it doesn't know that, so there it's only what two looks agree about."""
    game = Game(known_wheel=100)
    real = game.on_the_bar(which)
    wrong = lambda sure: looks == "both" or sure == (looks == "second")
    game.line = lambda picture, sure=False, line=game.line: misread if (text := line(picture, sure)).startswith(real) and wrong(sure) else text
    found, _ = game.go()
    wanted = right(game)["Badges"]
    wanted[which][2] = says
    assert seen(found, "Badges") == wanted and found["Problems"] == [] and game.clicks.count("badges") == (2 if says else 4)


@pytest.mark.parametrize("gone, question", [
    (0.1, "collect_items()"), (0.6, "collect_items()"), (2, "collect_items()\nwait(2)\nequipment_problems()"), (2, "collect_items()\nwait(2)\nsays.pop(3)\nequipment_problems()"),
])  # fmt: skip
def test_the_buffs_are_not_back_yet(gone, question):
    """Your hive was open until now, and then they come back a moment later than the rest."""
    found, _ = Game(gone=gone).go(f"badges_seen = stats_seen = True\n{question}\neverything_read()")
    assert found["Buffs"] == {"Science Enhancement": 31, "Tabby Love": 1000}


def test_it_does_not_take_long():
    """Every menu is gone through once. So for all of it together it needs a few seconds."""
    game = Game(grid=True, known_wheel=100)
    start = game.now
    game.go()
    assert game.now - start < 9 and game.clicks == ["badges", "check", "check", "badges", "settings", "settings"]


@pytest.mark.parametrize("breaks", ["", "everything_read()\nbadges.pop(5)\nstats.pop(30)\n"])
def test_when_reading_takes_long(breaks):
    """The game is done before all of it has been read. So it waits for that before it says that something isn't there."""
    game = Game(known_wheel=100)
    read = game.read
    game.read = lambda *about: time.sleep(0.01) or read(*about)
    found, _ = game.go(f"look_at_equipment()\nsettings(False)\n{breaks}problems = equipment_problems()\nadd(Problems=problems)")
    for name, wanted in right(game).items():
        assert seen(found, name) == wanted, name
    assert game.clicks.count("badges") == game.clicks.count("settings") == (4 if breaks else 2)


@pytest.mark.parametrize("known, more", [(100, 0), (0, 1), (60, 1)])
def test_it_scrolls_as_little_as_it_can(known, more):
    """It goes so far that there always is a row that is on both pictures, and it knows when it sees the last one. When it doesn't know
    how far a notch goes, or something wrong about that, it finds that out with the first step."""
    game = Game(known_wheel=known)
    game.go("look_at_equipment()\nsettings(False)")
    for tab in ("badges", "settings"):
        down = [when for name, up, when in game.turns if name == tab and up < 0]
        steps = 1 + sum(after - before > 0.1 for before, after in zip(down, down[1:]))
        least = -(-(len(game.menus[tab][0]) - (BOTTOM - TOP)) // 600)
        assert least <= steps <= least + more


@pytest.mark.parametrize("misses", [("badges",), ("settings",), ("check",), ("badges", "check", "check", "settings")])
def test_a_click_that_the_game_misses(misses):
    """Then it clicks once more, and it still has to be like it was in the end."""
    game = Game(misses=misses, grid="check" in misses)
    found, _ = game.go()
    assert found["Problems"] == [] and (len(found["Badges"]), len(found["Stats"])) == (26, 58)
    assert not game.misses and game.grid == ("check" in misses) and game.tab is None
    assert game.clicks.index("settings") == len(game.clicks) - 2 - misses.count("settings")  # so the badges were done by then


@pytest.mark.parametrize("read, which", [("", 5), (":", 5), (None, 5), ("", 23)])
def test_a_name_that_can_not_be_read(read, which):
    """Then that badge isn't there, and it says so. Something else on it is never seen as its name. Also when it's the last one, and you don't
    have a rank there."""
    game = Game(badges=24)
    number = game.texts.index(game.names[which])
    game.texts[number] = read
    if read is None:  # it isn't even seen that there is something
        pixels = game.menus["badges"][0]
        pixels[(pixels == (77, *divmod(number, 250))).all(axis=2)] = CREAM[::-1]
    found, _ = game.go()
    assert [one[0] for one in found["Badges"]] == [*game.names[:which], *game.names[which + 1 :]] and found["Problems"] == ["not all badges could be read"]


def test_after_the_badge_menu():
    """Other lists are looked at like before."""
    found, _ = Game(known_wheel=100).go("collect_badges()\nadd(Through=see_through is None, Down=came_down, Tab=open_tab() is None)")
    assert found == {"Through": True, "Down": 0, "Tab": True, "Badges": found["Badges"]}
    found, _ = Game(known_wheel=100).go("collect_stats()\nadd(Through=see_through is None, Open=settings_open())")
    assert found == {"Through": True, "Open": True, "Stats": found["Stats"]}


def test_an_icon_that_says_nothing():
    """It says that not all of it could be read, and the others are there. It doesn't look at those again."""
    game = Game(silent=(2,))
    found, _ = game.go()
    assert found["Items"] == [one for i, one in enumerate(game.says[:5]) if i != 2] and found["Problems"] == ["not all items could be read"]
    assert [game.pointed.count(i) for i in range(7) if i != 2] == [1] * 6


def test_a_buff_without_a_number():
    """Then none of them is there, because without it you can't see whether you have that one."""
    for question in ("", "def buff(p):\n    return 'Science Enhancement' if p.x == 0 else ''\ncollect_items(True)\neverything_read()\n"):  # also when it's gone later
        game = Game()
        game.numbers = {0: "x31"}
        found, _ = game.go(f"look_at_equipment()\nsettings(False)\n{question}problems = equipment_problems()\nadd(Problems=problems)")
        assert "Buffs" not in found and found["Problems"] == ["not all buffs could be read"]


def test_the_mouse_is_not_noticed():
    """Then it moves a bit, right away."""
    game = Game(misses=(0, 3, 6))
    found, _ = game.go("collect_items()\neverything_read()")
    assert found["Items"] + found["Vouchers"] == game.says and not game.misses


@pytest.mark.parametrize("slow, twice, question", [
    (0.2, False, "collect_items()\neverything_read()"), (0.45, True, "collect_items()\neverything_read()\ncollect_items(True)"), (0.45, True, "collect_items(True)"),
])  # fmt: skip
def test_a_text_that_comes_late(slow, twice, question):
    """So it can still be the one of the icon before it. Two of them can also really say the same, and then it takes longer to be sure."""
    game = Game(slow=slow)
    game.says[6] = game.says[5] if twice else game.says[6]
    found, _ = game.go(question)
    assert found["Items"] + found["Vouchers"] == game.says


def test_another_text_beside_it():
    game = Game()
    game.beside = True
    assert game.go()[0]["Items"] == game.says[:5]


def test_when_the_game_says_nothing_at_all():
    """Then it doesn't try all of them."""
    game = Game(silent=range(7))
    start = game.now
    found, _ = game.go("collect_items()\ncollect_items(True)\nadd(Said=len(says))")
    assert found["Said"] == 0 and "Items" not in found and game.now - start < 9


def test_nobody_wears_anything():
    """Somebody who just started has no icons, and that isn't wrong."""
    game = Game()
    game.icons = []
    found, _ = game.go()
    assert "Items" not in found and found["Problems"] == [] and len(found["Badges"]) == 26


def test_the_speed_is_on_the_screen_after_the_stats():
    """Or a bit higher, when the window is as low as here. So it doesn't have to look for that in all of the tab."""
    game = Game(known_wheel=100)
    found, _ = game.go("collect_stats()\neverything_read()\nbefore = clock()\nspeed = walking_speed()\nadd(Speed=speed, Took=clock() - before)")
    assert found["Speed"] == 33.35 and found["Took"] < 1.2 and game.clicks == ["settings"]
    game = Game()
    found, _ = game.go("at_the_end = True\nadd(Speed=walking_speed())")  # when your character started again, the tab can be at its top
    assert found["Speed"] == 33.35


def test_the_words_of_the_macro():
    """Where the rows of a menu are, and the icons, counted from the corner of the window."""
    game = Game()
    found, _ = game.go("p = look(5, 300, 40, 200)\nadd(Rows=stripes(p, 10, [1, 2, 3]), Icons=round_icons(look(1200, 840, 200, 240)))")
    assert found["Rows"] == [] and [one[2] for one in found["Icons"]] == [False] * 5 + [True] * 2
    assert all(abs(one[0] - x) < 2 and abs(one[1] - y) < 2 for one, (x, y, _) in zip(found["Icons"], game.icons))
    found, _ = game.go("p = white_text(look(700, 300, 60, 50))\nadd(Corner=[p.x, p.y, p.w, p.h])")
    assert found["Corner"] == [700, 300, 60, 50]
    pixels = np.zeros((50, 9, 3), np.uint8)
    pixels[3:7, 4] = pixels[40:, 4] = (30, 20, 10)
    assert Tools.stripes(None, Picture(pixels, 100, 200), 104, [10, 20, 30]) == [[203, 4], [240, 10]]


def test_the_rows_of_a_menu():
    """The ones that are completely on a picture. Nothing in the game behind it counts, and rows of another height are never the same."""

    class Still(Pretend):
        screen = np.zeros((1080, 1920, 3), np.uint8)

        def picture(self, x, y, wide, high):
            return self.screen[y : y + high, x : x + wide].copy()

    for top, high in ((160, 30), (220, 26), (270, 5), (300, 40), (990, 30)):
        Still.screen[top : top + high, :306] = PALE[::-1]
    found = Still().play("p = look(0, 169, 306, 841)\nrows = rows_in(p, stat_rows)\nadd(Rows=rows, Same=[round(same_row(p, rows[0], p, one)) for one in rows])")
    assert found == {"Rows": [[220, 26], [300, 40]], "Same": [1, 0]}


# ---------------------------------------------------------- what is kept

FOUND = {
    "Buffs": {"Science Enhancement": 31, "Tabby Love": 1000}, "Items": WORN, "Vouchers": VOUCHERS,
    "Badges": [["Quest", 4, 0.2526, "1,263"], ["Goo", 5, 1, "1,086,441,526,271"], ["Hive Combo", 0, 0.2, "1"]],
    "Stats": [["Convert Rate", "6938%"], ["Something New", "4"], ["Movespeed", "33.35"], ["Something Else", "5"], ["Red Attack", "3"]],
}  # fmt: skip


def small(things):
    return {name.lower(): one for name, one in things.items()}


def test_it_stays_on_this_computer():
    mine = Mine()
    assert mine.keep(FOUND) and not mine.keep(json.loads(json.dumps(FOUND)))
    assert mine.gear.badges[0].part == 0.2526 and mine.gear.badges[1].done
    assert mine.keep({"Vouchers": []}) and len(mine.gear.items) == 5  # the rest is still there
    mine.found("")
    files.save("mine", mine.text())
    again = Mine()
    again.load()
    assert again.gear == mine.gear and all(mine.letter()[name] == one for name, one in again.gear.things().items())
    (files.FOLDER / "mine.json").unlink()


@pytest.mark.parametrize("odd", [
    {"items": "no"}, {"items": [5, None, [], [""], ["a", 5], {"a": 1}]}, {"badges": [["Quest"], ["Quest", 4], ["Quest", "4", 1], ["Quest", 4, "a"], [5, 4, 1], ["", 4, 1], [["Quest"], 4, 1], "Quest", None, {"a": 1}]},
    {"stats": [["only a name"], ["a", 5]]}, {"buffs": [1]}, {"buffs": {"Haste": 4, "Tabby Love": "x"}},
])  # fmt: skip
def test_something_odd_in_your_account(odd):
    """It can't show that, and the rest still works."""
    got = Gear().with_(odd)
    assert not any(got) and Gear().with_(small(FOUND) | odd).things().keys() == got.things().keys()
    far = Gear().with_({"badges": [["Quest", 99, -5], ["x" * 999, -3, 7]], "items": [["x" * 999] * 3] * 999})
    assert far.badges == (("Quest", 5, 0, ""), ("x" * 200, 0, 1, "")) and len(far.items) == gear.MOST and len(far.items[0].name) == 200


@pytest.mark.parametrize("name, rank, part, right", [
    ("Honey", 5, 1, ("Convert Rate", "x2.5", "Complete!")), ("Playtime", 3, 0.928, ("Bee Movespeed", "+3%", "93% of 30 Days")), ("Hive Combo", 0, 0.2, ("Lob Pollen", "", "20% of 5 Hive Combos Discovered")),
    ("Quest", 4, 0.252, ("Capacity", "x2.0", "25% of 5,000 Quests")), ("Mountain Top", 1, 0, ("Gifted Bee Pollen", "+1%", "0% of 10B Pollen")), ("Something New", 2, 0.5, ("", "", "50%")),
])  # fmt: skip
def test_what_a_badge_gives(name, rank, part, right):
    """Your game says which one it is and your rank, and gear.json has the rest. So a new one is there too, but without that."""
    for row in ([name, rank, part], [name, rank, part, ""], [name, rank, "Something", "x9", "", part]):  # as it was in version 0.44, and before that
        [one] = Gear().with_({"badges": [row]}).badges
        assert (one.gives, one.amount, one.goal) == right and one == (name, rank, part, "")


@pytest.mark.parametrize("name, rank, text, have, goal", [
    ("Quest", 4, "1,267/ 5,000 Quests", "1,267", "1,267 / 5,000 Quests"), ("Battle", 4, "243.104 /500.000Batle Points", "243,104", "243,104 / 500,000 Battle Points"),
    ("Ability", 4, "1.49M / 5M Ability Tokens", "1.49M", "1.49M / 5M Ability Tokens"), ("Sticker Stack", 2, "86 / 100Stickers in Stack", "86", "86 / 100 Stickers in Stack"),
    ("Mountain Top", 2, "503B / 1T Pollen", "503B", "503B / 1T Pollen"), ("Honey", 5, "Complete! (Total: 19,386,665,410,435)", "19,386,665,410,435", "Complete! (Total: 19,386,665,410,435)"),
    ("Goo", 5, "Complete! (Total: 14,689,536.528,545", "14,689,536,528,545", "Complete! (Total: 14,689,536,528,545)"),
    ("Playtime", 3, "27:21:44 /30:00:00", "27:21:44 / 30:00:00", "27:21:44 / 30:00:00"), ("Quest", 4, "1,267 / 9,000 Quests", "1,267 / 9,000 Quests", "1,267 / 9,000 Quests"),
    ("Something New", 2, "3 / 50 New Things", "3 / 50 New Things", "3 / 50 New Things"), ("Quest", 4, "Quests", "", "50% of 5,000 Quests"),
    ("Quest", 5, "5,001 / 5,000 Quests", "5,001", "Complete! (Total: 5,001)"),
])  # fmt: skip
def test_how_far_you_are_with_a_badge(name, rank, text, have, goal):
    """Only your own number is kept. All of it is there when the game says something else about what you need than gear.json does."""
    for row in ([name, rank, 0.5, text], [name, rank, "Something", "x9", text, 0.5], [name, rank, 0.5, have]):  # also when it was saved like that
        [one] = Gear().with_({"badges": [row]}).badges
        assert (one.have, one.goal, one.part) == (have, goal, 0.5)


def test_the_names_above_the_stats():
    found = gear.sections(Gear().with_(small(FOUND)).stats)
    assert {name: [one.name for one in all_] for name, all_ in found.items()} == {
        "Conversion": ["Convert Rate", "Something New"], "Player": ["Movespeed", "Something Else"], "Attack": ["Red Attack"],
    }  # fmt: skip


# ---------------------------------------------------------- the page


@pytest.fixture
def page(make_window):
    window = make_window()
    window.tabs.go(2)
    window.character.tabs.go(1)
    window._on_row(json.loads(json.dumps(FOUND)))
    return window.equipment


def click(grid, one):
    place = grid.places[grid.items.index(one)]
    grid.verticalScrollBar().setValue(round((place.top() - 50) * grid._ratio))
    QTest.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=(place.center() - QPointF(0, grid._shift)).toPoint())


def press_x(card):
    QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=dict(card._spots)["close"].boundingRect().center().toPoint())


def press_escape(window):
    window.setFocus()
    QTest.keyClick(window, Qt.Key.Key_Escape)


def shown(page):
    return {group.name: [one.name for one in group.items] for group in page.grid._groups}


def test_the_tabs_of_character(make_window):
    window = make_window()
    assert window.character.tabs.names == ["Honey", "Equipment"] and window.character.pages.currentWidget() is window.honey
    window.tabs.go(2)
    window.character.tabs.go(1)
    assert shown(window.equipment) == {} and window.equipment.grid.words == "Press Inspect hive to see your equipment here."
    assert window.equipment.search.isVisible() and window.equipment.stats.isVisible()


def test_everything_is_on_the_page(page):
    assert shown(page) == {
        "Permanent Buffs": ["Science Enhancement", "Tabby Love", "Polar Power", *(one[0] for one in VOUCHERS)], "Items": [one[0] for one in WORN],
        "Badges": ["Quest", "Goo", "Hive Combo"],
    }  # fmt: skip
    assert [(one.amount, one.have) for one in page.grid.items[:5]] == [("x31", True), ("x1,000", True), ("", False), ("", True), ("", True)]
    assert [one.value for one in page.stats.items] == ["6938%", "4", "33.35", "5", "3"]
    page.grab()
    before = [*page.grid.items, *page.stats.items]
    page.window()._on_row(json.loads(json.dumps(FOUND)))  # the same once more changes nothing
    page.put(page.window().mine.gear)
    assert all(one is other for one, other in zip(before, [*page.grid.items, *page.stats.items], strict=True))


def test_a_click_on_what_you_wear(page):
    """Shows what that gives in place of your stats. The X, Escape and other data close it."""
    voucher, mask, belt, badge = page.grid.items[4], page.grid.items[5], page.grid.items[8], page.grid.items[-1]
    for close in (lambda: press_x(page.card), lambda: press_escape(page.window())):
        click(page.grid, mask)
        assert page.card.isVisible() and not page.stats.isVisible() and page.card.values["Item"].gives == tuple(WORN[0][1:])
        page.card.grab()
        for other in (badge, voucher):  # everything about those is on it already
            click(page.grid, other)
        assert page.grid.chosen is mask
        close()
        assert page.card.isHidden() and page.stats.isVisible() and page.grid.chosen is None
    click(page.grid, belt)
    page.grab()  # it says nothing about that one
    page.window()._on_row({"Items": WORN[:2]})
    assert page.card.isHidden() and shown(page)["Items"] == ["Demon Mask", "Silver Cog Amulet"]
    click(page.grid, page.grid.items[5])
    page.window()._on_row({"Stats": [["Convert Rate", "1%"]]})
    assert page.card.isVisible() and page.stats.isHidden()  # that one is still there
    page.open(None)
    assert [one.value for one in page.stats.items] == ["1%"]


def test_searching_your_equipment(page):
    page.search.entry.setText("red")
    assert shown(page) == {"Permanent Buffs": [], "Items": ["Demon Mask"], "Badges": []} and [one.name for one in page.stats.items] == ["Red Attack"]
    page.search.entry.setText("master")
    assert shown(page)["Badges"] == ["Quest", "Goo"] and not page.stats.items and page.stats.words == "Nothing found."
    page.search.entry.setText("voucher")
    assert shown(page) == {"Permanent Buffs": [one[0] for one in VOUCHERS], "Items": [], "Badges": []}
    for words, found in (("convert rate", "Science Enhancement"), ("gather pollen", VOUCHERS[0][0])):  # what they give isn't on them, but you can find them by it
        page.search.entry.setText(words)
        assert shown(page)["Permanent Buffs"] == [found]
    page.search.entry.setText("")
    assert len(page.stats.items) == 5


def test_the_pictures(page):
    """Almost everything has one, with the name that the game gives it. The vouchers use the ones of the Sticker Book."""
    known = facts.gear_names()
    missing = lambda kind, names: set(names) - {file.stem for file in (PICTURES / kind).glob("*.png")}
    assert missing("equipment", known.worn) <= {"Strange Goggles", "Brave Guard", "Hasty Guard", "Bomber Guard", "Looker Guard"}
    amulets = [f"{tier} {one}" for tier in known.tiers for one in known.amulets]
    of = lambda name: equipment.round_icon(gear.Item(name, ()))
    assert all(of(one) for one in amulets if one != "Supreme Stick Bug Amulet")  # that one isn't in the game
    assert not missing("badges", (f"{name} {rank}" for name in known.badges for rank in gear.RANKS[1:])) and not missing("buffs", known.buffs)
    assert all(equipment.round_icon(one) for one in page.grid.items if isinstance(one, gear.Item))
    buffs = [one.picture() for one in page.grid.items[:5]]
    assert buffs[0] is picture("buffs", "Science Enhancement") and buffs[2] is grayed("buffs", "Polar Power")
    assert [buffs[3], buffs[4]] == [picture("stickers", one[0]) for one in VOUCHERS] and equipment.Buff.ticket(gear.Item("Something New", ())).picture() is None
    assert of("Gold Moon Amulet") is of("Moon Amulet") is not of("Gold Cog Amulet") is not of("Silver Cog Amulet") and of("Something New") is None
    assert equipment._initials("Silver Cog Amulet") == "SC" and equipment._initials("Mondo B.B.M. Mask") == "MBM"


def drawn(wide, high, draw):
    """The colours on a picture of this size, after draw(p)."""
    paper = QPixmap(wide, high)
    paper.fill(QColor("white"))
    p = QPainter(paper)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw(p)
    p.end()
    seen = paper.toImage()
    return lambda x, y: seen.pixelColor(x, y).name().upper()


def test_the_ring_of_an_icon(monkeypatch, app):
    """It isn't the one of the picture, because that isn't sharp. Nothing of the picture is outside of it."""
    icon = QPixmap(98, 98)
    icon.fill(QColor("#123456"))
    for name, found, ring, inside in (
        ("Demon Mask", icon, equipment.WORN[0], "#123456"), ("Moon Amulet", icon, equipment.AMULET[0], "#123456"), ("Something New", None, *equipment.WORN),
    ):  # fmt: skip
        monkeypatch.setattr(equipment, "picture", lambda kind, name, found=found: found)
        at = drawn(200, 200, lambda p: equipment.draw_ring(p, gear.Item(name, ()), QPointF(100, 100), 200))
        assert [at(x, 100) for x in (26, 33)] == [ring, inside] and [at(100, y) for y in (14, 5)] == [ring, equipment.EDGE]
        assert at(3, 3) == "#FFFFFF" == at(196, 196)


def test_the_medal_of_a_badge(app):
    """It's the one of your rank. Without one you see the first one, and that isn't darker."""
    bright = {}
    for rank in range(6):
        one = gear.Badge("Honey", rank, 0.5)
        at = drawn(232, 92, lambda p: equipment.Things.draw(p, one, 232, 92, ""))
        bright[rank] = [sum(int(at(36, y)[i : i + 2], 16) for i in (1, 3, 5)) for y in (21, 40)]  # on its ring, and in the middle
        assert at(8, 12) == equipment.RANK[rank]
    assert bright[0] == bright[1] and len({tuple(one) for one in bright.values()}) == 5


def test_a_buff_that_you_do_not_have(app):
    """Then it has no colours."""
    for amount in (0, 5):
        at = drawn(232, 70, lambda p: equipment.Things.draw(p, equipment.Buff.of("Tabby Love", amount), 232, 70, ""))
        colours = [int(at(12, 50)[i : i + 2], 16) for i in (1, 3, 5)]
        assert max(colours) - min(colours) > 100 if amount else max(colours) - min(colours) < 8


@pytest.mark.parametrize("one, lines, until", [
    (equipment.Buff.of("Science Enhancement", 31), 2, 140), (equipment.Buff.of("Tabby Love", 1000), 2, 200),
    *((equipment.Buff.ticket(gear.Item(name, ("x2 Bee Gather Pollen",))), 1, None) for name in ("x2 Bee Gather Voucher", "Something New")),
])  # fmt: skip
def test_the_card_of_a_buff(app, one, lines, until):
    """It has the name and how many you have, and nothing behind that. A voucher only has its name, in the middle. Without a picture there are
    letters."""
    at = drawn(232, 70, lambda p: equipment.Things.draw(p, one, 232, 70, ""))
    rows = [y for y in range(3, 67) if len({at(x, y) for x in range(72, 228)}) > 1]
    assert sum(y - 1 not in rows for y in rows) == lines
    if one.voucher:
        assert at(8, 9) == equipment.VOUCHER and len({at(x, 35) for x in range(12, 60)}) > 5 and abs((rows[0] + rows[-1]) / 2 - 35) < 4
    else:
        assert {at(x, y) for x in range(until, 228) for y in range(34, 67)} == {at(228, 35)}
