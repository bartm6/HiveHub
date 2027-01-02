"""Everything a macro can do. The names in words() are the words you can use in a macro file.

Places are always in pixels of the game window, counted from its top left corner. A macro usually
multiplies them by scale(), so that they are right with every display scaling.
"""
from __future__ import annotations

import logging
import queue
import re
import threading
import time
from typing import Callable

import numpy as np

from . import book, comb, facts, hover
from .honey import place as honey_place
from .honey import read as read_honey
from .honey import scale_of
from .reader import Reader, has_words, to_number

log = logging.getLogger(__name__)


class Stopped(Exception):
    """You pressed Stop or F3."""


class GameClosed(Exception):
    """The Roblox window went away."""


class Finished(Exception):
    """The macro says it is done, or that it can't go on."""

    def __init__(self, ok: bool, title: str, detail: str) -> None:
        super().__init__(title)
        self.ok, self.title, self.detail = ok, title, detail


class Picture:
    """A piece of the game window at one moment. It's only in the memory, and gone as soon as it was read."""

    __slots__ = ("pixels", "x", "y", "w", "h", "__weakref__")

    def __init__(self, pixels: np.ndarray, x: int, y: int) -> None:
        self.pixels, self.x, self.y, self.h, self.w = pixels, x, y, *pixels.shape[:2]


class Line:
    """One line of text in the game window."""

    __slots__ = ("text", "x", "y", "w", "h")

    def __init__(self, text: str, x: int, y: int, w: int, h: int) -> None:
        self.text, self.x, self.y, self.w, self.h = text, x, y, w, h


class Tools:
    """Runs in the background thread of runner.py.

    Every action goes through wait(), which checks many times per second whether you want to stop and
    whether Roblox is still in front. When it isn't, all keys are released and the macro pauses, so
    nothing is ever typed into another program. After free() Roblox doesn't have to be in front anymore.

    What the macro gives to later() happens in a second thread, with a reader of its own.
    """

    def __init__(self, game, camera, reader: Reader, stop: threading.Event, tell: Callable[..., None], second: Reader | None = None) -> None:
        self._game, self._camera, self._reader, self._stop, self._tell = game, camera, reader, stop, tell
        self._second = second or reader
        self._scale: float | None = None
        self._paused = 0.0  # seconds spent paused so far
        self._busy = True  # whether it needs the game, or only reads pictures that it already has
        self._helper: threading.Thread | None = None
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._asked = self._ready = 0  # how many things there were for later, and how many of those are done
        self._over = False
        self.mishaps = 0  # how many of those went wrong

    @staticmethod
    def names() -> set[str]:
        return {name for name in vars(Tools) if not name.startswith("_") and name not in ("names", "words", "close")}

    def words(self) -> dict[str, Callable]:
        return {name: getattr(self, name) for name in self.names()}

    # ---------------------------------------------------------- time

    def clock(self) -> float:
        """Seconds that go by while playing. Stands still during a pause."""
        return time.perf_counter() - self._paused

    def wait(self, seconds: float) -> None:
        end = self.clock() + seconds
        while True:
            self._check()
            left = end - self.clock()
            if left <= 0:
                return
            time.sleep(min(left, 0.015))

    def later(self, job: Callable[[], object]) -> None:
        """Do this while the macro goes on: reading a picture that it already has. It starts right away, one after the other."""
        if self._helper is None:
            self._helper = threading.Thread(target=self._help, name="read pictures", daemon=True)
            self._helper.start()
        self._asked += 1
        self._jobs.put(job)

    def to_read(self) -> int:
        """How many things from later() still have to be done."""
        self.wait(0)
        return self._asked - self._ready

    def _help(self) -> None:
        while (job := self._jobs.get()) is not None:
            try:
                job()
            except Stopped:
                pass
            except Exception:
                log.exception("A picture couldn't be read")
                self.mishaps += 1
            del job  # and with it the picture
            self._ready += 1

    def close(self) -> None:
        """The macro is done, so nothing has to be read anymore."""
        self._over = True
        if self._helper:
            self._jobs.put(None)
            self._helper.join(3)

    def _eyes(self) -> Reader:
        return self._second if threading.current_thread() is self._helper else self._reader

    # ---------------------------------------------------------- keys and mouse

    def press(self, key: str, times: int = 1) -> None:
        for _ in range(times):
            self.hold(key, 0.09)
            self.wait(0.07)

    def hold(self, keys: str, seconds: float, until: Callable[[], bool] | None = None) -> None:
        """Hold one key, or a few at once: hold("w+d", 2).

        `until` is a function that gets called again and again. The keys go up as soon as it gives True.
        """
        self._need_game()  # makes sure Roblox is in front before the first key goes down
        end = self.clock() + seconds
        for key in keys.split("+"):
            self._game.key_down(key)
        while until and self.clock() < end:
            if until():
                end = 0
            self.wait(0)
        self.wait(end - self.clock())
        for key in keys.split("+"):
            self._game.key_up(key)

    def mouse(self, x: float, y: float) -> None:
        self._need_game()
        self._game.move_mouse(round(x), round(y))

    def click(self, x: float | None = None, y: float = 0, times: int = 1, quick: bool = False) -> None:
        """Without a place it clicks where the mouse already is. With quick=True it doesn't wait for the game. Then
        the macro has to look whether it worked."""
        if x is None:
            self._need_game()
        else:
            self.mouse(x, y)
            self.wait(0.03 if quick else 0.1)
        for _ in range(times):
            self._game.mouse_down()
            self.wait(0.05 if quick else 0.08)
            self._game.mouse_up()
            self.wait(0.02 if quick else 0.12)

    def drag(self, x: float, y: float, to_x: float, to_y: float, seconds: float = 0.3) -> None:
        """Hold the left mouse button at one place and let go at another."""
        self.mouse(x, y)
        self.wait(0.1)
        self._game.mouse_down()
        start = self.clock()
        while self.clock() - start < seconds:
            part = (self.clock() - start) / max(0.01, seconds)
            self.mouse(x + (to_x - x) * part, y + (to_y - y) * part)
            self.wait(0.015)
        self.mouse(to_x, to_y)
        self.wait(0.1)
        self._game.mouse_up()

    def scroll(self, notches: int) -> None:
        """Turn the mouse wheel: up when notches is above zero, down when it is below."""
        for _ in range(abs(notches)):
            self._need_game()
            self.wait(0.01)
            self._game.scroll(1 if notches > 0 else -1)

    def free(self) -> None:
        """Give the mouse and keyboard back, when the macro only has to read what it already saw."""
        self._game.let_go()
        self._busy = False
        self._tell("free")

    # ---------------------------------------------------------- looking

    def width(self) -> int:
        return self._game.area()[2]

    def height(self) -> int:
        return self._game.area()[3]

    def scale(self) -> float:
        """How big the game draws its texts and buttons: 1.5 means 150%. That is the display scaling of Windows, unless the honey
        counter of the game shows that it's something else."""
        if self._scale is None:
            windows = self._game.scale()
            self._scale = scale_of(self.look(0, 0, None, 60 * 4).pixels, windows)
            log.info("The window is %s by %s, at %.0f%%. Windows says %.0f%%", self.width(), self.height(), self._scale * 100, windows * 100)
        return self._scale

    def look(self, x: float = 0, y: float = 0, w: float | None = None, h: float | None = None) -> Picture:
        """Take a picture of a part of the game window, or of all of it."""
        self._need_game()
        width, height = self.width(), self.height()
        left, top = min(width - 1, max(0, round(x))), min(height - 1, max(0, round(y)))
        right = width if w is None else max(left + 1, min(width, round(x + w)))
        bottom = height if h is None else max(top + 1, min(height, round(y + h)))
        return Picture(self._camera.picture(left, top, right - left, bottom - top), left, top)

    def part(self, picture: Picture, x: float, y: float, w: float, h: float) -> Picture:
        """A smaller piece of a picture. The place is still counted from the corner of the game window."""
        left, top = max(0, round(x) - picture.x), max(0, round(y) - picture.y)
        right, bottom = max(left + 1, round(x + w) - picture.x), max(top + 1, round(y + h) - picture.y)
        return Picture(picture.pixels[top:bottom, left:right], picture.x + left, picture.y + top)

    def read(self, picture: Picture, shortest: float = 0, longest: float = 99999) -> list[Line]:
        """Every line of text, from top to bottom. Skipping lines by their width makes it faster."""
        found = self._eyes().lines(picture.pixels, max(1.0, self.scale()), shortest, longest)
        lines = [Line(t, picture.x + left, picture.y + top, r - left, b - top) for t, left, top, r, b in found]
        log.info("Read %s", [one.text for one in lines])
        self.wait(0)
        return lines

    def line(self, picture: Picture, sure: bool = False) -> str:
        """The text on a picture of one line. With sure=True it is empty unless two looks agree."""
        reader = self._eyes()
        text = reader.sure_line(picture.pixels) if sure else reader.line(picture.pixels)
        log.info("Line %r", text)
        self.wait(0)
        return text

    def colour(self, picture: Picture, x: float, y: float) -> list[int]:
        """Red, green and blue at one place."""
        pixels = picture.pixels
        down = min(pixels.shape[0] - 1, max(0, round(y) - picture.y))
        across = min(pixels.shape[1] - 1, max(0, round(x) - picture.x))
        return [int(v) for v in pixels[down, across][::-1]]

    def share(self, picture: Picture, colour: list[int], reach: int = 25) -> float:
        """How much of a picture has about this colour, from 0 to 1."""
        apart = np.abs(picture.pixels.astype(np.int16) - np.array(colour[::-1], np.int16)).max(axis=2)
        return float((apart <= reach).mean())

    def alike(self, one: Picture, other: Picture, reach: int = 25) -> float:
        """How much of two pictures of the same size looks the same, from 0 to 1."""
        if one.pixels.shape != other.pixels.shape:
            return 0.0
        apart = np.abs(one.pixels.astype(np.int16) - other.pixels.astype(np.int16)).max(axis=2)
        return float((apart <= reach).mean())

    def face(self, picture: Picture) -> str:
        """The name of the bee whose face is on a small square picture. Empty when it is none of them."""
        return self._reader.face(picture.pixels)

    def wax(self, picture: Picture) -> str:
        """The name of the wax in a slot of a beequip. Empty when it is none of them."""
        return self._reader.wax(picture.pixels)

    def stickers(self, picture: Picture) -> list[book.Sticker]:
        """Everything that is completely on a picture of the Sticker Book or the Index: its name (empty when it isn't known), its
        place, and whether it's in the Sticker Stack (stacked)."""
        return [one._replace(x=one.x + picture.x, y=one.y + picture.y) for one in book.find(picture.pixels, self.scale())]

    def moved(self, before: Picture, after: Picture) -> int | None:
        """How many pixels a list was scrolled between two pictures of it. None when that was too far to tell."""
        return book.moved(before.pixels, after.pixels)

    def stripes(self, picture: Picture, x: float, colour: list[int], reach: int = 10) -> list[list[int]]:
        """Where this colour is on the line that goes straight down at x, as [[y, height], ...]. For the rows of a menu."""
        across = min(picture.w - 1, max(0, round(x) - picture.x))
        there = np.abs(picture.pixels[:, across].astype(np.int16) - np.array(colour[::-1], np.int16)).max(axis=1) <= reach
        edges = np.flatnonzero(np.diff(np.concatenate(([False], there, [False])).astype(np.int8)))
        return [[int(top) + picture.y, int(end - top)] for top, end in edges.reshape(-1, 2)]

    def round_icons(self, picture: Picture) -> list[list]:
        """The round icons at the right of the hotbar that are on this picture, as [[x, y, whether it's a voucher], ...]. Those are of
        what you wear, and of your vouchers."""
        found = hover.round_icons(picture.pixels, self.scale(), self.width() / 2 - picture.x, self.height() - picture.y)
        return [[x + picture.x, y + picture.y, voucher] for x, y, voucher in found]

    def white_text(self, picture: Picture) -> Picture:
        """Only the white letters in a dark box that you can see through, as dark ones on white. Then read() doesn't see what is
        behind that box."""
        return Picture(hover.white_text(picture.pixels, self.scale()), picture.x, picture.y)

    def buff(self, picture: Picture) -> str:
        """The name of the permanent buff on a picture of its square. Empty when it's none of those, such as a buff that ends."""
        apart, name = hover.buff(picture.pixels)
        log.info("Buff %.0f from %s", apart, name)
        return name if apart < hover.ALIKE else ""

    def find_hive(self, seconds: float = 3) -> list | None:
        """Where your open hive is: [a picture of the whole game, size, right, down, slots], or None when it isn't there. The game
        comes closer to a hive with fewer slots, so that is different for everybody. It can still be busy with that, so the hive
        has to be at the same place on two pictures. `slots` is how many slots are unlocked in each of the 5 columns, from the
        bottom to the top."""
        end = self.clock() + seconds
        while True:
            picture = self.look()
            place = comb.find(picture.pixels)
            log.info("Hive %.3f of its usual size, %.0f to the right, %.0f down, about %.1f bees", *place)
            again, late = self.look(), self.clock() > end
            if place[3] >= comb.POOR and (late or comb.is_still_there(picture.pixels, again.pixels, place)):
                slots = comb.slots(again.pixels, place)
                log.info("These slots are unlocked: %s", slots)
                return [again, *place[:3], slots]
            if late:
                return None
            self.wait(0.1)

    def lit(self, picture: Picture, place: list, column: int, row: int) -> bool:
        """Whether a bee is gifted, because then the edges of its cell light up. `place` is the size, right and down of find_hive()."""
        return comb.lit(picture.pixels, column, row, place)

    # ---------------------------------------------------------- what is known about the game

    def combo(self, title: str) -> dict | None:
        """The hive combo with this name, as its "name" and what it "does". A letter of it can be misread."""
        found = facts.combo_named(title)
        return {"name": found.name, "does": [f"[Hive Bonus] {text}" for text in found.does]} if found else None

    def combo_places(self, title: str, bee: str, column: int, row: int) -> list[dict]:
        """Every hive combo has its own shape. So this gives which bee is in which slot, as {(column, row): "Gifted Riley"}, when
        this bee of it is in this slot. That's a list, because it can have the same bee in it twice."""
        found = facts.combo_named(title)
        return found.places(bee, column, row) if found else []

    def combos_in(self, bees: dict) -> list:
        """The hive combos that bees make: {(column, row): "Riley"} gives [[name, places], ...]. For when the name can't be read."""
        return [[combo.name, places] for combo, places in facts.combos_in(bees)]

    def how_full(self, text: str) -> float | None:
        """How much "1,263 / 5,000 Quests" is, from 0 to 1. None when it doesn't say that."""
        return facts.part_of(text)

    def spelled(self, text: str) -> str:
        """The text like the game writes it, for when a letter was misread or a space got lost."""
        return facts.spelled(text)

    # ---------------------------------------------------------- text

    def has(self, words: str, text: str | list[Line]) -> bool:
        """Whether the words are in a text or in lines from read(). One misread letter is fine."""
        return has_words(words, text if isinstance(text, str) else " ".join(one.text for one in text))

    def match(self, pattern: str, text: str) -> list[str] | None:
        """Search with a regular expression. Gives the parts between brackets, or None."""
        found = re.search(pattern, text)
        return list(found.groups() or (found[0],)) if found else None

    def number(self, text: str) -> float | None:
        return to_number(text)

    def honey(self) -> int | None:
        """The honey that you have now, from the top of the game."""
        for _ in range(3):
            self._need_game()
            found, sure = read_honey(self._camera.picture(*honey_place(self.width(), self.scale())), self._reader, self.scale())
            log.info("Honey %s%s", found, "" if sure else ", but not sure")
            if sure:
                return found
            self.wait(0.08)
        return None

    # ---------------------------------------------------------- telling

    def step(self, title: str, detail: str = "", part: float | None = None) -> None:
        """Show what is happening, on top of the game. `part` is how much of it is done, from 0 to 1. Then the detail is in the bar."""
        log.info("Step %r %r", title, detail)
        self._tell("step", title=str(title)[:80], detail=str(detail)[:120], part=part)

    def add(self, **values) -> None:
        """Show a row of data in the window. The names become the columns of a table.

        With Row and Column (1 to 10 and 1 to 5) it becomes a cell of the hive instead. Adding the same
        cell again adds to what is already there. Book is how many you have of each sticker, and Stack is for each
        sticker whether it's in the Sticker Stack. A value can be a list, but never a picture.
        """
        log.info("Row %s", values)
        self._tell("row", values={k: self._simple(v) for k, v in values.items()})

    def _simple(self, value):
        if isinstance(value, dict):
            return {str(k)[:100]: self._simple(v) for k, v in list(value.items())[:500]}
        if isinstance(value, (list, tuple)):
            return [self._simple(one) for one in value[:500]]
        return value if isinstance(value, (int, float)) else str(value)[:300]

    def done(self, title: str, detail: str = "") -> None:
        raise Finished(True, str(title)[:200], str(detail)[:300])

    def fail(self, title: str, detail: str = "") -> None:
        raise Finished(False, str(title)[:200], str(detail)[:300])

    def note(self, text: str) -> None:
        """Write something in the log."""
        log.info("Note %s", str(text)[:1000])

    # ---------------------------------------------------------- stopping and pausing

    def _need_game(self) -> None:
        if threading.current_thread() is self._helper:
            raise RuntimeError("Something for later can't use the game")
        self._busy = True
        self._check()

    def _should_stop(self) -> bool:
        return self._stop.is_set() or self._game.stop_key_pressed()

    def _check(self) -> None:
        """Stop or pause if needed."""
        if threading.current_thread() is self._helper:  # it only reads, and has nothing to do with the game
            if self._over or self._stop.is_set():
                raise Stopped
            return
        if self._should_stop():
            raise Stopped
        if not self._busy or self._game.in_front():
            return
        # Windows can report "nothing in front" for an instant, so look twice.
        time.sleep(0.03)
        if self._game.in_front():
            return

        started = time.perf_counter() - 0.03
        keys, mouse = list(self._game.held), self._game.mouse_held
        self._game.let_go()
        self._tell("paused")
        while not self._game.in_front():
            if self._should_stop():
                raise Stopped
            if not self._game.find():
                raise GameClosed
            time.sleep(0.05)
        self._tell("resumed")
        time.sleep(0.3)  # give the click that brought Roblox back time to finish
        for key in keys:
            self._game.key_down(key)
        if mouse:
            self._game.mouse_down()
        self._paused += time.perf_counter() - started
