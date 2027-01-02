"""Brings the Market, your account and your own things together: it looks what everybody sells and wants, puts your own listings
there, and keeps the line for your trades (trades.py).

What is in the Market stays on this computer. When you open it, your line says what is different since the last time, and then every
change until you close it again. So as long as you don't have it open, nobody asks or says anything about it. Your own listings always
come over your line, because the cards in the tab User say what is in the Market already.
"""
from __future__ import annotations

import logging
import math
import time
from typing import TYPE_CHECKING, Callable, Iterable

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices

from . import cloud, files, market, prices, theme
from .account import Account
from .facts import Beequip, Sticker
from .line import Line
from .listings import BeequipGoods, Choosing, Goods, StickerGoods, YourListings
from .market import Offer, Part, Stall, lasting, read_standing, same_beequip
from .mine import Mine, Yours
from .roblox import Person
from .selling import MANY, Sale, Selling
from .shelf import Covered
from .stickers import Icon
from .trades import NO as NO_TRADE
from .trades import Trades
from .widgets import Section

if TYPE_CHECKING:
    from .user import YourBeequips, YourStickers

log = logging.getLogger(__name__)
NO = {  # what Cloudflare says, and what that means
    "gone": NO_TRADE["not yours"],
    "already": ("You want exactly that already", "It's in Your listings."),
    "too many": ("You have 60 listings already", "Unlist something first."),
    "unknown": NO_TRADE["unknown"],
    "too soon": ("You can't change it yet", "A price stays for at least 5 minutes."),
    "too often": NO_TRADE["too often"],
    "key": ("You're not logged in anymore", "Log in and try it again."),
}
INSPECT = "Press Inspect hive when you do, so that HiveHub knows it."


class Shop(QObject):
    EVERY, SOONEST = 60, 8  # seconds between two looks while you see the Market, and after so many it looks again when you open it
    LIVE, LATE = 300, 3  # the same when everything that changes comes over your line, and so many seconds an answer over that can take
    PRICES, AGAIN = 300, 15  # so many seconds a graph stays, and when it couldn't be reached
    YOURS = 2  # the tab with your own listings

    says = Signal(str, str, bool)  # a message with two lines, and whether that is good news
    opened = Signal()  # it wants to show the tab Market

    def __init__(self, account: Account, mine: Mine, game, tell: Callable[..., None], sync: Callable[[], None]) -> None:
        super().__init__()
        self.stall, self.trades = Stall(), Trades(account, game, tell)
        self._line = Line(tell, lambda: self.stall.version if self._sees else None)
        self._sees = False  # whether you have the Market open
        self._there = self._follows = False  # whether you have a line, and whether that heard that you have the Market open
        self._told = 0.0  # the newest version that came over it since then. So it's 0 when there was no answer yet
        self._knew = False  # whether Cloudflare said what you have in the Market, since you logged in
        self._heard = 0.0  # when it said something about yourself the last time
        self._account, self._mine, self._tell, self._sync = account, mine, tell, sync
        self.stall.asking, self.stall.lacking = self.trades.asking, self._lacking
        self.trades.says.connect(self.says)
        self.trades.answered.connect(self._on_offer_sent)
        self.trades.changed.connect(self._renew)
        one, two, three = theme.IN_MARKET
        self.pages = StickerGoods(self.stall, one), BeequipGoods(self.stall, two), YourListings(self.stall, three)
        self.section = Section(*((name, page, page.search) for name, page in zip(("Stickers", "Beequips", "Your listings"), self.pages)))
        self.section.tabs.changed.connect(lambda _: self.look_soon())
        self._beequips: YourBeequips | None = None  # the pages in the tab User
        self._stickers: YourStickers | None = None
        self._selling: dict[Covered, Selling] = {}
        self._choosing: dict[Covered, Choosing] = {}
        self._then: Callable[[Yours], None] = lambda _: None  # what to do with the beequip that you choose
        self._out: set[int] = set()  # what you unlisted yourself
        self._traded: set[int] = set()  # what you traded, so it's no news when that isn't there anymore
        self._again: set[int] = set()  # what you listed again just now
        self._sold: dict[str, tuple[float, list[prices.Sold], str]] = {}  # until when to keep it, what it is, and what it says when that is nothing
        self._looked = self._got = float("-inf")  # when it asked what is different, and when it asked that without your line
        self._clock = QTimer(self, interval=self.EVERY * 1000)
        self._clock.timeout.connect(self._on_clock)
        self._clock.start()
        self._late = QTimer(self, interval=self.LATE * 1000, singleShot=True)  # for when something doesn't come over your line
        self._late.timeout.connect(lambda: self._get(newest=True))
        self._unlock = QTimer(self, singleShot=True)  # until you can change one of your prices
        self._unlock.timeout.connect(self._renew)
        self.stall.load()
        for page in self.pages:
            page.asked.connect(lambda part, one, page=page: self._on_offer(page, part, one))
            page.added.connect(lambda what, buying, page=page: self._add(page, what, buying))
            if isinstance(page, Goods):
                page.looked.connect(lambda _, page=page: self._show_prices(page))

    def follow(self, beequips: YourBeequips, stickers: YourStickers) -> None:
        """You can sell what is on these pages."""
        self._beequips, self._stickers = beequips, stickers
        beequips.asked.connect(lambda _, one: self._sell(beequips, one))
        stickers.asked.connect(lambda _, one: self._sell(stickers, one))

    # ---------------------------------------------------------- what everybody sells and wants

    def look(self, newest: bool = False) -> None:
        """What is different in the Market? Your line says that, and after that every change until you close it. The first time it has to
        get everything, and that doesn't come over your line."""
        self._looked, self._told = time.monotonic(), 0
        self._follows = self._line.say({"market": self.stall.version})
        if self._follows:
            self._late.start()
        if not (self._follows and self.stall.version):
            self._get(newest)

    @property
    def _live(self) -> bool:
        """Whether everything is here, and every change comes over your line."""
        return self._follows and 0 < self._told <= self.stall.version

    def _get(self, newest: bool = False) -> None:
        """Asks it without your line. Everybody gets the same answer for some seconds, but not when it has to be the `newest`."""
        self._looked = self._got = time.monotonic()
        cloud.look(self.stall.version, self._tell, self._key * newest)

    @property
    def _key(self) -> str:
        return self._account.person.key if self._account.person else ""

    def _yours_changed(self) -> None:
        """You did something with your own listings. What they are now comes over your line by itself, and it asks when it doesn't."""
        if not self._there:
            self._get(newest=True)
        elif time.monotonic() - self._heard > self.LATE:
            self._late.start()

    def _on_clock(self) -> None:
        if self.stall.standing.out:  # it says how long that still takes
            self._renew()
        self._sees = self._is_open
        if self._sees and self.section.window().isActiveWindow():
            self._look_after(self.EVERY / 2)
        elif self._follows and not self._sees:
            self._line.say({"market": None})  # you closed it. Not right away, because you can come back to it
            self._follows, self._looked = False, float("-inf")

    @property
    def _is_open(self) -> bool:
        return self.section.isVisible() and not self.section.window().isMinimized()

    def look_soon(self) -> None:
        """You opened the Market, or you came back to it."""
        self._sees = self._is_open
        if self._sees:
            self._look_after(self.SOONEST)

    def look_at_yours(self) -> None:
        """You opened the tab User, and there it says what you have in the Market. Your line says that, so it only asks when there is none."""
        if self._account.person and self.stall.version and not self._there:
            self._look_after(self.SOONEST)

    def _look_after(self, seconds: float) -> None:
        """Only when the last time is longer ago than this. What comes over your line doesn't have to be asked, so that's only to be sure."""
        if time.monotonic() - self._looked > (self.LIVE if self._live else seconds):
            self.look()

    def on_line(self, there: bool, follows: bool = False) -> None:
        """Your line came or went. With `follows` it heard already that you have the Market open, and then it says what you missed."""
        self._there, self._follows, self._told = there, follows, 0
        if there and self._is_open and not follows:
            self.look()

    def on_changed(self, said: dict) -> None:
        """Something is different in the Market. That came over your line."""
        fits = self._put(said)
        if "online" in said:  # the answer to that you have it open
            self._looked = time.monotonic()
        if fits is not False:
            return
        if not self._is_open:
            self._looked = float("-inf")  # it asks that when you open it
        elif "from" in said:
            self.look()  # it missed something
        elif time.monotonic() - self._got > self.SOONEST:
            self._get()  # the last time is too long ago, so now it has to get everything

    def on_market(self, said: dict, newest: bool = True) -> None:
        """What Cloudflare answered without your line. That can be a bit older than what your line said, but not when it's the `newest`."""
        if newest or not self._there:  # then your own listings are right in there too
            self.stall.standing = self.stall.standing._replace(offers=None)
        self._put(said, asked=True)

    def _put(self, said: dict, asked: bool = False) -> bool | None:
        """Gives whether that fits on what is here, or None when nobody knows what it is."""
        before = self._yours
        try:
            if not asked:
                self._told = max(self._told, int(said["version"]))
            new = self.stall.put(said, asked)
        except (LookupError, TypeError, ValueError):
            log.warning("What is different in the Market can't be read: %.200s", said)
            if not asked:
                self._told = math.inf  # that isn't here, so it has to ask it again
            return None
        if new is None:
            return False
        if self._live:
            self._late.stop()
        if new:
            self._renew()
            self._show_what_is_gone(before)
        self._knew = True
        if "offers" in said and "gone" not in said:  # everything, so that it has to get that only once
            self._save()
        return True

    def _save(self) -> None:
        try:
            files.save("market", self.stall.text())
        except OSError:
            log.exception("The Market couldn't be saved")

    @property
    def _yours(self) -> list[Offer]:
        """What you have in the Market, when Cloudflare said that already. What was there the last time can be gone for a while, and then
        that isn't news."""
        return self.stall.yours if self._knew else []

    def _show_what_is_gone(self, before: list[Offer]) -> None:
        """`before` is what you had in the Market."""
        for form in self._selling.values():
            form.follow(self.stall.offers)
        there = {one.number for one in self.stall.yours}
        gone = [one for one in before if one.number not in there | self._out | self._traded and one.seller == self.stall.me]
        for buying, words in ((False, "You don't have that anymore."), (True, "You don't have what you give for that anymore.")):
            if items := sorted({one.item for one in gone if one.buying == buying}):
                self.says.emit(f"Unlisted: {', '.join(items)}", words, True)
                break

    def on_no_market(self) -> None:
        if self.stall.close():
            self._renew()

    def on_collected(self) -> None:
        """Your account knows what you have now. What you don't have anymore is out of the Market by then."""
        if self.stall.yours and not self._there:
            self._get(newest=True)

    def on_account(self) -> bool:
        """Somebody logged in or out. Gives whether it's another line now."""
        me = self._account.person.number if self._account.person else ""
        another = self._line.follow(self._account.person)
        if another:
            self.on_line(False)
        if me != self.stall.me:
            self._knew, self.stall.me = False, me
            self.stall.standing = self.trades.standing = read_standing({})
            self.trades.on_trades([])
            for page in {*self._selling, *self._choosing}:
                page.cover(None)
            self._renew()
        return another

    def on_trades(self, person: Person, trades: list, you: dict | None = None) -> None:
        """Something happened with a trade or with what you have in the Market, or the line is there again."""
        if not self._account.person or person.key != self._account.person.key:
            return
        self._heard, before = time.monotonic(), self._yours
        if self._live or not self._follows:  # otherwise it waits for what is different in the Market
            self._late.stop()
        self.stall.standing = self.trades.standing = read_standing(you or {})
        self.trades.on_trades(trades)
        self._traded |= {one.goods.number for one in self.trades.all if not one.asked and one.state in ("meeting", "done")}
        if self.stall.standing.offers is not None:
            self._show_what_is_gone(before)
            self._knew = True

    def on_past(self, items: Iterable[str]) -> None:
        """You sold or bought this just now, so it can be in the graph."""
        for item in items:
            self._sold.pop(item, None)
        self._show_all_prices(yours=True)

    def _show_prices(self, page: Goods, yours: bool = False) -> None:
        """The graph of what you clicked there."""
        if not page.chosen:
            return
        until, sold, words = self._sold.get(page.chosen.name, (0, [], ""))
        if time.monotonic() > until:
            self._sold[page.chosen.name] = time.monotonic() + self.PRICES, sold, words
            cloud.prices(page.chosen.name, self._tell, self._key * yours)
        page.listings.graph.put(sold, words)

    def on_prices(self, item: str, sold: list | None = None, unknown: list = ()) -> None:
        """Without `sold` it couldn't be reached. Then what was there stays."""
        until, before, _ = self._sold.get(item, (0, [], ""))
        if sold is None:
            self._sold[item] = time.monotonic() + self.AGAIN, before, market.CLOSED
        else:
            self._sold[item] = until, prices.read_sold(sold), prices.nobody(unknown)
        self._show_all_prices()

    def _show_all_prices(self, yours: bool = False) -> None:
        for page in self.pages:
            if isinstance(page, Goods):
                self._show_prices(page, yours)

    def _renew(self) -> None:
        for page in (*self.pages, self._beequips, self._stickers):
            if page:
                page.renew()
        if fixed := [until for one in self.stall.yours if (until := self.stall.fixed(one))]:
            self._unlock.start(max(0, math.ceil(1000 * (min(fixed) - time.time()))))

    def close(self) -> None:
        self._clock.stop()
        self._late.stop()
        self._unlock.stop()
        self._line.hang_up()
        self.trades.close()
        if self.stall.version:
            self._save()

    # ---------------------------------------------------------- what you can do

    def _ready(self) -> bool:
        """Whether it's known who you are and what you have. Otherwise it says what you have to do first."""
        if not self._account.person:
            self.says.emit("Log in first", "Then you can sell and buy.", False)
        elif self.stall.standing.locked > time.time():
            self.says.emit(*self.trades.explain("locked"), False)
        elif not self._mine.when:
            self.says.emit("Press Inspect hive first", "Then HiveHub knows what you have.", False)
        elif not self._mine.saved:
            self._sync()
            self.says.emit("Your account doesn't have this yet", "Try it again in a moment.", False)
        else:
            return True
        return False

    def _lacking(self, offer: Offer) -> tuple[int, ...]:
        """What you don't have for this listing, see Having.lacks(). Nothing when nobody knows what you have."""
        if not self._account.person or not self._mine.when:
            return ()
        return self._mine.having().lacks([Part(offer.item, offer.amount, offer.about)] if offer.buying else offer.price)

    # ---------------------------------------------------------- what you click on a listing

    def _on_offer(self, page: Covered, part: str, offer: Offer) -> None:
        trade = self.trades.asking(offer)
        if part in ("buy", "sell", "try"):
            self._answer(page, offer)
        elif part == "offer" and self._ready():
            self._start(page, Sale(offer.item, about=offer.about, amount=offer.amount, offer=offer))
        elif part in ("join", "go", "stop") and trade:
            self.trades.say(trade, part)
        elif part == "profile":
            QDesktopServices.openUrl(QUrl(f"https://www.roblox.com/users/{offer.seller}/profile"))
        elif part == "out" and self._account.person and not self.trades.waits_for(offer):
            self._out.add(offer.number)
            cloud.take_out(self._account.person, offer.number, self._tell)
            self.stall.take_out(offer.number)
            self._renew()
        elif part in ("change", "locked"):
            self._change(page, offer)
        elif part == "again" and self._account.person and offer.number not in self._again:
            self._again.add(offer.number)
            cloud.list_again(self._account.person, offer.number, self._tell)

    def _answer(self, page: Covered, offer: Offer) -> None:
        """You want to buy it, or you have what somebody wants."""
        having, yourself = self._mine.having(), offer.seller == self.stall.me
        if not self._ready():
            return
        if offer.buying and offer.beequip:
            fits = having.fitting(Part(offer.item, 1, offer.about))
            nothing = "You don't have one like that" if offer.about else "You don't have that"
            self._choose(page, fits, "Which one do you want to sell?", nothing, lambda one: self.trades.answer(offer, bee=list(one.place)))
        elif self._lacking(offer) and (offer.buying or not yourself):
            self.says.emit("You don't have that" if offer.buying else "You don't have enough for that", INSPECT, False)
        elif yourself or offer.buying:
            self.trades.answer(offer)
        elif not having.known and (offer.signs or any(not part.beequip for part in offer.wants)):
            self.says.emit("Press Inspect hive first", "Then HiveHub knows what is in your Sticker Book.", False)
        else:
            self._pay(page, offer, [part._replace(amount=1) for part in offer.wants if part.beequip for _ in range(part.amount)])

    def _pay(self, page: Covered, offer: Offer, needs: list[Part], chosen: tuple[Yours, ...] = ()) -> None:
        """You give what they ask. When that is a beequip and you have more than one that is good enough, you choose one."""
        if len(chosen) == len(needs):
            self.trades.answer(offer, **({"bees": [list(one.place) for one in chosen]} if chosen else {}))
            return
        choices = self._mine.having().choices(needs, chosen)
        question = f"Which {needs[len(chosen)].name} do you give?"
        self._choose(page, choices, question, "You don't have enough for that", lambda one: self._pay(page, offer, needs, (*chosen, one)))

    # ---------------------------------------------------------- what you put there

    def _change(self, page: Covered, offer: Offer) -> None:
        """You want something else for it, or you give something else. That is possible 5 minutes after the last time."""
        if fixed := self.stall.fixed(offer):
            self.says.emit(f"You can change it in {lasting(fixed)}", "A price stays for at least 5 minutes.", False)
            return
        if not self._ready():
            return
        about = dict(about=offer.about, number=offer.number, amount=offer.amount, signs=offer.signs, buying=offer.buying)
        if offer.buying:
            self._start(page, Sale(offer.item, 1 if offer.beequip else MANY, wants=self._given(offer), **about))
        else:
            most = 1 if offer.beequip else max(offer.amount, self._left(offer.item) + offer.amount)
            worn = self._which(offer.item, offer.about) if offer.beequip else None
            self._start(page, Sale(offer.item, most, worn and worn.place, wants=offer.wants, **about))

    def _which(self, item: str, about: tuple, used: tuple[Yours, ...] = ()) -> Yours | None:
        """The one of your own beequips with this on it."""
        all_ = self._mine.having().beequips
        return next((one for one in all_ if one.name == item and one not in used and same_beequip(one.sold, about)), None)

    def _given(self, offer: Offer) -> tuple[Part, ...]:
        """What you give for it, as far as you still have that. Of a beequip it's known which one it is then."""
        found, used = [], ()
        for part in offer.wants:
            worn = self._which(part.name, part.about, used) if part.beequip else None
            if worn or not part.beequip:
                used += (worn,)
                found.append(part._replace(bee=worn and worn.place))
        return tuple(found)

    def _left(self, item: str) -> int:
        """How many of a sticker you have, without the ones that you sell already."""
        return (self._mine.album.book or {}).get(item, 0) - self.stall.for_sale(item)

    def _add(self, page: Covered, what: Beequip | Sticker | None, buying: bool) -> None:
        """You clicked on New offer. With something open at the left it's about that. When you don't have it, you can only buy it."""
        if not self._ready():
            return
        name, unsold = what.name if what else "", self.stall.unsold(self._mine.having())
        buying = buying or bool(name) and name not in unsold.book and all(one.name != name for one in unsold.beequips)
        there = next((one for one in self.stall.yours if one.buying and one.item == name and one.sticker), None)
        if buying and there:  # you can want a sticker only once
            self._change(page, there)
        else:
            self._start(page, Sale(name, buying=buying))

    def _choose(self, page: Covered, fits: list[Yours], question: str, nothing: str, then: Callable[[Yours], None]) -> None:
        """One of your own beequips. When there is only one, that's the one."""
        if not fits:
            self.says.emit(nothing, INSPECT, False)
            return
        if len(fits) == 1:
            then(fits[0])
            return
        if page not in self._choosing:
            choosing = self._choosing[page] = Choosing()
            choosing.closed.connect(lambda: page.cover(None))
            choosing.chosen.connect(lambda one: (page.cover(None), self._then(one)))
        self._then = then
        self._choosing[page].start(fits, question)
        page.cover(self._choosing[page], "Search a bonus or a bee")

    def _sell(self, page: Covered, one: Icon | Yours) -> None:
        """You clicked on Sell, on one of your own cards. When there is nothing left to sell, you see that it's in the Market already."""
        name = one.sticker.name if isinstance(one, Icon) else one.name
        left = self._left(name) if isinstance(one, Icon) else self._beequips.to_sell(one)
        if self._account.person and left <= 0:
            self.pages[self.YOURS].show_yours(name, buying=False)
            self.section.tabs.go(self.YOURS)
            self.opened.emit()
        elif self._ready():
            self._start(page, Sale(name) if isinstance(one, Icon) else Sale(name, bee=one.place, about=one.sold))

    def _start(self, page: Covered, sale: Sale) -> None:
        if page not in self._selling:
            selling = self._selling[page] = Selling()
            selling.closed.connect(lambda: page.cover(None))
            selling.ready.connect(lambda sale: self._send(page, sale))
        having = self._mine.having()
        self._selling[page].start(sale, having, self.stall.unsold(having))
        page.cover(self._selling[page], "Search an item")

    def _send(self, page: Covered, sale: Sale) -> None:
        if not self._account.person:
            return
        if sale.number and self._is_there(sale):
            page.cover(None)  # you didn't change anything, so nobody has to hear that
            return
        self._selling[page].wait(True)
        if sale.offer:
            self.trades.answer(sale.offer, gives=sale.price)
        else:
            cloud.sell(self._account.person, sale, self._tell)

    def _is_there(self, sale: Sale) -> bool:
        """Whether it's in the Market like this already."""
        this = sale.number, sale.about, sale.amount, sale.signs, tuple(part._replace(bee=None) for part in sale.wants)
        return any((one.number, one.about, one.amount, one.signs, one.wants) == this for one in self.stall.yours)

    def _answered(self, right: Callable[[Sale], bool]) -> Covered | None:
        """The page where you still see this sale. By now you can have closed it."""
        page = next((page for page, one in self._selling.items() if one.busy and right(one.sale)), None)
        if page:
            self._selling[page].wait(False)
        return page

    def _on_offer_sent(self, good: bool) -> None:
        """What you offered went to the seller, or not."""
        page = self._answered(lambda sale: sale.offer is not None)
        if page and good:
            page.cover(None)
        if not good:  # it can have another price by now, or be gone
            self.look(newest=True)

    def on_offered(self, sale: Sale | None, left: int = 0, why: str = "", out: int = 0) -> None:
        """Cloudflare did it. Without a sale you unlisted something, or listed it again. With `left` it isn't there yet: that is how many
        seconds it still takes, and `why` says what that is for."""
        self._again.clear()
        if sale:
            page = self._answered(lambda one: one is sale)
            if page:
                page.cover(None)
                if page in self.pages and not sale.number:
                    page.show_yours(sale.item, sale.buying)
        if left:
            because = "you unlisted it" if why == "unlisted" else "a trade of it went wrong"
            self.says.emit(f"It's in the Market in {lasting(time.time() + left)}", f"Because {because} just now.", True)
        elif sale:
            self.says.emit("Your offer is changed" if sale.number else f"{sale.item} is in the Market", "", True)
        self._yours_changed()

    def on_not_offered(self, sale: Sale | None, why: str, out: int = 0) -> None:
        """`out` is what you wanted to unlist, and that is still there."""
        self._again.clear()
        if sale:
            self._answered(lambda one: one is sale)
        elif out:
            self._out.discard(out)
            self.stall.put_back(out)
            self._renew()
        self.says.emit(*NO.get(why, self.trades.explain(why)), False)
        self._yours_changed()
