"""The tab Equipment in Character: the buffs that stay and your vouchers, what you wear, your badges, and next to those your Character
Stats. A click on something that you wear shows what it gives, in place of the stats.

All of it comes from your game, see "your badges" and what comes after that in the macro. Only what a badge gives and needs is the same for
everybody, and that is in gear.json. The pictures are in pictures/equipment, pictures/badges and pictures/buffs, with the name that the
game gives it. Without one it shows the first letters of that name.
"""
from __future__ import annotations

import math
from difflib import get_close_matches
from typing import NamedTuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QWidget

from . import theme
from .beequips import Pictures
from .cards import BEHIND, Card, blend, draw_menu, fill_box, written
from .draw import grayed, lines_of, picture, put_picture, write
from .facts import gear_names, stickers
from .gear import RANKS, Badge, Gear, Item, Stat, sections
from .grid import Grid, Group, Page
from .shelf import Shelf, show
from .theme import BOX, INK
from .widgets import wide_of

AMULET, WORN = ("#C9CBCD", "#2F3031"), ("#FF9000", "#68481D")  # the ring around what you wear, and what is behind it
EDGE, RING, INSIDE = "#363636", 0.89, 0.725  # around that ring, and where the ring starts and ends
VOUCHER = "#2F6E32"  # behind a voucher, like in the game
RANK = "#FED091", "#E2A06A", "#DFDFDF", "#FAC200", "#5DFAF0", "#64DD51"  # behind a badge, from Junior to Grandmaster
LIME, TO_GO = "#6EFF60", "#F46C55"  # how far you are with it, and the rest


class Buff(NamedTuple):
    """A buff that stays, or a voucher."""

    name: str
    gives: str  # "Convert Rate". You don't see that, but you can search for it
    amount: str = ""  # "x31", and nothing when you don't have it yet. A voucher has it in its name
    voucher: bool = False

    @classmethod
    def of(cls, name: str, many: int) -> Buff:
        return cls(name, gear_names().buffs[name], f"x{many:,}" if many else "")

    @classmethod
    def ticket(cls, one: Item) -> Buff:
        return cls(one.name, " ".join(one.gives), voucher=True)

    @property
    def have(self) -> bool:
        return self.voucher or bool(self.amount)

    def picture(self) -> QPixmap | None:
        """The vouchers are in the Sticker Book too."""
        if self.voucher:
            close = get_close_matches(self.name, [one.name for one in stickers() if one.kind == "Voucher"], 1, 0.5)
            return picture("stickers", close[0]) if close else None
        return (picture if self.have else grayed)("buffs", self.name)


def round_icon(one: Item) -> QPixmap | None:
    """The one that something that you wear has in the game. Some amulets have the same one in every tier."""
    kind = next((name for name in gear_names().amulets if one.name.endswith(name)), one.name)
    return picture("equipment", one.name) or picture("equipment", kind)


def _initials(name: str) -> str:
    return "".join(word[0] for word in name.removesuffix(" Amulet").split())[:3].upper()


def _round(middle: QPointF, size: float) -> QRectF:
    return QRectF(middle.x() - size / 2, middle.y() - size / 2, size, size)


def _disc(p: QPainter, middle: QPointF, size: float, colour: str) -> None:
    fill_box(p, _round(middle, size), colour, size / 2)


def _put_in(p: QPainter, shape: QRectF, corners: float, found: QPixmap, size: float) -> None:
    """Draws a picture in the middle of a box with round corners, and nothing of it outside of that."""
    inside = QPainterPath()
    inside.addRoundedRect(shape, corners, corners)
    p.save()
    p.setClipPath(inside, Qt.ClipOperation.IntersectClip)
    put_picture(p, found, shape.center(), size)
    p.restore()


def draw_ring(p: QPainter, one: Item, middle: QPointF, size: float) -> None:
    """The round icon of something that you wear, like next to the hotbar. Such a picture has a ring of its own, but that isn't sharp when
    it's big. So only what is inside of that comes from the picture."""
    ring, behind = AMULET if one.name.endswith("Amulet") else WORN
    for part, colour in ((1, EDGE), (RING, ring), (INSIDE, behind)):
        _disc(p, middle, size * part, colour)
    if found := round_icon(one):
        _put_in(p, _round(middle, size * INSIDE), size * INSIDE / 2, found, size)
    else:
        write(p, _initials(one.name), middle.x(), middle.y(), size * 0.32, "white", room=size * 0.62)


# ---------------------------------------------------------- at the left


class Things:
    """How all of that looks. What you wear are small pictures, and the rest are cards with everything on them."""

    WIDE, GAP = 232, 8
    BUFF, BADGE = 70, 92  # how high those are

    @classmethod
    def narrow(cls, one: Buff | Item | Badge, wide: float) -> float:
        return Pictures.WIDE if isinstance(one, Item) else wide

    @classmethod
    def height(cls, one: Buff | Item | Badge, wide: float) -> float:
        return Pictures.height(one, wide) if isinstance(one, Item) else cls.BUFF if isinstance(one, Buff) else cls.BADGE

    @classmethod
    def size(cls, one: Buff | Item | Badge, wide: float) -> tuple[float, float]:
        return wide, cls.height(one, wide)

    @staticmethod
    def parts(one: Buff | Item | Badge, wide: float, high: float) -> list[tuple[str, QRectF]]:
        """Only what you wear can be clicked."""
        return [("open", QRectF(0, 0, wide, high))] if isinstance(one, Item) else []

    @classmethod
    def draw(cls, p: QPainter, one: Buff | Item | Badge, wide: float, high: float, over: str) -> None:
        if isinstance(one, Item):
            view = Pictures.draw_card(p, one.name, wide, high, bool(over))
            draw_ring(p, one, view.center(), view.height() * 0.92)
        elif isinstance(one, Buff):
            cls._draw_buff(p, one, wide, high)
        else:
            cls._draw_badge(p, one, wide, high)

    @staticmethod
    def _draw_buff(p: QPainter, one: Buff, wide: float, high: float) -> None:
        if not one.have:
            p.setOpacity(0.5)
        fill_box(p, QRectF(0, 0, wide, high), theme.CARD, 7)
        square = QRectF(5, 5, high - 10, high - 10)
        if one.voucher:
            fill_box(p, square, VOUCHER, 5)
        if found := one.picture():
            _put_in(p, square, 5, found, square.width() * (0.88 if one.voucher else 1))
        else:
            write(p, _initials(one.name), square.center().x(), square.center().y(), 20, "white", room=square.width() - 8)
        left, room = square.right() + 10, wide - square.right() - 20
        write(p, one.name, left, high / 2 if one.voucher else 18, 17.5, INK, side="left", room=room)
        if one.amount:
            write(p, one.amount, left, high - 23, 27, "white", "bold", "left", edge=INK, thick=4)
        elif not one.have:
            write(p, "Not unlocked yet", left, high - 22, 14.5, theme.SOFT, side="left", room=room)

    @staticmethod
    def _draw_badge(p: QPainter, one: Badge, wide: float, high: float) -> None:
        fill_box(p, QRectF(0, 0, wide, high), theme.CARD, 7)
        square = QRectF(5, 5, 62, high - 10)
        fill_box(p, square, RANK[one.rank], 5)
        middle = square.center()
        if not put_picture(p, picture("badges", f"{one.name} {RANKS[max(1, one.rank)]}"), middle, 56):
            _disc(p, middle, 50, "#40000000")
            _disc(p, middle, 44, "#FFFFFF")
            write(p, _initials(one.name), middle.x(), middle.y(), 20, INK, room=36)
        left, right = square.right() + 9, wide - 8
        tag = wide_of(RANKS[one.rank], 13.5) + 12
        fill_box(p, QRectF(right - tag, 7, tag, 20), RANK[one.rank], 4)
        write(p, RANKS[one.rank], right - tag / 2, 17.5, 13.5, INK)
        write(p, one.name, left, 17.5, 18, INK, side="left", room=right - tag - 6 - left)
        amount = wide_of(one.amount, 15.5, "bold") + 10 if one.amount else 0
        write(p, one.gives, left, 42, 14.5, theme.SOFT, side="left", room=right - left - amount - 4)
        if one.amount:
            fill_box(p, QRectF(right - amount, 32, amount, 20), LIME, 4)
            write(p, one.amount, right - amount / 2, 42, 15.5, INK, "bold")
        bar = QRectF(left, high - 32, right - left, 24)
        fill_box(p, bar, LIME if one.done else TO_GO, 4)
        if not one.done and one.part:
            p.save()
            p.setClipRect(QRectF(bar.left(), bar.top(), bar.width() * one.part, bar.height()), Qt.ClipOperation.IntersectClip)
            fill_box(p, bar, LIME, 4)
            p.restore()
        write(p, one.goal, bar.center().x(), bar.center().y() + 0.5, 13.5, INK, room=bar.width() - 10)


# ---------------------------------------------------------- at the right


class StatRows:
    """Your Character Stats, like in the game."""

    WIDE, GAP, HIGH = 200, 3, 27

    @classmethod
    def height(cls, _, wide: float) -> float:
        return cls.HIGH

    @classmethod
    def size(cls, _, wide: float) -> tuple[float, float]:
        return wide, cls.HIGH

    @staticmethod
    def draw(p: QPainter, one: Stat, wide: float, high: float, over: str) -> None:
        fill_box(p, QRectF(0, 0, wide, high), theme.CARD, 4)
        value = wide_of(one.value, 17, "bold")
        write(p, one.name, 9, high / 2, 15.5, INK, side="left", room=wide - 28 - value)
        write(p, one.value, wide - 9, high / 2, 17, INK, "bold", "right", room=wide / 2)


class StatGrid(Grid):
    """That is a long list, so the names above them are smaller than in other lists."""

    BETWEEN, BAR, BELOW = 14, 28, 5


class ItemCard(Card):
    """What something that you wear gives. It looks like the card of a beequip."""

    WIDE, VIEW, LINE = 461, 130, 37  # how wide it is, how high its picture is, and a line below that

    def _lines(self) -> list[list[str]]:
        """Every line of it, and a long one on more than one."""
        return [lines_of(text, written(text)[2] * 0.93, 374) for text in self.values["Item"].gives]

    def room(self, most: float = math.inf) -> tuple[float, float]:
        rows = self._lines()
        high = sum(self.LINE + 6 + 25 * (len(lines) - 1) for lines in rows)
        return self.WIDE, 86 + self.VIEW + 24 + (high + 20 if rows else 0) + 23

    def draw(self, p: QPainter) -> None:
        one: Item = self.values["Item"]
        wide, high = self.room()
        draw_menu(p, wide, high, one.name)
        self.cross(p, 400)
        fill_box(p, QRectF(20, 86, wide - 40, high - 86 - 21), BOX, 18)
        view = QRectF(33, 99, wide - 66, self.VIEW)
        fill_box(p, view, blend(view, *BEHIND, down=True), 10)
        draw_ring(p, one, view.center(), 112)
        y = view.bottom() + 14
        for text, lines in zip(one.gives, self._lines()):
            colour, edge, size, _, _ = written(text)
            box = QRectF(35, y, 391, self.LINE + 25 * (len(lines) - 1))
            fill_box(p, box, "#96A5AD", 7)
            for i, line in enumerate(lines):
                write(p, line, 46, box.center().y() + 25 * (i - (len(lines) - 1) / 2), size * 0.93, colour, "bold", "left", room=374, edge=edge, thick=3)
            y = box.bottom() + 6


# ---------------------------------------------------------- the page


class _Inside(QWidget):
    """What you have at the left, with a scroll bar next to it. At the right are your stats, or the card of what you clicked."""

    def __init__(self) -> None:
        super().__init__()
        self.grid, self.stats, self.card = Grid(Things, choosing=True), StatGrid(StatRows), ItemCard(None)
        self.grid.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)  # it's also the line between the two
        for one in (self.grid, self.stats, self.card):
            one.setParent(self)

    def open(self, one: Item | None) -> None:
        self.grid.choose(one)
        if one:
            self.card.put({"Item": one})
            self._arrange()
        show(self.card, one is not None, self)
        self.stats.setVisible(one is None)
        self.update()

    def _title(self) -> QRectF:
        """The bar above your stats, as high as the one next to it."""
        return QRectF(self.width() - Shelf.CARD, Grid.EDGE, Shelf.CARD, Grid.BAR)

    def resizeEvent(self, _) -> None:
        left, top = self.width() - Shelf.CARD, round(self._title().bottom()) + 8
        self.grid.setGeometry(0, 0, left - Shelf.ROOM, self.height())
        self.stats.setGeometry(left, top, Shelf.CARD, self.height() - top)
        self._arrange()

    def _arrange(self) -> None:
        if self.grid.chosen:
            wide, high = self.card.room()
            self.card.fit(min(Shelf.CARD / wide, (self.height() - 1) / high), self.width() - Shelf.CARD, 0)

    def paintEvent(self, _) -> None:
        if not self.grid.chosen:
            p, title = QPainter(self), self._title()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            fill_box(p, title, theme.YELLOW, 6)
            write(p, "Character Stats", title.center().x(), title.center().y() + 1, 21, INK)


class Equipment(Page):
    NOTHING = "Press Inspect hive to see your equipment here."

    def __init__(self, fill: str) -> None:
        self._inside = _Inside()
        super().__init__("Search your equipment", self._inside.grid, fill, self._inside)
        self._gear = Gear()
        self.stats, self.card = self._inside.stats, self._inside.card
        self.grid.pressed.connect(lambda one, _: self.open(one))
        self.card.clicked.connect(lambda part: self.open(None))

    def put(self, gear: Gear) -> None:
        """What Inspect hive found the last time."""
        if gear != self._gear:
            self._gear = gear
            self.renew()

    def open(self, one: Item | None) -> None:
        self._inside.open(one)

    def close_one(self) -> None:
        self.open(None)

    @property
    def _all(self) -> dict[str, list]:
        """Everything at the left. A buff that you don't have yet is there too, but of the rest nobody knows that."""
        if self._gear == Gear():
            return {}
        gear, have = self._gear, self._gear.buffs or {}
        buffs = [Buff.of(name, have.get(name, 0)) for name in gear_names().buffs]
        found = {"Permanent Buffs": buffs + [Buff.ticket(one) for one in gear.vouchers or ()], "Items": gear.items, "Badges": gear.badges}
        return {name: list(all_) for name, all_ in found.items() if all_}

    @staticmethod
    def _about(one: Buff | Item | Badge) -> str:
        """All that you can find it by."""
        if isinstance(one, Item):
            return " ".join([one.name, *one.gives])
        return " ".join([one.name, one.gives, *([RANKS[one.rank]] if isinstance(one, Badge) else [])])

    def groups(self, words: list[str]) -> list[Group]:
        fits = lambda text: all(word in text.lower() for word in words)
        return [Group([one for one in all_ if fits(f"{name} {self._about(one)}")], name) for name, all_ in self._all.items()]

    def refresh(self) -> None:
        words = self.search.entry.text().lower().split()
        found = {name: [one for one in all_ if all(word in f"{name} {one.name}".lower() for word in words)] for name, all_ in sections(self._gear.stats or ()).items()}
        self.stats.put([Group(all_, name) for name, all_ in found.items() if all_], "Nothing found." if words else "Your stats come here.")
        super().refresh()
        self.open(self.grid.chosen if self.grid.chosen in self.grid.items else None)

    def prepare(self) -> None:
        if self._old:
            super().prepare()
            self.stats.forget()
