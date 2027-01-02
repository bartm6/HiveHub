"""How the Market looks. At the left is everything that exists, just like in the tab Collectables. At the right are the listings
of what you clicked there: for every one a row with what it is, what is on it, its price and who that is. There are two kinds of
them, in two tabs: what people want to sell, and what they want to buy. Your own listings are on a page of their own, with the same
two tabs.

A beequip that you click becomes a card at the left. On that you choose what it needs to have, and then you only see those.
"""
from __future__ import annotations

import time
from typing import NamedTuple

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from . import icons, theme
from .beequips import Pictures, by_event
from .cards import BEHIND, blend, draw_button, draw_mark, fill_box, written
from .draw import picture, put_picture, write
from .facts import BEEQUIPS, Beequip, Sticker, stickers
from .grid import Grid, Group
from .market import TESTING, About, Listed, Offer, Stall, draw_potential, draw_thing, draw_who, lasting, moment, name_wide, potential_wide
from .mine import Yours
from .prices import PriceGraph
from .sheet import Sheet, Turn
from .shelf import Covered, Inside
from .stickers import GROUPS, Icon, put_icon
from .stickers import Pictures as StickerPictures
from .widgets import Button, Choices, wide_of
from .wish import FindCard

OUT = {  # why a listing of yours isn't in the Market now, see worker/rules.js
    "no": "You said no to your price", "late": "You didn't answer in time", "missed": "You didn't click Join in time", "failed": "You didn't trade in time",
    "stopped": "The trade was stopped", "gone": "You unlisted it before", "month": "Nobody wanted it for a month", "silent": "You didn't answer for 3 days",
    "lock": "You had 5 warnings", "unlisted": "You unlisted it just now",
}  # fmt: skip
NOT_WRONG = "month", "silent", "lock", "unlisted"  # with those, no trade went wrong


class Row(NamedTuple):
    """A listing, with everything that changes how it looks."""

    offer: Offer
    ago: str = ""  # how long it's there
    own: bool = False
    trade: str = ""  # the stage of your trade when you answered it, see trades.py
    lacks: tuple[int, ...] = ()  # the parts of the price that you don't have. Or something, when you don't have what they want
    out: tuple[str, str] | None = None  # two lines about when it's in the Market again and why it isn't now. Only for one of your own
    again: bool = False  # you can list it again
    locked: bool = False  # you just set its price, so you can't change that yet


class Rows:
    """How a listing looks: at the left the same picture as everywhere else, then what is on it, and at the right its price and
    who it is of. One of a sticker is the same, but without the part in the middle."""

    WIDE, GAP = 520, 8
    ROOM, TILE, BETWEEN = 8, 100, 12  # around everything in a row, how big the picture with the name is, and what is next to that
    PRICE, SMALL, WHO, BONUS, BUTTON = 28, 19, 50, 27, 36  # how high is a part of the price, a bonus in it, who it is of, a bonus and a button
    TITLE, EDGE = 24, 6  # how high the word "Price:" is, and the room around the price in its dark box
    LEAST, MOST = 186, 280  # how wide the part with the price is on a beequip
    PART, SPACE = 221, 62  # on a sticker it's as wide as this. What is left is between the picture and the price, but not more than that
    MIXED = False  # with stickers and beequips in the same list, the price is at the same place on both of them
    WAXES, WAX, APART = 5, 34, 6  # so many waxes can be used on a beequip, how big the place for one is, and the room between those

    SELL = (("sell", "Sell yours", "green"),)
    NOTHING = (("", "You don't have it", "green"),)
    ASKED = (("", "Waiting for a yes", "light"), ("stop", "Stop", "red"))
    AGREED = (("", "Said yes", "light"), ("stop", "Stop", "red"))
    JOIN = (("join", "Join", "green"), ("stop", "Stop", "red"))
    JOINED = (("", "Waiting to join", "light"), ("stop", "Stop", "red"))
    HOLD = (("join", "Try again", "green"), ("stop", "Stop", "red"))
    MEET = (("go", "Go to the server", "green"), ("stop", "Stop", "red"))
    TOLD = (("", "You said it's done", "light"),)
    CHECK = (("", "They say it's done", "light"),)  # and the message asks whether that is right
    CHANGE, LOCKED = ("change", "Change", "light"), ("locked", "Change", "light")
    AGAIN = (("again", "List again", "green"),)
    TRY = (("offer", "Test an offer", "light"), ("try", "Test Buy", "light"))  # with yourself
    TRY_SELLING = (("try", "Test Sell yours", "light"),)

    # ---------------------------------------------------------- where everything is

    @classmethod
    def buttons(cls, row: Row) -> list[tuple]:
        """From top to bottom, and of every one what it does, what is on it and how it looks. One that doesn't do anything can't
        be clicked."""
        before = {"asked": cls.ASKED, "apart": cls.AGREED, "join": cls.JOIN, "joined": cls.JOINED, "hold": cls.HOLD}
        trade = {**before, "meeting": cls.MEET, "told": cls.TOLD, "check": cls.CHECK}.get(row.trade)
        own = cls.LOCKED if row.locked else cls.CHANGE, ("out", "Remove" if row.out else "Unlist", "red")
        if row.out:
            return [cls.AGAIN, own] if row.again else [own]
        if row.own:
            return [own, *([trade or (cls.TRY_SELLING if row.offer.buying else cls.TRY)] if TESTING else [])]
        if row.offer.buying:
            return [trade or (cls.NOTHING if row.lacks else cls.SELL)]
        return [trade or (("offer", "Make an offer", "light"), ("" if row.lacks else "buy", "Buy", "green"))]

    @classmethod
    def _price_high(cls, row: Row) -> float:
        return cls.TITLE + 2 * cls.EDGE + sum(cls.PRICE + cls.SMALL * len(part.bonuses) for part in row.offer.price)

    @classmethod
    def _right_high(cls, row: Row) -> float:
        return cls._price_high(row) + cls.WHO + len(cls.buttons(row)) * (cls.BUTTON + 6) - 6

    @classmethod
    def height(cls, row: Row, wide: float) -> float:
        offer = row.offer
        middle = len(offer.all_bonuses) * cls.BONUS - 3 + 24 * offer.buying
        if offer.beequip and not offer.buying:
            middle += 10 + cls._wax(cls._middle(row, wide).width())
        return 2 * cls.ROOM + max(cls.TILE, middle, cls._right_high(row))

    @classmethod
    def _wax(cls, wide: float) -> float:
        """How big the place for a wax is. All of them fit next to each other."""
        return min(cls.WAX, (wide - cls.APART * (cls.WAXES - 1)) / cls.WAXES)

    @classmethod
    def size(cls, row: Row, wide: float) -> tuple[float, float]:
        return wide, cls.height(row, wide)

    @classmethod
    def narrow(cls, row: Row, wide: float) -> float:
        """A sticker has no bonuses and waxes, so that part is cut out."""
        return wide if row.offer.beequip else 2 * cls.ROOM + cls.TILE + cls.BETWEEN + cls.LEAST

    @classmethod
    def _right(cls, row: Row, wide: float) -> QRectF:
        """Where the price starts, and how wide that part is. A sticker has nothing else next to its picture."""
        room = wide - 2 * cls.ROOM - cls.TILE - cls.BETWEEN
        part = max(cls.LEAST, min(cls.MOST, room * 0.45)) if row.offer.beequip or cls.MIXED else min(room, max(cls.PART, room - cls.SPACE))
        return QRectF(wide - cls.ROOM - part, cls.ROOM, part, 0)

    @classmethod
    def _middle(cls, row: Row, wide: float) -> QRectF:
        """Where what is on a beequip starts, and how wide that part is."""
        left = cls.ROOM + cls.TILE + cls.BETWEEN
        return QRectF(left, cls.ROOM, cls._right(row, wide).left() - cls.BETWEEN - left, 0)

    @classmethod
    def _places(cls, row: Row, wide: float, high: float) -> list[tuple[str, str, str, QRectF]]:
        """The buttons are at the bottom right."""
        found, right, rows = [], cls._right(row, wide), cls.buttons(row)
        y = high - cls.ROOM - len(rows) * (cls.BUTTON + 6) + 6
        for one in rows:
            shares, x = [wide_of(text, 16) + 26 for _, text, _ in one], right.left()
            for (part, text, look), share in zip(one, shares):
                each = (right.width() - 6 * (len(one) - 1)) * share / sum(shares)
                found.append((part, text, look, QRectF(x, y, each, cls.BUTTON)))
                x += each + 6
            y += cls.BUTTON + 6
        return found

    @classmethod
    def parts(cls, row: Row, wide: float, high: float) -> list[tuple[str, QRectF]]:
        """What you can click: the buttons, and the name of somebody else."""
        right, offer = cls._right(row, wide), row.offer
        name = QRectF(right.left(), right.top() + cls._price_high(row) + 5, name_wide(offer.name, offer.rep, 17.5, right.width()) + 4, 24)
        return [(part, box) for part, _, _, box in cls._places(row, wide, high) if part] + [("profile", name)] * (not row.own)

    # ---------------------------------------------------------- drawing

    @classmethod
    def draw(cls, p: QPainter, row: Row, wide: float, high: float, over: str) -> None:
        offer, right = row.offer, cls._right(row, wide)
        fill_box(p, QRectF(0, 0, wide, high), "#5F6E79", 9)
        p.save()
        p.translate(cls.ROOM, cls.ROOM)
        (cls._draw_beequip if offer.beequip else cls._draw_sticker)(p, offer)
        p.restore()
        if offer.beequip:
            cls._draw_bonuses(p, offer, cls._middle(row, wide))
        cls._draw_right(p, row, right, over)
        for part, text, look, box in cls._places(row, wide, high):
            works = part not in ("", "locked")
            draw_button(p, box, text, 16, look, works and part == over.rstrip("!"), works, works and over == f"{part}!")
            if part == "locked":
                cls._draw_lock(p, box.center() - QPointF(0, 2))

    @staticmethod
    def _draw_lock(p: QPainter, middle: QPointF) -> None:
        """On top of a button that doesn't work for a while. A click on it says for how long."""
        box = QRectF(middle - QPointF(13, 13), middle + QPointF(13, 13))
        icons.paint(p, "lock", box, "#EEF5F5", 6)
        icons.paint(p, "lock", box, theme.INK, 2.4)

    @classmethod
    def _draw_beequip(cls, p: QPainter, offer: Offer) -> None:
        """With its potential in the corner, because no two of them are the same."""
        side = cls.TILE
        Pictures.draw(p, offer.beequip, side, side, "")
        draw_potential(p, side - 7 - potential_wide(offer.potential, offer.buying), side - Pictures.NAME - 12, offer.potential, offer.buying)

    @classmethod
    def _draw_sticker(cls, p: QPainter, offer: Offer) -> None:
        """It looks the same as a beequip."""
        view = Pictures.draw_card(p, offer.item, cls.TILE, cls.TILE)
        put_icon(p, "stickers", offer.item, view.center(), view.height() * 0.96)
        if offer.amount > 1:
            write(p, f"x{offer.amount}", view.right() - 4, view.bottom() - 11, 17, "white", "bold", "right", edge=theme.INK, thick=3.4)

    @classmethod
    def _draw_bonuses(cls, p: QPainter, offer: Offer, box: QRectF) -> None:
        """What is on it, or what it needs to have."""
        y, light = box.top(), dict(side="left", room=box.width(), edge=theme.INK, thick=2.6)
        if offer.buying:
            write(p, "It needs at least:" if offer.about else "Any one is fine:", box.left() + 2, y + 10, 16, "white", **light)
            y += 24
        for text in offer.all_bonuses:
            colour, edge, *_ = written(text)
            strip = QRectF(box.left(), y, box.width(), cls.BONUS - 3)
            fill_box(p, strip, "#7C8B96", 5)
            write(p, text, strip.left() + 9, strip.center().y(), 17, colour, "bold", "left", room=strip.width() - 16, edge=edge, thick=2.6)
            y += cls.BONUS
        if not offer.buying:
            cls._draw_waxes(p, offer.waxes, box.left(), y - 3 + 10, cls._wax(box.width()))

    @classmethod
    def _draw_waxes(cls, p: QPainter, waxes: tuple[str, ...], left: float, top: float, size: float) -> None:
        """In the same way as on the card of a beequip. The places that aren't used are empty."""
        for i in range(cls.WAXES):
            place = QRectF(left + (size + cls.APART) * i, top, size, size)
            fill_box(p, place, blend(place, *BEHIND, down=True), size * 0.17)
            if i < len(waxes):
                kind, _, failed = waxes[i].partition(", ")
                put_picture(p, picture("rewards", kind), place.center() - QPointF(size * 0.03, 0), size * 0.86)
                draw_mark(p, place.center() + QPointF(size * 0.29, size * 0.2), size * 0.36, not failed)

    @classmethod
    def _least(cls, row: Row) -> bool:
        """Whether a beequip in the price can have more stars than it says. When somebody wants to buy it, it's the one that they give."""
        return not row.offer.buying

    @classmethod
    def _draw_price(cls, p: QPainter, row: Row, right: QRectF) -> float:
        """In a dark box. What you don't have of it is red, like in the shops of the game. Gives where it ends."""
        write(p, "Price:", right.left() + 1, right.top() + 10, 18, "white", side="left", edge=theme.INK, thick=3)
        box = QRectF(right.left(), right.top() + cls.TITLE, right.width(), cls._price_high(row) - cls.TITLE)
        fill_box(p, box, QColor(20, 28, 36, 120), 7)
        left, wide, y = box.left() + 8, box.width() - 16, box.top() + cls.EDGE
        lacks, least = () if row.offer.buying else row.lacks, cls._least(row)
        for i, part in enumerate(row.offer.price):
            middle, label = y + cls.PRICE / 2, potential_wide(part.potential, least)
            draw_thing(p, part.name, QPointF(left + 14, middle), 28)
            room = wide - 36 - (label + 7) * bool(label)
            write(p, part.words, left + 34, middle, 18, "#FFA79C" if i in lacks else "white", "bold", "left", room, theme.INK, 3)
            draw_potential(p, left + 41 + min(room, wide_of(part.words, 18, "bold")), middle, part.potential, least)
            y += cls.PRICE
            for text in part.bonuses:
                colour, edge, *_ = written(text)
                write(p, text, left + 34, y + 7, 14.5, colour, "bold", "left", wide - 36, edge, 2.4)
                y += cls.SMALL
        return box.bottom()

    @classmethod
    def _draw_right(cls, p: QPainter, row: Row, right: QRectF, over: str) -> None:
        """The price, and below that who it is of. Of your own one that is out, it says that there."""
        offer, y = row.offer, cls._draw_price(p, row, right) + 17
        if row.out:
            write(p, row.out[0], right.left() + 1, y, 17.5, "#FFE280", side="left", room=right.width() - 1, edge=theme.INK, thick=3)
            write(p, row.out[1], right.left() + 1, y + 20, 13.5, "#E3E9ED", side="left", room=right.width())
            return
        colours = "#FFF3B0" if over.startswith("profile") else "white", "#FFE280"
        draw_who(p, right.left() + 1, y, offer, 17.5, right.width() - 1, "You" * row.own, colours, edge=theme.INK, thick=3)
        username = "" if row.own or offer.username.lower() == offer.name.lower() else f"@{offer.username} \u2022 "
        write(p, username + row.ago, right.left() + 1, y + 20, 13.5, "#E3E9ED", side="left", room=right.width())


class StickerRows(Rows):
    """Nothing but stickers. Next to the page with the beequips, where the price is wider than in your listings."""

    PART = Rows.MOST


class Own(NamedTuple):
    """One of your own beequips, to choose from."""

    offer: Offer  # as if it was in the Market already
    one: Yours

    @classmethod
    def of(cls, one: Yours) -> Own:
        return cls(Offer(0, one.name, one.sold, 1, 0, (), "", "", ""), one)


class OwnRows(Rows):
    """How those look: with who wears it, or where it is, in place of the price."""

    @classmethod
    def buttons(cls, _) -> list[tuple]:
        return [(("this", "This one", "green"),)]

    @classmethod
    def _right_high(cls, _) -> float:
        return cls.TILE

    @classmethod
    def parts(cls, row: Own, wide: float, high: float) -> list[tuple[str, QRectF]]:
        return [(part, box) for part, _, _, box in cls._places(row, wide, high)]

    @classmethod
    def _draw_right(cls, p: QPainter, row: Own, right: QRectF, over: str) -> None:
        left = right.left() + (44 if row.one.bee else 1)
        if row.one.bee:
            put_picture(p, picture("faces", row.one.bee), QPointF(right.left() + 18, right.top() + 20), 34)
        write(p, row.one.where, left, right.top() + 20.5, 17.5, "white", side="left", room=right.right() - left - 2, edge=theme.INK, thick=3)

    @classmethod
    def with_words(cls, all_: list[Yours], words: list[str]) -> list[Own]:
        """The ones where you find these words."""
        found = map(Own.of, all_)
        return [one for one in found if all(word in f"{one.offer.words}\n{one.one.where}".lower() for word in words)]


# ---------------------------------------------------------- the pages


class Listings(QWidget):
    """The rows, with above them the tabs for what people want to sell and to buy, and the button to add your own. Of one item there is
    also a graph of what it sold for."""

    KINDS = "Want to sell", "Want to buy"
    HEAD, TABS = 48, 330  # how high the part above the rows is, and how wide the tabs are when there is room
    GRAPH = 0.27, 118, 200  # how high the graph is, as a part of all this, and at least and at most

    def __init__(self, rows: type[Rows]) -> None:
        super().__init__()
        self.kinds, self.grid = Choices(list(self.KINDS), 18, 36), Grid(rows, choosing=True)
        self.add, self.graph = Button("New offer", "green", "plus"), PriceGraph()
        for one in (self.kinds, self.add, self.graph, self.grid):
            one.setParent(self)
        self.kinds.move(Grid.EDGE, 0)
        self.graph.hide()

    @property
    def buying(self) -> bool:
        """Whether the tab with what people want to buy is open."""
        return self.kinds.now == 1

    def put(self, groups: list[Group], words: str) -> None:
        """`words` is what it says without any row."""
        self.grid.put(groups, words)
        self.grid.forget()

    def show_graph(self, shown: bool) -> None:
        if shown == self.graph.isHidden():
            self.graph.setVisible(shown)
            self.resizeEvent(None)

    def resizeEvent(self, _) -> None:
        size, right, top = self.add.sizeHint(), self.width() - Grid.EDGE - self.grid.verticalScrollBar().sizeHint().width(), self.HEAD
        self.add.setGeometry(right - size.width(), 0, size.width(), 40)
        self.kinds.setFixedWidth(min(self.TABS, right - size.width() - Grid.EDGE - 10))
        if not self.graph.isHidden():
            part, least, most = self.GRAPH
            self.graph.setGeometry(Grid.EDGE, top, right - Grid.EDGE, round(min(most, max(least, self.height() * part))))
            top += self.graph.height() + 10
        self.grid.setGeometry(0, top, self.width(), self.height() - top)


class _Stand(Inside):
    """Everything that exists at the left, and the listings next to that. The scroll bar between them is always there. When there is
    a card, that can take the place of what is at the left."""

    LEFT, ROOM = 448, 16  # with this there are as many icons next to each other as that has room for, and they stay as big
    RIGHT = 504  # so wide the listings are at least, also in a small window

    def __init__(self, goods: Grid, listings: Listings, card: FindCard | None = None) -> None:
        super().__init__()
        self._goods, self._listings, self._sheet, self._turn = goods, listings, card and Sheet(card), Turn(self)
        self._opened = False  # whether the card is there now
        goods.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        for one in (goods, listings, self._sheet):
            if one:
                one.setParent(self)
        self.show_rest()

    def open(self, opened: bool, number: int) -> None:
        """Show the card, or everything again. `number` is which icon it belongs to, or -1 when that isn't there now."""
        goods, sheet, seen = self._goods, self._sheet, self.isVisible() and not self.cover and opened != self._opened
        place = pictures = None
        if seen and opened:
            place, pictures = goods.seen(number), goods.viewport().grab()
        if opened:
            sheet.to_top()
            self.arrange()
        card = sheet.card.grab() if seen else None
        self._opened = opened
        self.show_rest()
        if seen:
            if not opened:
                place, pictures = goods.seen(number), goods.viewport().grab()
            self._turn.setGeometry(goods.viewport().geometry())
            self._turn.start(pictures, place, card, QRectF(sheet.card.geometry()), opened)
            for grid in (goods, self._listings.grid):
                grid.rest(2 * Turn.OPENS)

    def arrange(self) -> None:
        """Something on the card changed."""
        self._sheet.arrange()

    def show_rest(self) -> None:
        there = self.cover is None
        self._show(self._goods, there and not self._opened)
        self._show(self._listings, there)
        if self._sheet:
            self._show(self._sheet, there and self._opened)
        if not there:
            self._turn.stop()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        left = round(min(self.LEFT, self.width() * 0.4, self.width() - self.ROOM - self.RIGHT))
        for one in (self._goods, self._sheet):
            if one:
                one.setGeometry(0, 0, left, self.height())
        self._listings.setGeometry(left + self.ROOM, 0, self.width() - left - self.ROOM, self.height())
        self._turn.stop()


class Goods(Covered):
    """A page of the Market, with everything that people want to sell and to buy: the stickers, or the beequips."""

    asked = Signal(str, object)  # you clicked this on a listing
    added = Signal(object, bool)  # you want to add your own: of what you clicked at the left, and whether you want to buy it
    looked = Signal(str)  # you see the listings of this item, so there has to be a graph of it

    KIND, ROWS, PICTURES = "", Rows, None  # what it is, and how the listings and the small pictures look

    def __init__(self, stall: Stall, fill: str, card: FindCard | None = None) -> None:
        self.stall, self.listings = stall, Listings(self.ROWS)
        goods = Grid(self.PICTURES, choosing=True)
        self.stand = _Stand(goods, self.listings, card)
        super().__init__(f"Search a {self.KIND} or player", goods, fill, self.stand)
        self.grid.picked.connect(lambda one: one == self.grid.chosen or self.open(one))  # it stays open until you click another one
        self.listings.kinds.changed.connect(lambda _: self._fill())
        self.listings.grid.pressed.connect(lambda row, part: self.asked.emit(part, row.offer))
        self.listings.add.clicked.connect(lambda: self.added.emit(self.chosen, self.listings.buying))

    @property
    def chosen(self) -> Beequip | Sticker | None:
        return self.grid.chosen

    def open(self, one) -> None:
        """Show the listings of this, or nothing."""
        self.grid.choose(one)
        self._fill()
        self.listings.show_graph(one is not None)
        if one:
            self.looked.emit(self.chosen.name)

    def show_yours(self, item: str, buying: bool) -> None:
        """You just put this in the Market, so open it. On this page there can also be something else than what it's about."""
        self.search.entry.clear()  # with what you searched before, you may not see it
        one = next((one for one in self.grid.items if getattr(one, "sticker", one).name == item), None)
        if one:
            self.listings.kinds.go(int(buying))
            self.open(one)
            self.grid.reveal(one)

    def belongs(self, one: Offer) -> bool:
        """Whether this listing is something for this page."""
        raise NotImplementedError

    def good(self, one: Offer) -> bool:
        """Whether this listing of what you clicked has what you search for."""
        return True

    def _fill(self) -> None:
        """The listings of what you clicked, or else the ones with the words that you search. That can also be a player, and of what
        you clicked you only see theirs then."""
        words, one, buying = self.search.entry.text().lower().split(), self.chosen, self.listings.buying
        there = [offer for offer in self.stall.offers if offer.buying == buying and self.belongs(offer) and (not one or offer.item == one.name)]
        all_ = [offer for offer in there if not one or self.good(offer)]
        found = [offer for offer in all_ if words and all(word in offer.words for word in words)]
        rows = rows_of(self.stall, found or (all_ if one else []))
        if one:  # the best price first
            rows.sort(key=lambda row: (row.offer.signs, len(row.offer.wants)), reverse=buying)
            nothing = f"Nobody {'wants to buy' if buying else 'sells'} {'one like that' if there else one.name} now."
        else:
            nothing = f"Nothing found for \u201c{' '.join(words)}\u201d." if words else f"Click a {self.KIND} to see its listings."
        self.listings.put([Group(rows)], self.stall.words or nothing)

    def renew(self) -> None:
        bar = self.listings.grid.verticalScrollBar()
        far = bar.value()
        super().renew()
        bar.setValue(far)

    def refreshed(self) -> None:
        self.open(self.chosen if self.chosen in self.grid.items else None)

    def searched(self, words: list[str], one: Beequip | Sticker, *about: str) -> bool:
        """Whether you look for this. When you search a player, that is everything that they have a listing of."""
        fits = lambda *texts: all(word in "\n".join(texts).lower() for word in words)
        return fits(one.name, *about) or any(offer.item == one.name and fits(offer.name, offer.username) for offer in self.stall.offers)


class StickerGoods(Goods):
    KIND, ROWS, PICTURES = "sticker", StickerRows, StickerPictures

    @property
    def chosen(self) -> Sticker | None:
        return self.grid.chosen and self.grid.chosen.sticker

    def refreshed(self) -> None:
        self.open(self.grid.chosen if self.grid.chosen in self.grid.items else None)

    def belongs(self, one: Offer) -> bool:
        return one.sticker is not None

    def groups(self, words: list[str]) -> list[Group]:
        found = [Icon(one) for one in stickers() if self.searched(words, one, one.kind, one.event)]
        return [Group([one for one in found if one.sticker.kind == kind], name) for name, kind in GROUPS.items()]


class BeequipGoods(Goods):
    """What you click becomes a card, to choose how many stars and which bonuses it needs to have."""

    KIND, ROWS, PICTURES = "beequip", Rows, Pictures

    def __init__(self, stall: Stall, fill: str) -> None:
        self.card = FindCard(None)
        self._asks: dict[str, About] = {}  # what you chose for every beequip. That stays, so that you can go back and forth
        super().__init__(stall, fill, self.card)
        self.card.wanted.connect(self._ask)
        self.card.done.connect(lambda: self.open(None))

    def open(self, one: Beequip | None) -> None:
        before, number = self.chosen, lambda item: self.grid.items.index(item) if item in self.grid.items else -1
        if one and one != before:
            self.card.start(one.name, self._asks.get(one.name, ()))
            self.stand.open(True, number(one))
        super().open(one)
        if before and not one:
            self.stand.open(False, number(before))

    def _ask(self, about: About) -> None:
        """You want something else on it."""
        self._asks[self.chosen.name] = about
        self.card.start(self.chosen.name, about)
        self.stand.arrange()
        self._fill()

    def show_yours(self, item: str, buying: bool) -> None:
        if self.chosen and self.chosen.name == item:
            self._ask(())  # otherwise you may not see it
        self._asks.pop(item, None)
        super().show_yours(item, buying)

    def belongs(self, one: Offer) -> bool:
        return one.beequip is not None

    def good(self, one: Offer) -> bool:
        """What it needs to have is also there when somebody wants to buy it. So for both kinds this goes by what is on the listing."""
        asks = self._asks.get(one.item)
        return not asks or one.beequip.meets(dict(asks), {"Potential": one.potential, "Modifiers": one.all_bonuses})

    def groups(self, words: list[str]) -> list[Group]:
        return by_event([one for one in BEEQUIPS.values() if self.searched(words, one, *one.bees, one.needs)])


def _about_out(out: Listed) -> tuple[str, str]:
    """The third time that it goes wrong, it doesn't come back by itself."""
    times = 0 if out.why in NOT_WRONG else out.times if out.back else 3
    return f"Back in {lasting(out.back)}" if out.back else "Unlisted", OUT.get(out.why, "") + f" ({times} of 3)" * bool(times)


def rows_of(stall: Stall, offers: list[Offer]) -> list[Row]:
    yours, standing = {one.number for one in stall.yours}, stall.standing

    def row(one: Offer) -> Row:
        own, out = one.number in yours, standing.about(one.number)
        locked = own and stall.fixed(one) > 0
        if own and out:
            return Row(one, own=True, out=_about_out(out), again=not out.back and standing.locked < time.time(), locked=locked)
        return Row(one, stall.ago(one), own, getattr(stall.asking(one), "stage", ""), () if own else stall.lacking(one), locked=locked)

    return [row(one) for one in offers]


class _Only(Inside):
    """Nothing but the listings."""

    def __init__(self, listings: Listings) -> None:
        super().__init__()
        self._listings = listings
        listings.setParent(self)

    def show_rest(self) -> None:
        self._show(self._listings, self.cover is None)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._listings.setGeometry(self.rect())


class YourListings(Covered):
    """Your own listings: what you sell, or what you want to buy."""

    asked = Signal(str, object)  # you clicked this on a listing
    added = Signal(object, bool)  # you want to add another one, and whether that is something that you want to buy

    def __init__(self, stall: Stall, fill: str) -> None:
        self.stall, self.listings = stall, Listings(Rows)
        super().__init__("Search in your listings", self.listings.grid, fill, _Only(self.listings))
        self.listings.kinds.changed.connect(lambda _: self.refresh())
        self.grid.pressed.connect(lambda row, part: self.asked.emit(part, row.offer))
        self.listings.add.clicked.connect(lambda: self.added.emit(None, self.listings.buying))

    def open(self, _) -> None:
        pass  # there is nothing to open

    def show_yours(self, _: str, buying: bool) -> None:
        """Go to where this one of yours is."""
        self.search.entry.clear()  # with what you searched before, you may not see it
        self.listings.kinds.go(int(buying))

    def refreshed(self) -> None:
        """Behind both tabs is how many of them you have, whatever you search for. But not as long as it can't know that."""
        known, buying = self.stall.me and not self.stall.words, [one.buying for one in self.stall.yours]
        self.listings.kinds.rename([f"{name} ({buying.count(bool(kind))})" if known else name for kind, name in enumerate(Listings.KINDS)])

    @property
    def NOTHING(self) -> str:
        nothing = f"You don't {'want to buy' if self.listings.buying else 'sell'} anything now."
        return self.stall.words or (nothing if self.stall.me else "Log in to sell and buy stickers and beequips.")

    def _about_you(self) -> list[Group]:
        """How you stand in the Market, when that isn't as it should be."""
        locked, warnings = self.stall.standing.locked, self.stall.standing.warnings
        if locked > time.time():
            return [Group([], f"You had 5 warnings, so you can't sell or buy until {moment(locked)}")]
        return [Group([], f"You have {warnings} of 5 warnings this month")] if warnings else []

    def groups(self, words: list[str]) -> list[Group]:
        """The beequips apart from the stickers."""
        found = [one for one in self.stall.yours if one.buying == self.listings.buying and all(word in one.words for word in words)]
        beequips, others = [one for one in found if one.beequip], [one for one in found if not one.beequip]
        return [*self._about_you(), Group(rows_of(self.stall, beequips), "Beequips"), Group(rows_of(self.stall, others), "Stickers")]


class Choosing(QWidget):
    """The whole page while you choose which of your beequips it is."""

    chosen = Signal(object)  # a Yours
    closed = Signal()  # you changed your mind

    def __init__(self) -> None:
        super().__init__()
        self.grid, self.back = Grid(OwnRows, choosing=True), Button("Back", "light", "undo", clicked=lambda: self.closed.emit())
        for one in (self.back, self.grid):
            one.setParent(self)
        self._all: list[Yours] = []
        self._question = ""
        self.grid.pressed.connect(lambda own, _: self.chosen.emit(own.one))
        self.hide()

    def start(self, all_: list[Yours], question: str) -> None:
        self._all, self._question = all_, question
        self.look_for([])

    def look_for(self, words: list[str]) -> None:
        self.grid.put([Group(OwnRows.with_words(self._all, words), self._question)], f"Nothing found for \u201c{' '.join(words)}\u201d.")

    def leave(self) -> None:
        self.closed.emit()

    def resizeEvent(self, _) -> None:
        self.back.move(Grid.EDGE, 0)
        self.back.resize(self.back.sizeHint())
        self.grid.setGeometry(0, Listings.HEAD, self.width(), self.height() - Listings.HEAD)
