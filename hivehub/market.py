"""What is in the Market: what people want to sell and what they want to buy. All of that comes from Cloudflare, see
worker/market.js.

A price is a number of Star Signs and a few items. How the Market looks is in listings.py, and what you can do there in shop.py.
"""
from __future__ import annotations

import json
import logging
import math
import re
import time
from typing import TYPE_CHECKING, Callable, Iterable, NamedTuple

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QPainter

from . import files
from .cards import fill_box
from .draw import draw_star, grayed, picture, put_picture, round_pen, write
from .facts import BEEQUIPS, Beequip, Sticker, stickers_by_name
from .theme import BOX, INK
from .widgets import wide_of

if TYPE_CHECKING:
    from .mine import Having, Yours

log = logging.getLogger(__name__)
LOOKING = "Looking what is in the Market\u2026"
CLOSED = "The Market can't be reached now."
THERE, AWAY = "#3BD767", "#A9B4BB"  # the monitor of somebody who has HiveHub open, and of who hasn't


About = tuple[tuple[str, object], ...]  # what is on a beequip, or what it needs to have when it's one that somebody wants


def wish(stars: int, bonuses: Iterable[str]) -> About:
    """What a beequip needs to have. Nothing when any one is fine."""
    return (("Potential", f"{stars}/5"),) * (stars > 0) + (("Modifiers", tuple(bonuses)),) * bool(bonuses)


def _potential(one: Part | Offer) -> str:
    """How many stars it has, or needs to have. Nothing when nobody said that."""
    return str(dict(one.about).get("Potential") or "")[:1]


def _bonuses(one: Part | Offer) -> tuple[str, ...]:
    return dict(one.about).get("Modifiers", ())


class Part(NamedTuple):
    """One of the things in a price. Without a name it's any Star Sign."""

    name: str
    amount: int = 1
    about: About = ()
    bee: tuple[int, int] | None = None  # the place of that one, see Yours. Only for a beequip that you give yourself

    potential, bonuses = property(_potential), property(_bonuses)

    @property
    def beequip(self) -> bool:
        return self.name in BEEQUIPS

    @property
    def words(self) -> str:
        if not self.name:
            return f"{self.amount} Star Sign{'s' * (self.amount > 1)}"
        return self.name if self.amount == 1 else f"{self.amount}x {self.name}"

    def letter(self) -> list:
        """For Cloudflare."""
        about = {name: list(value) if isinstance(value, tuple) else value for name, value in self.about}
        return [self.name, self.amount, *([list(self.bee)] if self.bee else [about] if about else [])]


def price_of(signs: int, wants: Iterable[Part]) -> list[Part]:
    """Everything in a price."""
    return [Part("", signs)] * bool(signs) + list(wants)


class Offer(NamedTuple):
    """A listing: something that somebody wants to sell, or wants to buy."""

    number: int
    item: str
    about: About
    amount: int
    signs: int  # the price: so many Star Signs
    wants: tuple[Part, ...]  # and these items
    seller: str  # the number at Roblox of who put it there
    name: str
    username: str
    online: bool = False  # whether they have HiveHub open
    rep: int = 0  # how many different people they sold something to
    buying: bool = False  # they want to have it, and the price is what they give for it

    @property
    def beequip(self) -> Beequip | None:
        return BEEQUIPS.get(self.item)

    @property
    def sticker(self) -> Sticker | None:
        return stickers_by_name().get(self.item)

    potential, bonuses = property(_potential), property(_bonuses)

    @property
    def all_bonuses(self) -> tuple[str, ...]:
        """Of a beequip that somebody wants: what it needs to have, together with what every one has."""
        return tuple(self.beequip.at_least(self.bonuses)) if self.buying and self.beequip else self.bonuses

    @property
    def price(self) -> list[Part]:
        return price_of(self.signs, self.wants)

    @property
    def waxes(self) -> tuple[str, ...]:
        """The waxes that were used on it, such as "Soft Wax" or "Hard Wax, failed"."""
        return dict(self.about).get("WaxKinds", ())

    @property
    def words(self) -> str:
        """Everything that you can search for."""
        about = [self.sticker.kind, self.sticker.event] if self.sticker else [*self.beequip.bees, self.beequip.needs, *self.all_bonuses, *self.waxes]
        price = [text for part in self.price for text in (part.name or "Star Sign", *part.bonuses)]
        return "\n".join([self.item, self.name, self.username, *price, *about]).lower()


class Listed(NamedTuple):
    """One of your own listings. The last three are for when it isn't in the Market now."""

    offer: Offer
    since: float  # when you put it there
    fixed: float  # until then you can't change its price
    back: float | None  # when it's there again by itself, or None when you have to list it again
    why: str  # what happened, see OUT in listings.py
    times: int  # so many times in a row it went wrong


class Standing(NamedTuple):
    """How you stand in the Market. Cloudflare decides that, see worker/rules.js."""

    away: bool = False  # you missed something, so other people see that you aren't there
    wait: float = 0.0  # until then you can't ask anybody
    locked: float = 0.0  # and until then you can't sell or buy anything
    warnings: int = 0  # in a month
    missed: int = 0  # so many times in a row you asked somebody and didn't come
    out: tuple[Listed, ...] = ()  # your own listings that aren't in the Market now
    offers: tuple[Listed, ...] | None = None  # and the ones that are. It's None when nobody said that

    def about(self, number: int) -> Listed | None:
        """When this listing of yours is out."""
        return next((one for one in self.out if one.offer.number == number), None)


def _frozen(value):
    """Lists can't be compared as fast, and can't be the name of a picture that was drawn already."""
    return tuple(map(_frozen, value)) if isinstance(value, list) else value


def _about(said: dict | None) -> About:
    return tuple((str(name), _frozen(value)) for name, value in (said or {}).items())


def read_offer(said: dict) -> Offer | None:
    """What Cloudflare says about it, or None when this version of the app doesn't know something in it."""
    try:
        wants = tuple(Part(str(name), int(amount), _about(more[0] if more else None)) for name, amount, *more in said["wants"])
        price = int(said["amount"]), int(said["signs"]), wants
        who = str(said["seller"]), str(said["name"]), str(said["username"])
        offer = Offer(int(said["id"]), str(said["item"]), _about(said["about"]), *price, *who, rep=int(said.get("rep") or 0), buying=bool(said.get("buying")))
    except (LookupError, TypeError, ValueError, AttributeError):
        log.warning("There is a listing that can't be read: %.200s", said)
        return None
    known = all(name in BEEQUIPS or name in stickers_by_name() for name in (offer.item, *(part.name for part in wants)))
    return offer if known else None


def read_standing(said: dict) -> Standing:
    """What Cloudflare says about you."""
    try:
        after = lambda seconds: time.time() + float(seconds) if seconds else 0.0
        back = lambda one: None if one.get("left") is None else time.time() + float(one["left"])
        more = lambda one: (time.time() - one.get("age", 0), after(one.get("fixed")), back(one), str(one.get("why") or ""), int(one.get("times") or 0))
        yours = lambda name: tuple(Listed(offer, *more(one)) for one in said[name] if (offer := read_offer(one))) if name in said else None
        many = (int(said.get(name) or 0) for name in ("warnings", "missed"))
        return Standing(bool(said.get("away")), after(said.get("wait")), after(said.get("locked")), *many, yours("out") or (), yours("offers"))
    except (LookupError, TypeError, ValueError):
        log.warning("How you stand in the Market can't be read: %.200s", said)
        return Standing()


def lasting(until: float) -> str:
    """How long that still takes, such as "15 minutes"."""
    left = max(0.0, until - time.time())
    size, name = (24 * 3600, "day") if left > 48 * 3600 else (3600, "hour") if left > 2 * 3600 else (60, "minute")
    many = max(1, math.ceil(left / size))
    return f"{many} {name}{'s' * (many > 1)}"


def moment(at: float) -> str:
    """Such as "30 January, 23:41"."""
    return time.strftime("%d %B, %H:%M", time.localtime(at)).lstrip("0")


def same_beequip(one: About, other: About) -> bool:
    """Whether these are the same, by what is on them. Cloudflare writes a bonus with the words of the list, and the app can have
    misread a letter of it. So only the amounts have to be the same."""
    amounts = lambda about: [re.findall(r"\d[\d,.]*", text) for text in about.get("Modifiers", ())]
    rest = lambda about: (about.get("Potential") or "", about.get("Waxes") or 0, amounts(about))
    return rest(dict(one)) == rest(dict(other))


class Stall:
    """Everything that is in the Market, as it was the last time that you had it open. That stays on this computer, so the next time it only
    has to get what is different since then. Your own listings come over your line, so those are always as they are now."""

    OLD = 15  # seconds. What Cloudflare answers can be that old, so who came or went in the meantime isn't in there

    def __init__(self) -> None:
        self.version = 0  # of what it knows, by the number of Cloudflare
        self.offers: list[Offer] = []  # the newest first
        self._all: list[Offer] = []  # the same, by only what Cloudflare said about the Market
        self.me = ""  # your number at Roblox, as long as you are logged in
        self.asking: Callable[[Offer], object | None] = lambda offer: None  # gives your trade when you answered this listing
        self.lacking: Callable[[Offer], tuple[int, ...]] = lambda offer: ()  # what you don't have for it, see Having.lacks()
        self._standing = Standing()
        self._said: dict[int, dict] = {}  # every listing as Cloudflare gave it, with when it was put there (since) and until when its price stays
        self._out: set[int] = set()  # what you took out just now, and is still in what Cloudflare said before that
        self._online: set[str] = set()  # who has HiveHub open
        self._moves: dict[str, tuple[float, bool]] = {}  # who came or went over the line, and when
        self.words = LOOKING  # why there is nothing to see, or nothing when that is because there are no listings

    def put(self, said: dict, asked: bool = False) -> bool | None:
        """What Cloudflare says about the Market, over the line or because it was `asked`. That is:

        version        of the Market as it is now
        from           the version that the rest comes on top of. Without that and without any offers, a lot is different since this version
        offers, gone   what is new or different since then, and the numbers of what isn't there anymore. Without `gone` it's everything
        online         everybody who has HiveHub open, of the people with something in the Market
        came, left     or only who came and who went

        Gives whether there is something new, or None when that doesn't fit on what is here. Then it missed something."""
        seen = lambda: (self.offers, self.words, [self.fixed(one) for one in self.yours])
        before, version, whole = seen(), int(said["version"]), "offers" in said and "gone" not in said
        offers = [dict(one) for one in said.get("offers", ())] + [dict(one, buying=True) for one in said.get("wanted", ())]
        self._look_who_came(said, {str(one["seller"]): bool(one.pop("online")) for one in offers if "online" in one}, asked)
        if not (whole or (int(said["from"]) <= self.version if "from" in said else version == self.version)):
            return None
        # Everybody gets the same answer for some seconds, so that can be older than what is here. But not when it doesn't know this version.
        if version > self.version or (whole and (version == self.version or said.get("from") == self.version)):
            self._take(version, offers, None if whole else said.get("gone", ()))
        self.words = ""
        self.mix()
        return before != seen()

    def _take(self, version: int, offers: list[dict], gone: Iterable[int] | None) -> None:
        """Puts these listings on top of the ones that are here. Or in their place, when it doesn't say what is gone."""
        known = {} if gone is None else {one.number: one for one in self._all}
        about = {} if gone is None else self._said
        for number in (*(gone or ()), *(one["id"] for one in offers)):
            known.pop(number, None)
            about.pop(number, None)
        for one in offers:
            times = {"since": time.time() - one.pop("age", 0), "until": time.time() + one.pop("fixed", 0)}
            about[one["id"]] = times | one  # also what this version of the app can't read
            if offer := read_offer(one):
                known[offer.number] = offer
        self.version, self._said, self._all = version, about, list(known.values())

    def _look_who_came(self, said: dict, sellers: dict[str, bool], asked: bool) -> None:
        """`sellers` are the ones of the new listings, and whether those have HiveHub open."""
        now, everybody = time.time(), "online" in said
        moves = sellers | {str(person): True for person in said.get("came", ())} | {str(person): False for person in said.get("left", ())}
        if everybody and not asked:
            self._moves.clear()  # this is newer than all of those
        self._moves = {person: (at, there) for person, (at, there) in self._moves.items() if now - at < self.OLD}
        self._moves |= {person: (now, there) for person, there in moves.items()}
        online = {str(person) for person in said["online"]} if everybody else self._online
        self._online = {person for person in online | set(self._moves) if self._moves.get(person, (0, True))[1]}

    @property
    def standing(self) -> Standing:
        return self._standing

    @standing.setter
    def standing(self, now: Standing) -> None:
        self._standing = now
        self.mix()

    def mix(self) -> None:
        """Puts your own listings between all the others, and looks who is there."""
        yours, there = self._standing.offers, self._online | {self.me}
        all_ = self._all if yours is None else [*(one for one in self._all if one.seller != self.me), *(one.offer for one in yours)]
        all_ = sorted((one for one in all_ if one.number not in self._out), key=lambda one: -one.number)
        self.offers = [one._replace(online=one.seller in there) for one in all_]

    def load(self) -> None:
        """What was in the Market the last time that HiveHub was open."""
        try:
            found = json.loads(files.saved("market") or "{}")
            if found:
                self.put(found)
        except (ValueError, LookupError, TypeError, AttributeError):
            log.exception("What was in the Market couldn't be read")

    def text(self) -> str:
        """To save it."""
        return json.dumps({"version": self.version, "offers": list(self._said.values())}, ensure_ascii=False)

    def take_out(self, number: int) -> None:
        """You don't have to wait for Cloudflare to see that it's gone."""
        self._out.add(number)
        self.mix()

    def put_back(self, number: int) -> None:
        """It didn't work, so it's still there."""
        self._out.discard(number)
        self.mix()

    def close(self) -> bool:
        """It can't be reached. What was there the last time stays."""
        before, self.words = self.words, self.words and CLOSED
        return before != self.words

    @property
    def yours(self) -> list[Offer]:
        """Also the ones that are out now. Those aren't in what everybody sees."""
        out = [one.offer._replace(online=True) for one in self.standing.out if one.offer.number not in self._out]
        numbers = {one.number for one in out}
        there = [one for one in self.offers if self.me and one.seller == self.me and one.number not in numbers]
        return sorted(there + out, key=lambda one: -one.number)  # the newest first

    def for_sale(self, item: str) -> int:
        """How many of a sticker you sell already."""
        return sum(one.amount for one in self.yours if not one.buying and one.item == item)

    def unsold(self, having: Having) -> Having:
        """What you don't sell yet, out of everything that you have."""
        book = {name: left for name, amount in having.book.items() if (left := amount - self.for_sale(name)) > 0}
        same = lambda one, all_: sum(other.name == one.name and same_beequip(other.sold, one.sold) for other in all_)
        beequips: list[Yours] = []
        for one in having.beequips:
            if same(one, beequips) < self.left_of(one, having.beequips):
                beequips.append(one)
        return type(having)(book if having.known else None, beequips)

    def left_of(self, one: Yours, all_: list[Yours]) -> int:
        """How many beequips exactly like this one you don't sell yet. These are all of your beequips."""
        same = [other for other in all_ if other.name == one.name and same_beequip(other.sold, one.sold)]
        for_sale = [offer for offer in self.yours if not offer.buying and offer.item == one.name and same_beequip(offer.about, one.sold)]
        return max(0, len(same) - len(for_sale))

    def _times(self, offer: Offer) -> tuple[float, float]:
        """When it was put there, and until when its price stays."""
        yours = (one for one in (*self.standing.out, *(self.standing.offers or ())) if one.offer.number == offer.number)
        said = self._said.get(offer.number, {})
        return next(((one.since, one.fixed) for one in yours), (said.get("since", time.time()), said.get("until", 0.0)))

    def fixed(self, offer: Offer) -> float:
        """Until when you can't change its price, because you just set it. It's 0 when you can. Cloudflare says that, and decides it too."""
        until = self._times(offer)[1]
        return until if until > time.time() else 0.0

    def ago(self, offer: Offer) -> str:
        """How long it's there."""
        seconds = time.time() - self._times(offer)[0]
        for size, name in ((24 * 3600, "day"), (3600, "hour"), (60, "minute")):
            if seconds >= size:
                many = int(seconds / size)
                return f"{many} {name}{'s' * (many > 1)} ago"
        return "Just now"


# ---------------------------------------------------------- how a price looks


def draw_monitor(p: QPainter, middle: QPointF, online: bool, wide: float) -> None:
    """Green when somebody has HiveHub open, and otherwise gray."""
    k = wide / 20
    p.setPen(round_pen(INK, 2.4 * k))
    p.setBrush(QColor(THERE if online else AWAY))
    for x, y, w, h, r in ((-1.7, 3, 3.4, 5, 0), (-5.5, 6.4, 11, 2.4, 1), (-10, -8.6, 20, 12.8, 2.6)):  # what it stands on, and the screen
        p.drawRoundedRect(QRectF(middle.x() + x * k, middle.y() + y * k, w * k, h * k), r * k, r * k)


def rep_wide(rep: int, size: float) -> float:
    return size * 1.4 + wide_of(str(rep), size)


def draw_rep(p: QPainter, left: float, y: float, rep: int, size: float, colour: str = INK, **more) -> None:
    """A yellow star with the number of people that they sold something to."""
    middle = QPointF(left + size * 0.55, y - size * 0.03)
    draw_star(p, middle, size * 0.72, INK)
    draw_star(p, middle, size * 0.5, "#FFD83A")
    write(p, str(rep), left + rep_wide(rep, size), y, size, colour, side="right", **more)


def _smaller(name: str, rep: int, size: float, room: float) -> float:
    """How much smaller somebody has to be written, so that everything about them fits in this room."""
    return min(1, room / (wide_of(name, size) + rep_wide(rep, size) + 2.4 * size))


def name_wide(name: str, rep: int, size: float, room: float) -> float:
    return wide_of(name, size) * _smaller(name, rep, size, room)


def draw_who(p: QPainter, left: float, y: float, one, size: float, room: float, name: str = "", colours=(INK, INK), **more) -> None:
    """Somebody's name with their rep behind it, and a monitor that says whether they have HiveHub open."""
    name = name or one.name
    wide, k = wide_of(name, size), _smaller(name, one.rep, size, room)
    p.save()
    p.translate(left, y)
    p.scale(k, k)
    write(p, name, 0, 0, size, colours[0], side="left", **more)
    draw_rep(p, wide + size * 0.6, 0, one.rep, size, colours[1], **more)
    draw_monitor(p, QPointF(wide + rep_wide(one.rep, size) + 1.8 * size, 0), one.online, size * 1.2)
    p.restore()


def draw_thing(p: QPainter, name: str, middle: QPointF, size: float, gray: bool = False) -> None:
    """A sticker or a beequip in a price. Without a name it's any Star Sign, and that is a few of them together."""
    found = (grayed if gray else picture)(*(("beequips" if name in BEEQUIPS else "stickers", name) if name else ("rewards", "Star Signs")))
    if found:
        put_picture(p, found, middle, size * (min(1, found.width() / found.height()) if name else 1.15))


def potential_wide(potential: str, least: bool) -> float:
    return 32 + 11 * (least and potential != "5") if potential else 0


def draw_potential(p: QPainter, left: float, y: float, potential: str, least: bool) -> None:
    """How many stars a beequip has, on a light label. With a + behind it when that is the least that it needs."""
    if not potential:
        return
    box = QRectF(left, y - 9, potential_wide(potential, least), 18)
    fill_box(p, box, BOX, 5)
    write(p, potential, left + 10, y + 0.5, 15.5, INK)
    draw_star(p, QPointF(left + 21.5, y + 0.3), 7, INK)
    if box.width() > 32:
        write(p, "+", box.right() - 7.5, y, 17, INK)
