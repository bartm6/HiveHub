"""Trades: somebody answers a listing in the Market. That is the buyer when it's for sale, and the seller when somebody wants to
have it. This says what you see of that, and brings both of you to the same server of the game.

What the states mean is in worker/tables.js. Every time that something changes, all of your trades come again over the line
(line.py). After a yes, both have two minutes to click Join. Nobody goes anywhere before both did that. Then the buyer goes to
the server of the seller, or else the seller to the one of the buyer. When neither is possible, or when there is no room, both
go to a server that is almost empty.

What happens when somebody doesn't answer, doesn't come or says no to their own price is for Cloudflare to say (worker/rules.js).
This only shows that, with how much time there is, and it says it before you click.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from typing import Callable, NamedTuple

from PySide6.QtCore import QEvent, QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from . import cloud, servers
from .account import Account
from .market import Offer, Part, Standing, lasting, moment, read_offer
from .popup import Line, Popup, Says

log = logging.getLogger(__name__)

LATER = 10 * 60  # seconds that a message stays away
BACK = 5 * 60  # and that it asks whether you want to go back to your own server
ANSWER, TOGETHER, TRADE = 5 * 60, 2 * 60, 15 * 60  # the times in worker/rules.js. Here they only say how full the bar is
PATIENCE = 75  # seconds for Roblox to open
LATE = 10 * 60  # and so many more, because sometimes Roblox updates itself first
MOVES = 3  # so many times it opens Roblox by itself for one trade. After that you have to click

# The buttons in the messages: what they do, what is on them and how they look
YES, NOT, NOT_NOW, OK = ("yes", "Yes", "green"), ("no", "No", "red"), ("later", "Later", "light"), ("later", "OK", "green")
JOIN, TRY_AGAIN, STOP, UNDO = ("join", "Join", "green"), ("join", "Try again", "green"), ("stop", "Stop", "red"), ("undo", "Back", "light")
GO, ANOTHER, DONE = ("go", "Join", "green"), ("again", "Try again", "light"), ("done", "Done", "green")
IS_DONE, NOT_DONE = ("done", "Yes", "green"), ("not done", "No", "red")
ENDS = "no", "late", "stopped", "gone", "missed", "failed", "done"  # the states in which it's over
# What comes first in the messages. 0 is your trade at this moment, and at HOME it asks whether you want to go back
PLACES = {"join": 1, "joined": 1, "check": 1, "hold": 2, **dict.fromkeys(ENDS, 2), "meeting": 4, "asked": 5, "apart": 6}
HOME = 3
NO = {  # what Cloudflare says, and what that means
    "sold": ("That isn't in the Market anymore", "Somebody else was faster, or it was unlisted."),
    "changed": ("The price is different now", "Look at it again."),
    "said no": ("You heard no already", "You can ask it again tomorrow."),
    "too many": ("You're waiting for 10 people already", "Stop with one of those first."),
    "not yours": ("You don't have that anymore", "Press Inspect hive, so that HiveHub knows what you have now."),
    "too few stars": ("That one isn't good enough", "They want more stars or other bonuses."),
    "unknown": ("This beequip can't be sold yet", "HiveHub doesn't know one of its bonuses."),
    "twice": ("That went wrong twice today", "You can ask the same player again tomorrow."),
    "gone": ("That trade is over", ""),
    "too often": ("That goes too fast", "Try it again in a minute."),
}
CLOSED = "The Market can't be reached now", "Try it again later."


class Trade(NamedTuple):
    number: int
    selling: bool  # you are the one who sells
    asked: bool  # you answered the listing. So the other one put it there, and says yes or no
    state: str
    server: str  # where to meet
    name: str  # of the other one
    username: str
    online: bool  # whether the other one has HiveHub open
    rep: int
    goods: Offer
    offered: bool = False  # the buyer offers something else than what the seller asked
    asks: tuple[Part, ...] = ()  # and that is what the seller asked
    until: float | None = None  # when the time is over to say yes or no, to click Join, or to say whether it's done
    ends: float | None = None  # and when the whole trade has to be done. Both start when you are both there
    joined: bool = False  # you clicked Join
    ready: bool = False  # and the other one did
    here: bool = False  # the other one is in that server
    again: bool = False  # you try it in another server
    said: str = ""  # who says that it's done: "me" or "other"
    fault: str = ""  # by who it went wrong: "me", "other", "both" or "nobody"
    times: int = 0  # so many times in a row that happened by you, with the same thing

    @property
    def stage(self) -> str:
        """The state, but a yes can be a few things: you aren't both there (apart), you have to click Join (join), you did and the
        other one didn't (joined), or the time is over (hold). And in a meeting you can have said that it's done (told), or the
        other one did that (check)."""
        if self.state == "meeting" and self.said:
            return "told" if self.said == "me" else "check"
        if self.state != "yes":
            return self.state
        return "apart" if self.until is None else "hold" if time.time() >= self.until else "joined" if self.joined else "join"

    @property
    def who(self) -> str:
        return self.name if self.name.lower() == self.username.lower() else f"{self.name} (@{self.username})"

    @property
    def first(self) -> str:
        """For when you want to do something else."""
        return f"First {'answer' if self.stage == 'asked' else 'finish your trade with'} {self.name}"


def read_trade(said: dict) -> Trade | None:
    """What Cloudflare says about it, or None when this version of the app doesn't know something in it."""
    try:
        goods = read_offer({**said, "id": said["offer"], "seller": 0 if said["me"] == "seller" else said["other"]})
        if not goods:
            return None
        selling = said["me"] == "seller"
        about = str(said["name"]), str(said["username"]), bool(said["online"]), int(said["rep"]), goods
        state = bool(said["asked"]), str(said["state"]), str(said["server"] or "")
        listing = said.get("asks") and read_offer({**said, **said["asks"], "id": said["offer"], "seller": 0})
        times = (None if said.get(name) is None else time.time() + float(said[name]) for name in ("left", "ends"))
        together = *times, *(bool(said.get(name)) for name in ("joined", "ready", "here", "again")), *(str(said.get(name) or "") for name in ("said", "fault"))
        price = bool(said.get("offered")), tuple(listing.price) if listing else ()
        return Trade(int(said["id"]), selling, *state, *about, *price, *together, int(said.get("times") or 0))
    except (LookupError, TypeError, ValueError):
        log.warning("There is a trade that can't be read: %.200s", said)
        return None


@dataclass
class _Trip:
    """You are going to the server of a trade, or are there."""

    number: int  # of that trade
    server: str = ""
    how: str = "looking"  # for a server, then opening, and after that there or failed
    visit: bool = False  # the other one plays there
    again: bool = False  # it was another server before
    moves: int = 0  # so many times Roblox was opened for it
    since: float = 0.0  # when Roblox started to go there
    stayed: bool = False  # you were there already
    full: bool = False  # you couldn't get in there, so it has to be another one
    why: tuple[str, str] = "", ""  # when it failed


class Trades(QObject):
    says = Signal(str, str, bool)  # a message for in the window with two lines, and whether that is good news
    changed = Signal()
    answered = Signal(bool)  # whether what you said last went well

    def __init__(self, account: Account, game, tell: Callable[..., None]) -> None:
        super().__init__()
        self._account, self._game, self._tell = account, game, tell
        self.all: list[Trade] = []
        self.standing = Standing()  # how you stand in the Market
        self.popup = Popup(game)
        self.popup.clicked.connect(self._on_click)
        self._shown: Trade | None = None  # what the message is about
        self._listed: list[int] = []  # the numbers of what all messages are about, in the same order as in the list
        self._chosen: int | None = None  # the one that you clicked there
        self._busy = False  # Cloudflare has to answer
        self._later: dict[tuple, float] = {}  # messages that you don't want to see now, and until when
        self._sure: tuple[int, str] | None = None  # it asks whether you really want to say this about that one
        self._denied: set[int] = set()  # you said that it's done, and the other one said that it isn't
        self._joined: set[int] = set()  # where you clicked Join. Only for those HiveHub opens Roblox by itself
        self._trip: _Trip | None = None
        self._looked: set[tuple] = set()  # the meetings where it looked whether you are there already
        self._home = ""  # the server that you were in before the trade
        self._until = 0.0  # it asks whether you want to go back there until then
        self._done = False  # you just said that a trade is done
        self._answered: tuple[Offer, bool] | None = None  # the listing that you just answered, and whether you gave what they ask
        self._paused = self._listens = False
        self._clock = QTimer(self, interval=5000)
        self._clock.timeout.connect(self._show)
        self._clock.start()
        self._alarm = QTimer(self, singleShot=True)  # when the time to click Join is over
        self._alarm.timeout.connect(self._on_time)

    # ---------------------------------------------------------- what there is

    def on_trades(self, trades: list) -> None:
        before = {one.number: one for one in self.all}
        self.all = [self._same_time(one, before.get(one.number)) for one in map(read_trade, trades) if one]
        told = {one.number for one in before.values() if one.stage == "told"} | self._denied
        self._denied = {one.number for one in self.all if one.stage == "meeting"} & told
        self._joined &= {one.number for one in self.all if one.stage != "told"}
        self._looked -= {(one.number, one.server) for one in self.all if one.stage == "told"}
        if self._trip and not any(one.number == self._trip.number and one.stage in ("meeting", "check") for one in self.all):
            self._trip = None
        self._listen()
        self._look_where_you_are()
        self._follow()
        self._on_time()

    @staticmethod
    def _same_time(one: Trade, before: Trade | None) -> Trade:
        """Cloudflare counts in whole seconds. When it's the same time as before, the clock in the message shouldn't jump."""
        if not before or (before.state, before.again) != (one.state, one.again):
            return one
        times = ((name, getattr(before, name), getattr(one, name)) for name in ("until", "ends"))
        return one._replace(**{name: old for name, old, new in times if old and new and abs(new - old) < 2})

    def _on_time(self) -> None:
        """Something changed, or the time of a trade is over."""
        ends = [one.until - time.time() for one in self.all if one.stage in ("join", "joined")]
        if ends:
            self._alarm.start(max(0, math.ceil(1000 * min(ends))))
        self.changed.emit()
        self._show()

    def _look_where_you_are(self) -> None:
        """HiveHub can start again in the middle of a trade."""
        for one in self.all:
            if not self._trip and one.stage == "meeting" and (one.number, one.server) not in self._looked:
                self._looked.add((one.number, one.server))
                if one.server and servers.here() == one.server:
                    self._trip = _Trip(one.number, one.server, how="there", stayed=True)

    def asking(self, offer: Offer) -> Trade | None:
        """When you answered this listing already."""
        return next((one for one in self.all if one.asked and one.goods.number == offer.number), None)

    def _with_somebody(self, besides: Trade | None = None) -> str:
        """The name of who you are trading with at this moment."""
        now = (one for one in self.all if one.stage == "meeting")
        return next((one.name for one in now if not besides or one.number != besides.number), "")

    @property
    def waits(self) -> str:
        """What you have to do in time, before the macro can take the game. Or nothing."""
        in_time = lambda one: one.stage in ("join", "joined", "meeting") or (one.stage == "asked" and one.until and not one.asked)
        return next((one.first for one in sorted(self.all, key=self._place) if in_time(one)), "")

    def waits_for(self, offer: Offer) -> bool:
        """Whether somebody gives your price for this listing, or you agreed with them already. Unlisting it is the same as saying no
        to that. So first you see that message."""
        for one in sorted(self.all, key=self._place):
            if not one.asked and one.goods.number == offer.number and one.state in ("asked", "yes") and self._cost(one, "stop"):
                self._later.pop(self._name_of(one), None)
                self._chosen = one.number
                self.says.emit(one.first, "Unlisting it now is the same as saying no.", False)
                self._show()
                return True
        return False

    def pause(self, paused: bool) -> None:
        """No messages on top of the game while the macro looks at it, and the game has to stay where it is. As long as you can't see
        them, other people see that you're away, so that you don't have to answer them in time."""
        if paused != self._paused and self._account.person:
            self._mention({"say": "away" if paused else "back"})
        self._paused = paused
        self._listen()
        self._follow()
        self._show()

    def _listen(self) -> None:
        """After you missed something, you're away until you click something in HiveHub."""
        listens = self.standing.away and not self._paused
        if listens != self._listens:
            self._listens = listens
            app = QApplication.instance()
            app.installEventFilter(self) if listens else app.removeEventFilter(self)

    def eventFilter(self, _, event) -> bool:
        if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress) and self._listens:
            self.standing = self.standing._replace(away=False)
            self._listen()
            self._mention({"say": "back"})
        return False

    def close(self) -> None:
        self.standing = Standing()
        self._listen()
        self._clock.stop()
        self._alarm.stop()
        self._trip = None
        self.popup.say(None)

    # ---------------------------------------------------------- the messages

    def _show(self) -> None:
        found = [] if self._paused else self._messages()
        number = lambda one: one.number if one else 0  # without a trade it asks whether you want to go back
        self._shown, says = next(((one, says) for one, says in found if number(one) == self._chosen), found[0] if found else (None, None))
        found.sort(key=lambda one: number(one[0]))  # so that they don't change places
        self._listed = [number(one) for one, _ in found]
        if self._chosen not in self._listed:
            self._chosen = None
        lines = [self._line(one, says) for one, says in found] if len(found) > 1 else []
        self.popup.say(says, self._busy, lines, self._listed.index(number(self._shown)) if lines else 0)

    def _messages(self) -> list[tuple[Trade | None, Says]]:
        """Everything that there is to say now, the most important first."""
        found = []
        for one in sorted(self.all, key=self._place):
            if self._later.get(self._name_of(one), 0) < time.time() and (says := self._about(one)):
                found.append((one, says))
        return found if found and self._place(found[0][0]) < HOME else self._about_home() + found

    def _place(self, one: Trade) -> int:
        if self._trip and self._trip.number == one.number:
            return 0
        return 1 if one.stage == "asked" and one.until else PLACES.get(one.stage, 9)  # what has to be done in time comes first

    @staticmethod
    def _name_of(one: Trade) -> tuple:
        """For a message that comes later. With something new it's another message."""
        return one.number, one.stage, one.online, one.ready, bool(one.until)

    def _line(self, one: Trade | None, says: Says) -> Line:
        """How that message looks in the list."""
        if not one:
            return Line(says.title)
        busy = self._trip is not None and self._trip.number == one.number
        next_one = "Comes after this trade" if self._with_somebody(one) else "Busy with another trade"
        words = {
            "asked": " + ".join(part.words for part in one.goods.price), "join": "Click Join", "joined": "Has to click Join", "hold": "On hold",
            "apart": next_one if one.online else "Isn't online now", "meeting": "Your trade now" if busy else "Waits for you", "check": "Is it done?",
            "no": "Said no", "stopped": "Stopped the trade", "gone": "It's gone", "done": "The trade is done",
            "late": "Didn't answer" if one.asked else "You missed it", "missed": "It didn't go through", "failed": "It didn't go through",
        }[one.stage]  # fmt: skip
        return Line(one.name, words, one.goods.item, one.online, says.until)

    @staticmethod
    def _with(one: Trade, title: str, words: str, *buttons: tuple[str, str, str]) -> Says:
        """With what both of you give."""
        return Says(title, words, buttons, one.goods, one.selling, one.who, one.online, one.rep)

    def _about(self, one: Trade) -> Says | None:
        """With how much time there is for that."""
        going = self._trip is not None and self._trip.number == one.number and one.stage == "meeting"
        says = self._ask_first(one) or (self._about_trip(one) if going else self._about_stage(one))
        whole = {"asked": ANSWER, "check": ANSWER, "join": TOGETHER, "joined": TOGETHER, "hold": TRADE, "meeting": TRADE}.get(one.stage)
        until = one.ends if whole == TRADE else one.until
        return says._replace(until=until, whole=whole) if says and until and whole else says

    def _ask_first(self, one: Trade) -> Says | None:
        """You said no or stop, and that isn't for free."""
        if not self._sure or self._sure[0] != one.number:
            return None
        what = self._sure[1]
        if cost := self._cost(one, what):
            return Says("Are you sure?", cost, ((what, "Say no" if what == "no" else "Stop", "red"), UNDO))
        self._sure = None  # something else happened in the meantime
        return None

    def _cost(self, one: Trade, what: str) -> str:
        """What it means when you say no or stop now. Nothing when that is fine."""
        by_you = one.stage in ("join", "joined") or (one.stage == "hold" and not one.joined)
        third = (self.standing.missed if one.asked else one.times) >= 2  # in a row
        first = "This is your own price. When you say no" if what == "no" else "When you stop now"
        if one.asked and (by_you or (one.stage == "meeting" and third)):
            cost = f"{first}, you can't ask anybody else for {'a day' if third else '15 minutes'}."
        elif not one.asked and (by_you or one.stage == "meeting" or (one.stage in ("asked", "apart") and not one.offered)):
            cost = f"{first}, {self._yours(one)} is out of the Market {'until you list it again' if third else 'for 15 minutes'}."
        else:
            return ""
        last = "a month without selling or buying" if self.standing.warnings >= 4 else f"warning {self.standing.warnings + 1} of 5"
        return f"{cost} It's the third time in a row, so that is also {last}." if third else cost

    @staticmethod
    def _yours(one: Trade) -> str:
        return f"your {one.goods.item}" if one.selling else f"your offer for {one.goods.item}"

    def _about_stage(self, one: Trade) -> Says | None:
        name, other = one.name, self._with_somebody(one)
        match one.stage:
            case "asked" if not one.asked:
                wish = "made you an offer" if one.offered else "wants to buy this" if one.selling else "wants to sell you this"
                if (first := self._promised(one)) and not one.offered:
                    return self._with(one, f"{name} {wish} too", f"You agreed on this with {first} already. When that doesn't work out, {name} is next.", OK)
                words = "This is your own price. Say yes before the time is over." if one.until else ""
                return self._with(one, f"{name} {wish}", words, YES, NOT, *(() if one.until else (NOT_NOW,)))._replace(instead_of=one.asks)
            case "join":
                title = f"{name} is ready" if one.ready else f"{name} said yes!" if one.asked else f"Trade with {name} now?"
                words = f"{'Click Join, and' if one.ready else 'When you both click Join,'} HiveHub brings you to the same server."
                if one.again:
                    title, words = f"{name} wants to try it again", "Click Join, and HiveHub brings you both to another server."
                return self._with(one, title, words, JOIN, STOP)
            case "joined":
                return Says(f"Waiting for {name}", f"{name} has to click Join too. You don't go anywhere before that.", (STOP,))
            case "hold":
                again = "You still agree on the price, so you can try it again." if one.online else f"And {name} is not online now."
                return Says("The trade is on hold", f"{self._not_ready(one)} {again}", (TRY_AGAIN, NOT_NOW, STOP) if one.online else (OK, STOP))
            case "apart" if not one.online:
                return Says(f"{name} isn't online now", "You both get a message when you're both there.", (OK, STOP))
            case "apart":
                after = f"your trade with {other}" if other else "that other trade"
                return Says(f"{name} is {'next' if other else 'busy'}", f"You both get a message when {after} is done.", (OK, STOP))
            case "meeting":
                words = f"{name} says that it isn't done yet." if one.number in self._denied else "Go to the same server. You leave the one that you're in now."
                return self._with(one, f"{name} is waiting for you", words, GO, DONE[:2] + ("light",), STOP)
            case "check":
                return self._with(one, "Is the trade done?", f"{name} says that it is. Is that right?", IS_DONE, NOT_DONE)
        return self._about_end(one)

    def _promised(self, one: Trade) -> str:
        """The name of who you agreed with already on this listing. The others who want it wait for that."""
        return next((other.name for other in self.all if other.goods.number == one.goods.number and other.ends and other.number != one.number), "")

    @staticmethod
    def _not_ready(one: Trade) -> str:
        """Who didn't click Join. When it's over, that is by who it went wrong."""
        mine, theirs = (one.fault in ("me", "both"), one.fault in ("other", "both")) if one.fault else (not one.joined, not one.ready)
        return f"{'You both' if mine and theirs else 'You' if mine else one.name} didn't click Join in time."

    def _about_trip(self, one: Trade) -> Says:
        trip, name = self._trip, one.name
        match trip.how:
            case "looking":
                return Says("Looking for a server\u2026", "One that is almost empty, for both of you.", (STOP,))
            case "opening":
                both = "There was no room, so you both go to another server." if trip.again else "You both go to a server that is almost empty."
                return Says("Opening Roblox\u2026", f"You go to the server of {name}." if trip.visit else both, (STOP,))
            case "failed":
                return Says(*trip.why, (("go", "Try again", "green"), STOP))
        if one.here:
            words = f"{name} says that it isn't done yet." if one.number in self._denied else "Send a trade request in the game, and look well at what is in it."
            return self._with(one, f"Trade with {name}", words, DONE, ANOTHER, STOP)
        title, first = ("is coming to you", "Stay in this server.") if trip.stayed else ("is on the way", "You're in the right server.")
        return self._with(one, f"{name} {title}", f"{first} When {name} is there, send a trade request in the game.", DONE, ANOTHER, STOP)

    def _about_home(self) -> list[tuple[None, Says]]:
        if not self._home:
            return []
        self._until = self._until or time.time() + BACK
        if time.time() >= self._until:
            self._home = ""
            return []
        title = "The trade is done!" if self._done else "Back to your own server?"
        return [(None, Says(title, "You can go back to the server where you were before.", (("back", "Go back", "green"), ("stay", "Stay here", "light"))))]

    def _about_end(self, one: Trade) -> Says | None:
        name, item, after = one.name, one.goods.item, self._after(one)
        no = after or f"You can't {'sell' if one.selling else 'buy'} {item} for that now." + " Try another offer." * one.offered
        late = f"You didn't answer {name} in time. {after}"
        failed = f"You didn't trade within 15 minutes. {after}" + " Did you trade after all? Then unlist it." * (not one.asked)
        ends = {
            "no": (f"{name} said no", no),
            "late": (f"{name} didn't answer", after) if one.asked else (f"You missed {name}", late),
            "stopped": (f"{name} stopped the trade", f"{self._not_ready(one)} {after}" if one.fault in ("me", "both") else after or f"It was about {item}."),
            "gone": (f"{item} is gone", f"{name} doesn't {'want' if one.selling else 'sell'} it now."),
            "missed": ("The trade didn't go through", f"{self._not_ready(one)} {after}"),
            "failed": ("The trade didn't go through", failed),
            "done": ("The trade is done!", f"{name} says that it's done."),
        }
        if one.stage not in ends:
            return None
        title, words = ends[one.stage]
        away = " Other people see that you're away, until you click something in HiveHub." * (self.standing.away and one.stage in ("late", "missed"))
        return Says(title, (words + away).strip(), (("seen", "OK", "green"),))

    def _after(self, one: Trade) -> str:
        """What it means for you that it went wrong."""
        now, standing, item = time.time(), self.standing, one.goods.item
        if not one.fault:
            return ""
        if one.asked:
            if one.fault in ("me", "both") and standing.wait > now:
                return f"You can't ask anybody else for {lasting(standing.wait)}."
            return f"{item} is out of the Market now." if one.fault != "me" else ""
        if standing.locked > now:
            return f"You had 5 warnings, so you can't sell or buy until {moment(standing.locked)}."
        yours, out = f"Y{self._yours(one)[1:]}", standing.about(one.goods.number)
        if not out:
            return f"{yours} is still in the Market."
        return f"{yours} is out of the Market {f'for {lasting(out.back)}' if out.back else 'until you list it again'}."

    # ---------------------------------------------------------- what you do

    def answer(self, offer: Offer, **more) -> None:
        """You want to buy what is in this listing, or to sell what somebody wants there. `more` is what you give, or which beequip
        that you sell. See askFor() in worker/trades.js."""
        self._answered = offer, "gives" not in more
        letter = {"offer": offer.number, "amount": offer.amount, "signs": offer.signs, "wants": [part.letter() for part in offer.wants], **more}
        self._ask(lambda: letter, "answered")

    def say(self, trade: Trade, what: str) -> None:
        sure, self._sure = self._sure == (trade.number, what), None
        if what == "go":
            self._go(trade, clicked=True)
        elif what == "join":
            self._join(trade)
        elif what in ("no", "stop") and not sure and self._cost(trade, what):
            self._sure = trade.number, what
            self._chosen = trade.number
        elif what == "undo":
            pass  # you're not sure
        elif what == "later":
            self._later[self._name_of(trade)] = time.time() + (LATER if trade.state == "asked" else 24 * 3600)
        else:
            self._done = what == "done" or (what == "seen" and trade.state == "done")
            if what == "again":
                self._joined.add(trade.number)
            self._ask(lambda: {"trade": trade.number, "say": what}, "said")
            if what == "seen":
                self.all = [one for one in self.all if one.number != trade.number]
                self.changed.emit()
        self._show()

    def _join(self, trade: Trade) -> None:
        """You're ready. When you're in a server where the other one can come to you, that goes with it."""
        self._joined.add(trade.number)
        playing = self._game.find()
        self._ask(lambda: {"trade": trade.number, "say": "join", "server": servers.here() if playing else ""}, "said")

    def _on_click(self, part: str) -> None:
        if part == "more":
            self.popup.more()
        elif part.startswith("show:"):
            self._chosen = self._listed[int(part.removeprefix("show:"))]
            self._show()
        elif part in ("back", "stay"):
            if part == "back":
                self._open(self._home)
            self._home = ""
            self._show()
        elif self._shown:
            self.say(self._shown, part)

    def _ask(self, letter: Callable[[], dict], then: str) -> None:
        """Tells what is in `then` when Cloudflare did it, or "not_said"."""
        person, self._busy = self._account.person, True

        def go() -> None:
            try:
                cloud.trade(person, letter())
            except cloud.NoAnswer as problem:
                self._no(person, problem)
            else:
                self._tell(then)

        threading.Thread(target=go, name="trade", daemon=True).start()

    def _no(self, person, problem: cloud.NoAnswer) -> None:
        log.info("That trade didn't work: %s", problem)
        self._tell("not_said", why=problem.why)
        if isinstance(problem, cloud.KeyEnded):
            self._tell("key_ended", person=person)

    def on_answered(self) -> None:
        self._busy = False
        offer, their_price = self._answered
        if offer.online:
            words = "They have 5 minutes to answer." if their_price else "You hear it when there is an answer."
            self.says.emit(f"{offer.name} gets a message now", words, True)
        else:
            self.says.emit(f"{offer.name} isn't online now", "They get your message when they're back.", True)
        self.answered.emit(True)
        self._show()

    def on_said(self) -> None:
        self._busy = False
        self._show()

    def explain(self, why: str) -> tuple[str, str]:
        """Two lines about why Cloudflare says no."""
        if why == "wait":
            return "You have to wait", f"You didn't come to a trade. You can ask again in {lasting(self.standing.wait)}."
        if why == "locked":
            return "You can't sell or buy now", f"You had 5 warnings. You can again on {moment(self.standing.locked)}."
        return NO.get(why, CLOSED)

    def on_not_said(self, why: str) -> None:
        self._busy = False
        self.says.emit(*self.explain(why), False)
        self.answered.emit(False)
        self._show()

    # ---------------------------------------------------------- to the same server

    def _follow(self) -> None:
        """Both of you clicked Join, so it's known where to go. That can change, when the other one couldn't get in there."""
        if self._paused:
            return
        for one in self.all:
            trip = self._trip
            if one.stage != "meeting" or not one.joined or one.number not in self._joined or (trip and trip.number != one.number):
                continue
            if not trip:
                self._go(one)
            elif one.server and one.server != trip.server:
                if trip.moves < MOVES:
                    self._go(one)
                else:
                    trip.how, trip.why = "failed", (f"{one.name} is in another server now", "Do you want to go there too?")

    def _go(self, trade: Trade, clicked: bool = False) -> None:
        """To the server of this trade. When there is none, or when you couldn't get in there, this finds one that is almost empty.
        The other one looks for one too then, and Cloudflare says which one of them was first."""
        before, person = self._trip if self._trip and self._trip.number == trade.number else None, self._account.person
        lost = before and before.full and before.server == trade.server
        server = "" if lost else trade.server
        again = bool(before and before.how != "looking" and not clicked)
        moves = before.moves if before and not clicked else 0
        trip = self._trip = _Trip(trade.number, server, "opening" if server else "looking", bool(server) and trade.here and not again, again, moves)

        def go() -> None:
            home = servers.here()
            try:
                if not server:
                    picked = servers.quiet(home if trade.again else "")
                    if trip is not self._trip:  # you stopped already
                        return
                    letter = {"trade": trade.number, "say": "meet", "server": picked, "was": trade.server or None}
                    trip.server = str(cloud.trade(person, letter)["server"])
            except servers.NoServer as problem:
                log.info("Roblox didn't give its servers: %s", problem)
                trip.how, trip.why = "failed", ("Roblox didn't give its servers", "Try it again in a minute.")
                self._tell("said")
            except cloud.NoAnswer as problem:
                trip.how, trip.why = "failed", NO.get(problem.why, CLOSED)
                self._no(person, problem)
            else:
                self._tell("meet", trip=trip, home=home, clicked=clicked)

        threading.Thread(target=go, name="trade", daemon=True).start()

    def on_meet(self, trip: _Trip, home: str, clicked: bool = False) -> None:
        """It's known where to go. When you aren't there yet, Roblox has to go there now. `home` is where you are."""
        if trip is not self._trip:
            return
        moved = lambda one: one.number == trip.number and one.server != trip.server
        self.all = [one._replace(server=trip.server, here=False) if moved(one) else one for one in self.all]
        if home == trip.server and not clicked:
            trip.how, trip.stayed = "there", True
            self._show()
            return
        if home != trip.server:
            self._home, self._until = self._home or home, 0.0
        after = trip.since = time.time()
        trip.how, trip.moves = "opening", trip.moves + 1
        self._open(trip.server)
        self._show()

        def go() -> None:
            for seconds in (PATIENCE, LATE):
                at = servers.arrival(after, seconds, lambda: trip is self._trip, servers.FULL if home else servers.STARTS)
                awake = at != "" or servers.awake(after)
                self._tell("arrived", trip=trip, at=at, awake=awake)
                if awake:
                    break

        threading.Thread(target=go, name="trip", daemon=True).start()

    def on_arrived(self, trip: _Trip, at: str | None, awake: bool = True) -> None:
        """Roblox says in its log where you are now. Nothing when you aren't anywhere, and None when it can't be known. Without
        `awake` Roblox didn't even open yet."""
        if trip is not self._trip:
            return
        where = at if at else "nothing" if at == "" else "something unknown"
        log.info("Wanted to go to server %s, and came in %s after %.0f seconds", trip.server, where, time.time() - trip.since)
        trade = next((one for one in self.all if one.number == trip.number), None)
        if at in (None, trip.server):
            trip.how = "there"
            if at:
                self._mention({"trade": trip.number, "say": "here", "server": at})
        elif not awake:
            trip.how, trip.why = "failed", ("Roblox didn't open that server", "Maybe it updates itself first.")
        else:
            trip.full = True
            if trade and trip.moves < MOVES:
                self._go(trade)
            else:
                trip.how, trip.why = "failed", ("You couldn't get in that server", "Maybe it's full by now.")
        self._show()

    def _mention(self, letter: dict) -> None:
        """Something that is nice to know for other people. When it doesn't work, everything can go on."""
        person = self._account.person

        def go() -> None:
            try:
                cloud.trade(person, letter)
            except cloud.NoAnswer as problem:
                log.info("Cloudflare didn't hear %s: %s", letter["say"], problem)

        threading.Thread(target=go, name="trade", daemon=True).start()

    @staticmethod
    def _open(server: str) -> None:
        QDesktopServices.openUrl(QUrl(servers.link(server)))
