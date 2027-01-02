"""Buying something: the messages on top of the game, and going to the same server. With a pretend Cloudflare and Roblox."""
import io
import json
import threading
import time

import pytest
import websocket
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from waiting import over, settle, until

from hivehub import cards, cloud, files, line, listings, market, popup, roblox, selling, servers, trades

FOLLOW = line.Line.follow  # the real one, because the windows of the tests don't have that
ME = roblox.Person("4815", "Zoë", "zoe_bees", b"", "my key")
ONE, TWO, HOME = (f"{n * 8}-7305-47c7-9d91-99c28a68b336" for n in "123")
ANTLERS = {"Potential": "5/5", "Modifiers": ["+13% Convert Amount", "+Ability: Focus"], "Waxes": 0, "WaxKinds": []}


def offer(number, item, signs=1, wants=(), seller=99, name="Bob", about=None, amount=1, buying=False):
    price = dict(amount=amount, signs=signs, wants=[list(one) for one in wants])
    return dict(id=number, item=item, about=about, **price, age=60, seller=seller, name=name, username=name.lower(), rep=2, buying=buying)


HIS, HERS = offer(1, "Reindeer Antlers", 10, about=ANTLERS), offer(2, "Moai", 2, [("Kazoo", 1)], 4815, "Zoë", amount=3)
SIGNS = {"Book": {"Leo Star Sign": 8, "Aries Star Sign": 4, "Moai": 3}, "Stack": {}}


def wear(row, name, stars, *bonuses, bee="Rad"):
    """Somebody in the first column who wears this."""
    return {"Column": 1, "Row": row, "Bee": bee, "Level": 9, "Beequip": name, "Potential": f"{stars}/5", "Modifiers": [*bonuses], "Waxes": 0, "WaxKinds": []}


def on(bee):
    return {name: bee[name] for name in ANTLERS}


def trade(state, me="seller", server=None, number=7, online=True, name="Bob", age=1, goods=None, asked=None, offered=False, asks=None, **more):
    """`asked` is whether you answered the listing. That is the buyer, but not when somebody wanted to buy it. In `more` can be
    everything that is in `together`, see tradesOf() in worker/trades.js."""
    goods, asked = goods or (HERS if me == "seller" else HIS), me == "buyer" if asked is None else asked
    about = {name: goods[name] for name in ("item", "about", "amount", "signs", "wants")}
    who = dict(other=99, name=name, username="bob_the_bee", online=online, rep=5)
    together = {"left": None, "ends": None, "joined": False, "ready": False, "here": False, "again": False, "said": None, "fault": None, "times": 0, **more}
    return dict(id=number, me=me, asked=asked, state=state, server=server, age=age, **together, **who, offer=goods["id"], offered=offered, asks=asks, **about)


def meeting(server=None, me="buyer", **more):
    """You both clicked Join."""
    return trade("meeting", me, server, **{"left": 60, "ends": 800, "joined": True, "ready": True, **more})


def out(goods, left=900, why="no", times=1):
    """One of your own listings that isn't in the Market now."""
    return {**goods, "left": left, "why": why, "times": times}


class World:
    """Cloudflare says yes to everything, and Roblox goes where it has to go."""

    def __init__(self, window, patch) -> None:
        self.window, self.trades, self.letters, self.opened = window, window.shop.trades, [], []
        self.no: cloud.NoAnswer | None = None  # when it doesn't
        self.meet = None  # the server that the other one picked already
        self.quiet, self.here, self.arrives = [ONE, TWO], HOME, lambda server: server
        self.awake = True  # Roblox doesn't have to update itself first
        patch.setattr(cloud, "trade", self._trade)
        patch.setattr(servers, "quiet", self._quiet)
        patch.setattr(servers, "here", lambda: self.here)
        patch.setattr(servers, "awake", lambda after: self.awake)
        patch.setattr(servers, "arrival", self._arrival)
        patch.setattr(trades.QDesktopServices, "openUrl", lambda page: self.opened.append(page.toString()))

    def _trade(self, person, letter):
        assert person == ME
        self.letters.append(letter)
        if self.no:
            raise self.no
        return {"id": 1, "server": self.meet or letter.get("server")}

    def _arrival(self, after, seconds, wanted, full):
        at = self.arrives(self.opened[-1].split("=")[-1])
        self.here = self.here if at is None else at
        return at

    def _quiet(self, besides=""):
        self.quiet = [one for one in self.quiet if one != besides]
        if not self.quiet:
            raise servers.NoServer("nothing")
        return self.quiet.pop(0)

    def have(self, *rows):
        """You collect your data, and your account has that too."""
        window = self.window
        window._playing, window._new = True, True
        for row in rows:
            window._on_row(row)
        window._on_finished("done", "", "")
        window.mine.saved = 1
        window.notice.lines = ()

    def says(self, *trades, **you):
        """What comes over the line."""
        self.window._on_trades(ME, list(trades), you)
        QApplication.processEvents()

    @property
    def title(self):
        return self.trades.popup.says.title if self.trades.popup.isVisible() else None

    @property
    def buttons(self):
        return [part for part, _, _ in self.trades.popup.says.buttons] if self.trades.popup.isVisible() else []

    @property
    def words(self):
        return self.trades.popup.says.words

    @property
    def lines(self):
        """What is in the list, and which one of those you see."""
        popup = self.trades.popup
        return [(one.title, one.words) for one in popup.lines], popup.at

    def later(self, patch, seconds):
        """So many seconds from now."""
        now = time.time()
        patch.setattr(trades.time, "time", lambda: now + seconds)
        self.trades._alarm.timeout.emit()
        QApplication.processEvents()

    def click(self, part):
        card = self.trades.popup
        card.grab()
        where = next(shape for name, shape in reversed(card._spots) if name == part).boundingRect().center()
        QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=where.toPoint())
        self.settle()

    def settle(self):
        settle("trade", "trip")


def put(window, version, offers, online=()):
    """What Cloudflare answers about the Market."""
    window._on_market({"version": version, "offers": offers, "online": [int(one) for one in online]})


@pytest.fixture
def world(window, monkeypatch):
    here = World(window, monkeypatch)
    window._login = object()
    window._on_logged_in(window._login, ME)
    put(window, 1, [HIS, HERS], {"99"})
    return here


def written_on(card):
    words = []
    with pytest.MonkeyPatch.context() as patch:
        for place in (cards, popup, market, selling):
            patch.setattr(place, "write", lambda p, text, *_, **__: words.append(text))
        card.grab()
    return words


# ---------------------------------------------------------- the message


def test_somebody_wants_to_buy_something(world):
    assert world.title is None
    world.says(trade("asked"))
    assert world.title == "Bob wants to buy this" and world.buttons == ["yes", "no", "later"]
    words = written_on(world.trades.popup)
    assert words.index("You give:") < words.index("You get:") < words.index("Moai") < words.index("2 Star Signs") < words.index("Kazoo")
    assert {"3 of them", "Bob (@bob_the_bee)", "5"} < set(words)
    world.click("yes")
    assert world.letters == [{"trade": 7, "say": "yes"}]
    world.says(trade("asked", number=8))
    world.click("no")
    world.click("no")  # it asks whether you're sure
    assert world.letters[1:] == [{"trade": 8, "say": "no"}]
    world.says()
    assert world.title is None


def test_it_does_not_take_the_keyboard(world):
    flags = world.trades.popup.windowFlags()
    for one in (Qt.WindowType.WindowDoesNotAcceptFocus, Qt.WindowType.WindowStaysOnTopHint, Qt.WindowType.FramelessWindowHint, Qt.WindowType.Tool):
        assert flags & one == one
    assert world.trades.popup.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def test_later(world, monkeypatch):
    world.says(trade("asked"))
    world.click("later")
    assert world.title is None and world.letters == []
    world.says(trade("asked"), trade("asked", number=8, name="Eve"))  # but somebody else can ask something
    assert world.title == "Eve wants to buy this"
    world.says(trade("asked"))
    assert world.title is None
    now = time.time()
    monkeypatch.setattr(trades.time, "time", lambda: now + trades.LATER + 1)
    world.trades._clock.timeout.emit()
    assert world.title == "Bob wants to buy this"


def test_not_while_the_macro_plays(world):
    """It looks at the game and clicks in it, so nothing can be on top of that."""
    world.window._go()
    world.says(trade("asked"))
    assert world.title is None
    world.window._on_finished("done", "", "")
    assert world.title == "Bob wants to buy this"


def test_how_it_ended(world):
    for state, title in (("no", "Bob said no"), ("stopped", "Bob stopped the trade"), ("gone", "Reindeer Antlers is gone"), ("done", "The trade is done!")):
        world.says(trade(state, "buyer"))
        assert world.title == title and world.buttons == ["seen"]
        world.click("seen")
        assert world.letters[-1] == {"trade": 7, "say": "seen"} and world.title is None


def test_who_is_not_there(world):
    world.says(trade("yes", online=False))
    assert world.title == "Bob isn't online now" and world.buttons == ["later", "stop"]
    world.click("later")
    assert world.title is None
    world.says(trade("yes", left=120))  # and here he is
    assert world.title == "Trade with Bob now?" and world.buttons == ["join", "stop"]
    world.says(trade("asked", "buyer"))  # you only wait then
    assert world.title is None


def test_cloudflare_says_no(world):
    world.says(trade("asked"))
    for why, words in (("gone", "That trade is over"), ("too often", "That goes too fast"), ("", "The Market can't be reached now"), ("something new", "The Market can't be reached now")):
        world.no = cloud.NoAnswer("no", why)
        world.click("yes")
        assert world.window.notice.lines[0] == words and world.title == "Bob wants to buy this"
    world.no = cloud.KeyEnded("no")
    world.click("yes")
    assert world.window.account.person is None and world.title is None


def test_only_one_click(world, monkeypatch):
    wait = threading.Event()
    monkeypatch.setattr(cloud, "trade", lambda person, letter: (world.letters.append(letter), wait.wait(10), {})[2])
    world.says(trade("asked"))
    card = world.trades.popup
    card.grab()
    where = next(shape for name, shape in card._spots if name == "yes").boundingRect().center().toPoint()
    for _ in range(3):
        QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=where)
        card.grab()
    wait.set()
    world.settle()
    assert len(world.letters) == 1


def test_another_message_while_you_press_a_button(world):
    """That yes isn't for what is there by the time that you let go of it."""
    card = world.trades.popup
    world.says(trade("asked", number=8, name="Eve"))
    card.grab()
    where = next(shape for name, shape in card._spots if name == "yes").boundingRect().center().toPoint()
    QTest.mousePress(card, Qt.MouseButton.LeftButton, pos=where)
    assert world.letters == []  # like every button it waits until you let go
    world.says(trade("asked", number=9))
    card.grab()
    QTest.mouseRelease(card, Qt.MouseButton.LeftButton, pos=where)
    world.settle()
    assert world.title == "Bob wants to buy this" and world.letters == []


def test_something_from_a_newer_version(world):
    world.says(trade("asked", goods={**HERS, "item": "New Sticker"}), {"id": 3}, trade("something else", number=9), trade("asked", number=10))
    assert [one.number for one in world.trades.all] == [9, 10] and world.title == "Bob wants to buy this"


def test_somebody_else_logged_in(world):
    world.says(trade("asked"))
    world.window._on_trades(roblox.Person("99", "Bob", "bob", b"", "his key"), [])  # too late
    assert world.title == "Bob wants to buy this"
    world.window._on_left(ME)
    world.window.account.put(None)
    world.window._save_account()
    assert world.title is None


@pytest.mark.parametrize("scaling", [1.0, 1.5])
@pytest.mark.parametrize("wide, high", [(816, 638), (1920, 1080), (3840, 2160)])
def test_it_is_on_the_game(world, monkeypatch, wide, high, scaling):
    game, places = world.trades.popup._game, []
    monkeypatch.setattr(type(game), "area", lambda self: (0, 0, wide, high))
    monkeypatch.setattr(type(game), "scale", lambda self: scaling)
    monkeypatch.setattr(type(game), "cover", lambda self, window, *place, hidden=True: places.append((place, hidden)))
    much = {**HERS, "item": "x2 Convert Speed Voucher", "wants": [["Peppermint Antennas", 99], ["Kazoo", 1], ["Moai", 2], ["Brown Cub Skin", 5]], "signs": 9999}
    asks = trade("asked", goods=much, name="A very long name that somebody has")
    for some in ([asks], [trade("yes", left=100)], [trade("no", "buyer")], [{**asks, "id": number} for number in range(10, 30)]):
        world.says(*some)
        world.window.grab()
        world.trades.popup.grab()
        (left, top, across, down), hidden = places[-1]
        assert not hidden and left > wide * 0.5 and top >= 0 and left + across <= wide and top + down <= high, places[-1]
        assert abs(down / across - world.trades.popup.room()[1] / 461) < 0.01


# ---------------------------------------------------------- to the same server


def link(server):
    return f"roblox://experiences/start?placeId=1537690962&gameInstanceId={server}"


def test_you_both_click_join(world):
    """Nobody goes anywhere before that. Then it goes by itself, and here the buyer goes to the seller."""
    world.says(trade("yes", "buyer", left=118))
    assert world.title == "Bob said yes!" and world.buttons == ["join", "stop"] and "1:58" in written_on(world.trades.popup)
    world.click("join")
    assert world.letters == [{"trade": 7, "say": "join", "server": HOME}] and world.opened == []
    world.says(trade("yes", "buyer", left=110, joined=True))
    assert world.title == "Waiting for Bob" and world.buttons == ["stop"] and "1:50" in written_on(world.trades.popup) and world.opened == []
    world.says(meeting(ONE, here=True))
    world.settle()
    assert world.opened == [link(ONE)] and world.letters[1:] == [{"trade": 7, "say": "here", "server": ONE}]
    assert world.title == "Trade with Bob" and world.buttons == ["done", "again", "stop"]
    words = written_on(world.trades.popup)
    assert words.index("Reindeer Antlers") < words.index("10 Star Signs") < words.index("13:20") and "You give:" in words
    world.says(meeting(ONE, here=True))  # and that happens only once
    world.settle()
    assert len(world.opened) == 1
    world.click("done")
    assert world.letters[-1] == {"trade": 7, "say": "done"}
    world.says(meeting(ONE, here=True, said="me"))
    assert world.title == "The trade is done!" and world.buttons == ["back", "stay"]
    world.click("back")
    assert world.opened == [link(ONE), link(HOME)] and world.title is None


def test_the_other_one_comes_to_you(world):
    world.says(trade("yes", left=100, ready=True))
    assert world.title == "Bob is ready"
    world.click("join")
    world.says(meeting(HOME, "seller"))
    world.settle()
    assert world.title == "Bob is coming to you" and world.buttons == ["done", "again", "stop"] and world.opened == []
    world.says(meeting(HOME, "seller", here=True))
    assert world.title == "Trade with Bob" and world.words == "Send a trade request in the game, and look well at what is in it."
    world.click("done")
    world.says()
    assert world.title is None and len(world.letters) == 2 and world.opened == []  # you didn't go anywhere


def test_where_you_play(world, monkeypatch):
    """When the game isn't open, nobody can come to you there."""
    monkeypatch.setattr(type(world.trades._game), "open", False)
    world.says(trade("yes", left=100))
    world.click("join")
    assert world.letters == [{"trade": 7, "say": "join", "server": ""}]


def test_only_when_you_clicked_join_here(world):
    """HiveHub can be open on two computers, or start again. Then it doesn't suddenly take you out of the game."""
    for joined in (True, False):  # an old app doesn't know that you have to click it
        world.says(meeting(ONE, joined=joined))
        world.settle()
        assert world.title == "Bob is waiting for you" and world.buttons == ["go", "done", "stop"] and world.opened == []
    world.click("go")
    assert world.opened == [link(ONE)] and world.title == "Bob is on the way" and world.buttons == ["done", "again", "stop"]
    world.says(trade("stopped", "buyer"))
    assert world.title == "Bob stopped the trade"
    world.click("seen")
    world.says()
    assert world.title == "Back to your own server?"
    world.click("stay")
    assert world.title is None and len(world.opened) == 1


def join(world, **more):
    """You click Join, and the other one did that too."""
    world.says(trade("yes", more.get("me", "buyer"), left=100, ready=True))
    world.click("join")
    world.letters.clear()
    world.says(meeting(**more))
    world.settle()


def test_neither_can_come_to_the_other(world):
    """Then you both go to a server that is almost empty. Both look for one, and the first one counts."""
    join(world, server=None)
    assert world.letters == [{"trade": 7, "say": "meet", "server": ONE, "was": None}, {"trade": 7, "say": "here", "server": ONE}]
    assert world.opened == [link(ONE)] and world.title == "Bob is on the way"
    world.says(meeting(ONE, here=True))
    assert world.title == "Trade with Bob" and len(world.opened) == 1


def test_the_other_one_found_a_server_first(world):
    world.meet = TWO
    join(world, server=None)
    assert world.letters[0]["server"] == ONE and world.opened == [link(TWO)]


def test_you_do_not_wait_when_the_other_one_found_a_server(world, monkeypatch):
    """Roblox can be slow with its list. And it can even be the server where you are."""
    wait = threading.Event()
    for i, server in enumerate((TWO, HOME)):
        with monkeypatch.context() as patch:
            patch.setattr(servers, "quiet", lambda besides: (wait.wait(10), ONE)[1])
            world.here = HOME
            world.says(trade("yes", "buyer", left=100, ready=True, number=i))
            world.click("join")
            world.says(meeting(number=i))
            assert world.title == "Looking for a server\u2026"
            world.says(meeting(server, number=i))
            until(lambda: world.title in ("Bob is on the way", "Bob is coming to you"))
            wait.set()
            world.settle()
            wait.clear()
            assert world.opened == [link(TWO)] and world.title == ("Bob is on the way", "Bob is coming to you")[i]
            assert not [one for one in world.letters if one["say"] == "meet"]


def test_that_server_is_full(world):
    """Then it takes another one by itself, and the other one hears that."""
    world.arrives = lambda server: "" if server == HOME[::-1] else server
    join(world, server=HOME[::-1], here=True)
    assert world.letters == [{"trade": 7, "say": "meet", "server": ONE, "was": HOME[::-1]}, {"trade": 7, "say": "here", "server": ONE}]
    assert world.opened == [link(HOME[::-1]), link(ONE)] and world.title == "Bob is on the way"
    world.says(meeting(ONE))
    world.click("done")
    world.says()
    world.click("back")
    assert world.opened[-1] == link(HOME)  # and not to something in between


def test_roblox_goes_somewhere_else(world):
    """That server was closed just now, for example."""
    world.arrives = lambda server: HOME[::-1] if server == TWO else server
    join(world, server=TWO, here=True)
    assert [one["server"] for one in world.letters] == [ONE, ONE] and world.opened == [link(TWO), link(ONE)]


def test_the_other_one_could_not_get_in(world, monkeypatch):
    """So now you go to another server too."""
    wait = threading.Event()
    monkeypatch.setattr(servers, "arrival", lambda *_: (wait.wait(10), TWO)[1])
    join(world, me="seller", server=HOME)
    assert world.title == "Bob is coming to you" and world.opened == []
    world.says(meeting(TWO, "seller"))
    until(lambda: world.opened)
    assert world.title == "Opening Roblox\u2026" and world.words == "There was no room, so you both go to another server."
    wait.set()
    world.settle()
    assert world.opened == [link(TWO)] and world.letters == [{"trade": 7, "say": "here", "server": TWO}] and world.title == "Bob is on the way"


def test_it_does_not_go_on_forever(world):
    world.quiet = [ONE, TWO, HOME[::-1], ONE]
    world.arrives = lambda server: ""
    join(world, server=TWO)
    assert len(world.opened) == trades.MOVES and world.title == "You couldn't get in that server" and world.buttons == ["go", "stop"]
    world.arrives = lambda server: server
    world.click("go")
    assert world.opened[trades.MOVES :] == [link(HOME[::-1])] and world.title == "Bob is on the way"
    for i, server in enumerate((TWO, ONE, TWO, ONE)):  # and when the other one goes on and on
        world.says(meeting(server))
        world.settle()
    assert len(world.opened) == trades.MOVES + 3 and world.title == "Bob is in another server now" and world.buttons == ["go", "stop"]


def test_the_time_to_join(world, monkeypatch):
    """When you don't both click it in time, nobody goes anywhere, and you can try it again."""
    heard = []
    world.trades.changed.connect(lambda: heard.append(1))
    for joined, ready, words in ((True, False, "Bob didn't click Join in time."), (False, True, "You didn't click Join in time."), (False, False, "You both didn't click Join in time.")):
        with monkeypatch.context() as patch:
            world.says(trade("yes", left=30, ends=600, joined=joined, ready=ready))
            assert world.title != "The trade is on hold"
            heard.clear()
            world.later(patch, 31)
            assert world.title == "The trade is on hold" and world.words.startswith(words) and world.buttons == ["join", "later", "stop"] and heard
            assert "9:29" in written_on(world.trades.popup)  # so long you can still do that
    world.says(trade("yes", left=-10, ready=True))
    world.click("join")
    assert world.letters == [{"trade": 7, "say": "join", "server": HOME}]
    world.says(trade("yes", left=120, joined=True))
    assert world.title == "Waiting for Bob"
    world.says(trade("yes", left=-1, joined=True, online=False))
    assert world.words.endswith("Bob is not online now.") and world.buttons == ["later", "stop"]
    world.click("later")
    assert world.title is None
    world.says(trade("yes", left=-1, joined=True))
    assert world.title == "The trade is on hold"  # and now he is there again
    world.click("later")
    world.says(trade("yes", left=100, ready=True))
    assert world.title == "Bob is ready"


def test_the_clock_does_not_jump(world):
    """Cloudflare says it in whole seconds, and something else can change in the meantime."""
    until = lambda: world.trades.popup.says.until
    world.says(trade("yes", left=100))
    first = until()
    card = world.trades.popup
    card.grab()
    where = next(shape for name, shape in card._spots if name == "join").boundingRect().center().toPoint()
    QTest.mousePress(card, Qt.MouseButton.LeftButton, pos=where)
    world.says(trade("yes", left=101), trade("asked", number=8, name="Eve"))
    assert until() == first and len(world.lines[0]) == 2
    world.says(trade("yes", left=99))
    card.grab()
    QTest.mouseRelease(card, Qt.MouseButton.LeftButton, pos=where)
    world.settle()
    assert until() == first and world.letters == [{"trade": 7, "say": "join", "server": HOME}]  # and you can go on with your click
    world.says(trade("yes", left=120, ready=True))
    assert until() > first + 15  # but these are really two new minutes
    world.says(trade("yes", left=119, again=True))
    assert abs(until() - time.time() - 119) < 0.5  # and this is another time to click Join


def test_the_time_goes_by_itself(world):
    """Without a word from Cloudflare."""
    heard = []
    world.trades._clock.stop()
    world.says(trade("yes", left=1))
    assert world.title == "Trade with Bob now?"
    world.trades.changed.connect(lambda: heard.append(1))
    until(lambda: world.title == "The trade is on hold")
    assert heard  # the buttons in the Market change too


def test_one_trade_at_a_time(world):
    join(world, server=ONE, here=True)
    world.says(trade("yes", number=9, name="Kiwi"), trade("yes", number=10, name="Sam", online=False), meeting(ONE, here=True))
    assert world.title == "Trade with Bob"
    assert world.lines == ([("Bob", "Your trade now"), ("Kiwi", "Comes after this trade"), ("Sam", "Isn't online now")], 0)
    world.click("show:1")
    assert world.title == "Kiwi is next" and world.words == "You both get a message when your trade with Bob is done."
    world.says(trade("yes", number=9, name="Kiwi"))
    assert world.title == "Kiwi is busy" and world.words == "You both get a message when that other trade is done."
    world.says(meeting(ONE, said="me"), trade("yes", number=8, name="Eve", left=50))  # you said that this one is done
    world.click("join")
    assert world.letters[-1]["trade"] == 8


def test_the_next_one_waits_until_you_said_that_it_is_done(world):
    """When Bob says that, it's enough for Cloudflare to go on with Eve. But you answer Bob first, and after that it goes to her."""
    eve = dict(me="buyer", number=5, name="Eve")
    asks = meeting(ONE, here=True, said="other", left=290)
    join(world, server=ONE, here=True)
    world.says(trade("yes", left=100, ready=True, **eve), asks)
    assert world.title == "Is the trade done?" and world.lines[1] == 1
    world.click("show:0")
    world.click("join")
    assert world.letters[-1] == {"trade": 5, "say": "join", "server": ONE}
    world.click("show:1")
    world.says(meeting(TWO, **eve), asks)
    world.settle()
    assert world.opened == [link(ONE)] and world.title == "Is the trade done?"
    world.click("done")
    world.says(meeting(TWO, **eve))
    world.settle()
    assert world.opened == [link(ONE), link(TWO)] and world.title == "Eve is on the way"


def test_going_on_while_somebody_has_to_say_that_it_is_done(world):
    """You said it already, so you can go to the next one. What happens with that one is not about the one before it."""
    eve, told = dict(me="buyer", number=8, name="Eve"), meeting(ONE, here=True, said="me")
    join(world, server=ONE, here=True)
    world.says(told, trade("yes", left=100, ready=True, **eve))
    world.click("join")
    world.letters.clear()
    world.quiet, world.arrives = [HOME[::-1]], lambda server: "" if server == TWO else server  # there is no room with her
    world.says(told, meeting(TWO, **eve))
    world.settle()
    assert world.letters == [{"trade": 8, "say": "meet", "server": HOME[::-1], "was": TWO}, {"trade": 8, "say": "here", "server": HOME[::-1]}]
    assert {one.name: one.server for one in world.trades.all} == {"Bob": ONE, "Eve": HOME[::-1]}


def test_first_the_trade_and_then_the_macro(world):
    """They both need the game."""
    window = world.window
    finish = "First finish your trade with Bob"
    for one, words in ((trade("asked", left=200), "First answer Bob"), (trade("yes", left=100), finish), (trade("yes", left=90, joined=True), finish), (meeting(HOME, "seller"), finish)):
        world.says(one)
        window._go()
        assert not window._playing and window.notice.lines[0] == words
    world.says(trade("asked"), trade("yes", number=8, left=-5, joined=True), meeting(ONE, number=9, said="me"), trade("asked", "buyer", number=10, left=200))  # these can wait
    window._go()
    world.settle()
    assert window._playing and world.title is None and world.letters == [{"say": "away"}]  # so nobody waits for an answer now
    window._on_finished("done", "", "")
    world.settle()
    assert world.letters[1:] == [{"say": "back"}] and world.title == "The trade is on hold" and len(world.lines[0]) == 2


def test_roblox_is_slow(world, monkeypatch):
    """It updates itself first, for example. Then it can still come after HiveHub gave up."""
    there, looks = threading.Event(), []

    def arrival(after, seconds, wanted, full):
        looks.append((seconds, full))
        return "" if len(looks) == 1 else (there.wait(10), ONE)[1]

    monkeypatch.setattr(servers, "arrival", arrival)
    world.awake, world.here = False, ""
    world.says(trade("yes", "buyer", left=100, ready=True))
    world.click("join")
    world.says(meeting(ONE, here=True))
    until(lambda: world.title == "Roblox didn't open that server")
    assert world.buttons == ["go", "stop"]
    there.set()
    world.settle()
    assert world.title == "Trade with Bob" and looks == [(trades.PATIENCE, servers.STARTS), (trades.LATE, servers.STARTS)] and world.opened == [link(ONE)]


def test_roblox_does_not_give_its_servers(world):
    world.quiet = []
    join(world, server=None)
    assert world.title == "Roblox didn't give its servers" and world.opened == [] and world.buttons == ["go", "stop"]
    world.quiet, world.no = [ONE, TWO], cloud.NoAnswer("no", "")
    world.click("go")
    assert world.title == "The Market can't be reached now" and world.opened == []
    world.no = None
    world.click("go")
    assert world.title == "Bob is on the way" and world.opened == [link(TWO)]
    world.quiet = []
    world.says(trade("yes", "buyer", number=8, left=100))
    world.click("join")
    world.says(meeting(number=8))
    world.settle()
    assert world.title == "Roblox didn't give its servers"
    world.says(meeting(ONE, number=8))  # but the other one got them
    world.settle()
    assert world.opened[1:] == [link(ONE)] and world.title == "Bob is on the way"


def test_without_the_logs_of_roblox(world):
    world.here, world.arrives = "", lambda server: None
    join(world, server=ONE, here=True)
    assert world.title == "Trade with Bob" and world.letters == []  # it isn't sure that you're there
    world.says()
    assert world.title is None  # there is nowhere to go back to


def test_stopping_on_the_way(world, monkeypatch):
    wait = threading.Event()
    monkeypatch.setattr(servers, "arrival", lambda *_: (wait.wait(10), ONE)[1])
    world.says(trade("yes", "buyer", left=100, ready=True))
    world.click("join")
    world.says(meeting(ONE, here=True))
    until(lambda: world.opened)
    assert world.title == "Opening Roblox\u2026" and world.words == "You go to the server of Bob." and world.buttons == ["stop"]
    world.says(trade("stopped"))
    wait.set()
    world.settle()
    assert world.title == "Bob stopped the trade"


def test_stopping_before_there_is_a_server(world, monkeypatch):
    wait = threading.Event()
    monkeypatch.setattr(servers, "quiet", lambda besides: (wait.wait(10), ONE)[1])
    world.says(trade("yes", left=100, ready=True))
    world.click("join")
    world.says(meeting(me="seller"))
    assert world.title == "Looking for a server\u2026"
    world.trades.say(world.trades.all[0], "stop")
    assert world.title == "Are you sure?" and len(world.letters) == 1
    world.trades.say(world.trades.all[0], "stop")
    world.says()
    wait.set()
    world.settle()
    assert [one["say"] for one in world.letters] == ["join", "stop"] and world.opened == [] and world.title is None


def test_the_way_back_does_not_wait_forever(world, monkeypatch):
    """Because then you wouldn't see it when somebody wants something else."""
    join(world, server=TWO)
    world.says(trade("yes", "buyer", left=-5, ends=500), trade("asked", number=8, name="Eve"))
    assert world.title == "The trade is on hold" and len(world.lines[0]) == 2  # you can still do that, so you don't have to go back yet
    world.says(trade("asked", number=8, name="Eve"))
    assert world.title == "Back to your own server?" and world.lines == ([("Back to your own server?", ""), ("Eve", "2 Star Signs + Kazoo")], 0)
    world.later(monkeypatch, trades.BACK + 1)
    assert world.title == "Eve wants to buy this" and world.lines == ([], 0) and len(world.opened) == 1


def test_hivehub_starts_again_in_the_middle_of_it(world):
    world.here = ONE
    world.says(meeting(ONE, here=True))
    assert world.title == "Trade with Bob" and world.opened == []


def test_it_looks_only_once_where_you_are(world, monkeypatch):
    """Because that is in the log of Roblox, and that can be big."""
    looked = []
    monkeypatch.setattr(servers, "here", lambda: looked.append(HOME) or HOME)
    for server, times in ((ONE, 1), (ONE, 1), (TWO, 2), (TWO, 2)):
        world.says(meeting(server))
        assert len(looked) == times and world.opened == [] and world.title == "Bob is waiting for you"


# ---------------------------------------------------------- the list


def test_a_list_when_there_are_more(world):
    """At the right side. A click on somebody shows that one, and the others stay where they are."""
    world.says(trade("asked"))
    assert world.lines == ([], 0) and "Your trades (1)" not in written_on(world.trades.popup)
    alone = world.trades.popup.room()[1]
    three = trade("asked"), trade("asked", number=8, name="Eve", goods={**HERS, "signs": 5}, offered=True), trade("yes", number=9, name="Kiwi", left=65)
    world.says(*three)
    assert world.lines == ([("Bob", "2 Star Signs + Kazoo"), ("Eve", "5 Star Signs + Kazoo"), ("Kiwi", "Click Join")], 2)  # that one can't wait
    assert world.title == "Trade with Kiwi now?" and world.trades.popup.room()[1] > alone
    words = written_on(world.trades.popup)
    assert words[0] == "Your trades (3)" and words.index("Bob") < words.index("Eve") < words.index("Kiwi") < words.index("Trade with Kiwi now?") and "1:05" in words
    world.click("show:1")
    assert world.title == "Eve made you an offer" and world.lines[1] == 1 and world.letters == []
    world.says(*three, trade("asked", number=10, name="Sam"))
    assert world.title == "Eve made you an offer" and len(world.lines[0]) == 4  # what you look at stays there
    world.click("yes")
    assert world.letters == [{"trade": 8, "say": "yes"}]
    world.says(three[0], trade("yes", number=8, name="Eve", left=120), three[2])
    assert world.title == "Trade with Eve now?" and world.lines == ([("Bob", "2 Star Signs + Kazoo"), ("Eve", "Click Join"), ("Kiwi", "Click Join")], 1)
    world.click("join")
    world.says(three[0], trade("yes", number=8, name="Eve", left=119, joined=True), three[2])
    assert world.lines[0][1] == ("Eve", "Has to click Join")
    world.says(three[0], trade("asked", number=11, name="Sam"))
    assert world.title == "Bob wants to buy this" and world.lines[1] == 0
    world.click("later")
    assert world.title == "Sam wants to buy this" and world.lines == ([], 0)
    world.says()
    assert not world.trades.popup.isVisible() and world.trades.popup.room is not None


def test_a_long_list(world):
    """There is room for five of them. The mouse wheel or a click shows the others."""
    popup, names = world.trades.popup, [f"Player {i}" for i in range(1, 13)]
    world.says(*(trade("asked", number=20 + i, name=name) for i, name in enumerate(names)))
    seen = lambda: [one for one in written_on(popup) if one in names][:5]
    more = lambda: next(one for one in written_on(popup) if "more" in one)
    assert seen() == names[:5] and more() == "7 more below"
    world.click("more")
    assert seen() == names[5:10] and more() == "5 more above and 2 more below" and world.title == "Player 1 wants to buy this"
    world.click("show:6")
    assert world.title == "Player 7 wants to buy this" and seen() == names[5:10]
    world.click("more")
    assert seen() == names[7:] and more() == "7 more above"
    world.click("more")
    assert seen() == names[:5]

    def wheel(up):
        middle = QPointF(popup.rect().center())
        turned = QPoint(0, 120 if up else -120)
        QApplication.sendEvent(popup, QWheelEvent(middle, popup.mapToGlobal(middle), QPoint(), turned, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))

    for up, first in ((True, 0), (False, 1), (False, 2), (True, 1)):
        wheel(up)
        assert seen() == names[first : first + 5]
    for _ in range(20):
        wheel(False)
    assert seen() == names[7:]
    world.says(trade("asked", number=20, name=names[0]), trade("asked", number=21, name=names[1]))
    assert seen()[:2] == names[:2] and popup._from == 0
    world.says(*(trade("asked", number=20 + i, name=name) for i, name in enumerate(names[:9])), trade("yes", number=30, name=names[9], left=100))
    assert world.title == "Trade with Player 10 now?" and names[9] in seen()  # what you have to do now is always there


# ---------------------------------------------------------- the listings in the Market


def open_page(world, inside, name="", buying=False):
    """One of the tabs of the Market, with the listings of this. Gives the grid with those."""
    window = world.window
    window.tabs.go(3)
    window.shop.section.tabs.go(inside)
    page = window.shop.pages[inside]
    page.listings.kinds.go(int(buying))
    if inside == 2:  # your own
        return page.grid
    page.open(next((one for one in page.grid.items if getattr(one, "sticker", one).name == name), None))
    return page.listings.grid


def parts_of(grid, at=0):
    box = grid.places[at]
    return dict(grid.cards.parts(grid.items[at], box.width(), box.height()))


def press(world, grid, part, at=0):
    """Click this button of a listing."""
    where = parts_of(grid, at)[part].center() + grid.places[at].topLeft() - QPointF(0, grid.verticalScrollBar().value())
    QTest.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=where.toPoint())
    world.settle()


def test_buying(world, monkeypatch):
    world.have(SIGNS)
    window, grid = world.window, open_page(world, 1, "Reindeer Antlers")
    assert grid.items[0].offer.online and set(parts_of(grid)) == {"buy", "offer", "profile"}
    press(world, grid, "buy")
    assert world.letters == [{"offer": 1, "amount": 1, "signs": 10, "wants": []}] and window.notice.lines[0] == "Bob gets a message now"
    world.says(trade("asked", "buyer"))
    assert set(parts_of(grid)) == {"stop", "profile"}  # and next to that it says that you wait
    press(world, grid, "stop")
    assert world.letters[-1] == {"trade": 7, "say": "stop"}
    world.says(trade("yes", "buyer", online=False))
    assert set(parts_of(grid)) == {"stop", "profile"}
    world.says(trade("yes", "buyer", left=100, ready=True))
    press(world, grid, "join")
    assert world.letters[-1] == {"trade": 7, "say": "join", "server": HOME}
    world.says(trade("yes", "buyer", left=90, joined=True))
    assert set(parts_of(grid)) == {"stop", "profile"}
    with monkeypatch.context() as patch:
        world.later(patch, 91)
        assert set(parts_of(grid)) == {"join", "stop", "profile"}  # to try it again
    world.says(meeting(ONE))
    world.settle()
    press(world, grid, "go")
    assert world.opened == [link(ONE), link(ONE)]
    for who, words in (("me", "You said it's done"), ("other", "They say it's done")):
        world.says(meeting(ONE, said=who))
        assert set(parts_of(grid)) == {"profile"} and listings.Rows.buttons(grid.items[0])[0][0][1] == words
    world.says()
    put(window, 2, [HIS | {"signs": 11}, HERS], set())  # another price, and he closed HiveHub
    assert set(parts_of(grid)) == {"buy", "offer", "profile"} and grid.items[0].offer.signs == 11 and not grid.items[0].offer.online
    press(world, grid, "buy")
    assert world.letters[-1]["signs"] == 11 and window.notice.lines[0] == "Bob isn't online now"
    looked = []
    monkeypatch.setattr(cloud, "look", lambda version, tell, key="": looked.append(bool(key)))
    for why, words in (("sold", "That isn't in the Market anymore"), ("changed", "The price is different now"), ("said no", "You heard no already"), ("too many", "You're waiting for 10 people already")):
        world.no = cloud.NoAnswer("no", why)
        press(world, grid, "buy")
        assert window.notice.lines[0] == words
    assert looked == [True] * 4  # it can be old what you see, so it asks for what is there now


def test_only_what_you_can_pay(world):
    """Buy only works when you have what they ask, and enough of it."""
    window = world.window
    good = {"Potential": "4/5", "Modifiers": ["+25% Convert Amount"]}
    listed = [offer(1, "Lei", 12, about=ANTLERS), offer(3, "Lei", 13, about=ANTLERS), offer(4, "Lei", 0, [("Moai", 3)], about=ANTLERS), offer(5, "Lei", 2, [("Moai", 4), ("Kazoo", 1, good)], about=ANTLERS)]
    put(window, 2, listed, set())
    lacks = lambda: {row.offer.number: row.lacks for row in open_page(world, 1, "Lei").items}
    works = lambda: {row.offer.number for i, row in enumerate(grid.items) if "buy" in parts_of(grid, i)}
    grid = open_page(world, 1, "Lei")
    assert works() == {1, 3, 4, 5} and not any(lacks().values())  # nobody knows what you have
    press(world, grid, "buy")
    assert window.notice.lines == ("Press Inspect hive first", "Then HiveHub knows what you have.") and world.letters == []
    world.have(SIGNS, wear(1, "Kazoo", 4, "+24% Convert Amount"))
    assert lacks() == {1: (), 3: (0,), 4: (), 5: (1, 2)} and works() == {1, 4} and all("offer" in parts_of(grid, i) for i in range(4))
    window.grab()
    world.have(SIGNS | {"Book": {"Moai": 4, "Leo Star Sign": 2}}, wear(1, "Kazoo", 4, "+25% Convert Amount"))
    assert lacks() == {1: (0,), 3: (0,), 4: (), 5: ()} and works() == {4, 5}
    at = next(i for i, row in enumerate(grid.items) if row.offer.number == 5)
    press(world, grid, "buy", at)
    assert world.letters == [{"offer": 5, "amount": 1, "signs": 2, "wants": [["Moai", 4], ["Kazoo", 1, good]], "bees": [[1, 1]]}]
    world.have({"Book": {}, "Stack": {}}, wear(1, "Lei", 5))
    window._account = None
    put(window, 3, [offer(6, "Moai", 1, buying=True), offer(7, "Lei", 1, buying=True, about=good), offer(8, "Lei", 1, buying=True)], set())
    assert set(parts_of(open_page(world, 0, "Moai", buying=True))) == {"profile"}  # you can't sell what you don't have
    grid = open_page(world, 1, "Lei", buying=True)
    assert [("sell" in parts_of(grid, i)) for i in (0, 1)] == [True, False]


def test_what_you_have_is_different_now(world):
    """Inspect hive found something else. Then the buttons are right at once, also when nothing changed in the Market."""
    window, poor = world.window, {"Book": {"Leo Star Sign": 2}, "Stack": {}}
    put(window, 2, [offer(1, "Moai", 5), offer(2, "Moai", 1, buying=True)], set())
    world.have(poor)
    grid = open_page(world, 0, "Moai")
    assert set(parts_of(grid)) == {"offer", "profile"}
    world.have(SIGNS)
    assert set(parts_of(grid)) == {"buy", "offer", "profile"}
    window.tabs.go(0)  # and also when you look at something else
    world.have(poor)
    window.tabs.go(3)
    assert set(parts_of(grid)) == {"offer", "profile"}
    grid = open_page(world, 0, "Moai", buying=True)
    assert set(parts_of(grid)) == {"profile"}
    world.have(SIGNS)
    assert set(parts_of(grid)) == {"sell", "profile"}


def test_selling_a_sticker_for_a_beequip(world):
    """You get that one, so you don't have to choose one of your own or have one at all."""
    put(world.window, 2, [offer(3, "Moai", 0, [("Kazoo", 1, ANTLERS)], amount=2, buying=True)], {"99"})
    for bees in ([wear(1, "Lei", 1)], [wear(1, "Kazoo", 4), wear(2, "Kazoo", 5, bee="Shy")]):
        world.have(SIGNS, *bees)
        press(world, open_page(world, 0, "Moai", buying=True), "sell")
        assert [world.letters.pop()] == [{"offer": 3, "amount": 2, "signs": 0, "wants": [["Kazoo", 1, ANTLERS]]}] and world.letters == []
        assert world.window.notice.lines[0] == "Bob gets a message now"


def test_which_beequip_you_give(world):
    """When they ask for a beequip and you have more than one that is good enough."""
    window = world.window
    asks = [("Kazoo", 1, {"Potential": "3/5"}), ("Moai", 1), ("Kazoo", 1)]
    put(window, 2, [offer(1, "Moai", 1, asks)], {"99"})
    world.have(SIGNS, wear(1, "Kazoo", 1), wear(2, "Kazoo", 4, bee="Shy"), wear(3, "Kazoo", 5, bee="Rage"))
    grid = open_page(world, 0, "Moai")
    press(world, grid, "buy")
    choosing = window.shop._choosing[window.shop.pages[0]]
    bees = lambda: [own.one.bee for own in choosing.grid.items]
    assert choosing.isVisible() and bees() == ["Shy", "Rage"] and choosing.grid.bars[0][1].name == "Which Kazoo do you give?" and world.letters == []
    press(world, choosing.grid, "this", bees().index("Rage"))
    assert choosing.isVisible() and bees() == ["Rad", "Shy"]
    window.grab()
    press(world, choosing.grid, "this", bees().index("Rad"))
    assert not choosing.isVisible() and grid.isVisible() and world.letters[-1]["bees"] == [[1, 3], [1, 1]]
    press(world, grid, "buy")
    choosing.back.click()
    assert not choosing.isVisible() and len(world.letters) == 1
    world.have(SIGNS, wear(1, "Kazoo", 1), wear(2, "Kazoo", 4, bee="Shy"))
    press(world, grid, "buy")  # now there is nothing to choose
    assert world.letters[-1]["bees"] == [[1, 2], [1, 1]] and window.notice.lines[0] == "Bob gets a message now"
    world.have(SIGNS, wear(1, "Kazoo", 1), wear(2, "Kazoo", 4, bee="Shy"), wear(3, "Kazoo", 5, bee="Rage"))
    press(world, grid, "buy")
    world.have(SIGNS, wear(1, "Lei", 1))  # by the time that you choose one, you don't have any of them anymore
    press(world, choosing.grid, "this")
    assert not choosing.isVisible() and len(world.letters) == 2 and window.notice.lines[0] == "You don't have that anymore"


def test_your_own_price(world):
    """Who gives what you ask doesn't wait forever, and saying no isn't for free. That is said before you do it."""
    world.says(trade("asked", left=290))
    assert world.title == "Bob wants to buy this" and world.buttons == ["yes", "no"] and world.words == "This is your own price. Say yes before the time is over."
    assert "4:50" in written_on(world.trades.popup) and world.trades.popup.says.whole == trades.ANSWER
    cost = "This is your own price. When you say no, your Moai is out of the Market "
    third = "until you list it again. It's the third time in a row, so that is also "
    for times, warnings, words in ((0, 0, "for 15 minutes."), (1, 4, "for 15 minutes."), (2, 1, third + "warning 2 of 5."), (2, 4, third + "a month without selling or buying.")):
        world.says(trade("asked", left=280, times=times), warnings=warnings)
        world.click("no")
        assert world.title == "Are you sure?" and world.words == cost + words and world.buttons == ["no", "undo"] and "4:40" in written_on(world.trades.popup)
        world.click("undo")
        assert world.title == "Bob wants to buy this" and world.letters == []
    world.click("no")
    world.says(trade("yes", number=9, name="Kiwi", left=100), trade("asked", left=270))  # it stays there when something else happens
    assert world.title == "Are you sure?"
    world.click("no")
    assert world.letters == [{"trade": 7, "say": "no"}]
    world.says(trade("asked", number=8, left=200, goods={**HERS, "buying": True}, me="buyer", asked=False))
    world.click("no")
    assert "your offer for Moai is out of the Market" in world.words
    world.says(trade("asked", number=8, goods={**HERS, "buying": True}, me="buyer", asked=False))  # and he closed HiveHub before you did it
    assert "your offer for Moai is out of the Market" in world.words
    world.click("undo")
    assert world.title == "Bob wants to sell you this" and world.buttons == ["yes", "no", "later"] and world.words == ""
    world.says(trade("asked", number=8, offered=True, asks={"signs": 9, "wants": []}))  # to another price you can always say no
    world.click("no")
    assert world.letters[1:] == [{"trade": 8, "say": "no"}]


def test_it_does_not_ask_that_again(world):
    """When something else happened, it's not about that anymore."""
    world.says(trade("yes", left=100, ends=800))
    world.click("stop")
    assert world.title == "Are you sure?"
    world.says(trade("yes", left=-5, ends=700, joined=True))
    assert world.title == "The trade is on hold"
    world.says(meeting(ONE, "seller"))
    assert world.title == "Bob is waiting for you" and world.letters == []


def test_are_you_sure_is_about_one_of_them(world):
    world.says(trade("asked", left=290), trade("asked", number=8, name="Eve", goods={**HERS, "id": 5}, left=280))
    for number, name in ((0, "Bob"), (1, "Eve"), (0, "Bob")):
        world.click(f"show:{number}")
        assert world.title == f"{name} wants to buy this"
        world.click("no")
        assert world.title == "Are you sure?" and world.letters == []


def test_somebody_else_wants_it_too(world):
    """You agreed with one of them already, so you don't have to say anything to the other one."""
    eve = {"number": 8, "name": "Eve"}
    world.says(trade("yes", left=60, ends=800), trade("asked", **eve))
    world.click("show:1")
    assert world.title == "Eve wants to buy this too" and world.buttons == ["later"]
    assert world.words == "You agreed on this with Bob already. When that doesn't work out, Eve is next."
    world.click("later")
    assert world.title == "Trade with Bob now?" and world.lines == ([], 0) and world.letters == []
    world.says(trade("asked", **eve, left=300))  # Bob didn't come
    assert world.title == "Eve wants to buy this" and world.buttons == ["yes", "no"]
    world.says(trade("yes", left=60, ends=800), trade("asked", number=9, name="Eve", offered=True, asks={"signs": 9, "wants": []}))
    world.click("show:1")
    assert world.title == "Eve made you an offer" and world.buttons == ["yes", "no", "later"]
    world.says(trade("yes", left=60, ends=800), trade("asked", number=10, name="Eve", goods={**HERS, "id": 5}))  # you have another one for sale
    world.click("show:1")
    assert world.title == "Eve wants to buy this" and world.buttons == ["yes", "no", "later"]


def test_what_has_to_be_done_in_time_comes_first(world):
    world.says(trade("no", "buyer"), trade("asked", number=8, name="Eve", left=200))
    assert world.title == "Eve wants to buy this"
    world.says(trade("no", "buyer"), trade("asked", number=8, name="Eve"))
    assert world.title == "Bob said no"


def test_stopping_is_not_for_free(world):
    out_ = "When you stop now, your Moai is out of the Market for 15 minutes."
    you = "When you stop now, you can't ask anybody else for 15 minutes."
    third = "When you stop now, you can't ask anybody else for a day. It's the third time in a row, so that is also warning 2 of 5."
    for one, words, about in (
        (trade("yes", left=100, ends=800), out_, {}), (trade("yes", left=90, ends=790, joined=True), out_, {}), (trade("yes", left=-5, ends=700, ready=True), out_, {}),
        (trade("yes", "buyer", left=100, ends=800), you, {}), (trade("yes", "buyer", left=-5, ends=700), third, {"missed": 2, "warnings": 1}),
        (meeting(ONE, "seller"), out_, {}), (trade("yes", online=False), out_, {}), (meeting(ONE), third, {"missed": 2, "warnings": 1}),
    ):  # fmt: skip
        world.says(one, **about)
        world.click("stop")
        assert world.title == "Are you sure?" and world.words == words and world.buttons == ["stop", "undo"] and world.letters == []
        world.click("undo")
    # The other one didn't come, you aren't both there yet, it was another price, or you only answered it. Then nothing happens to you
    fine = trade("yes", left=-5, ends=700, joined=True), trade("yes", "buyer", left=-5, ends=700, joined=True), trade("yes", "buyer", online=False)
    for i, one in enumerate((*fine, trade("yes", online=False, offered=True, asks={"signs": 9, "wants": []}), meeting(ONE))):
        world.says(one)
        world.click("stop")
        assert len(world.letters) == i + 1 and world.letters[-1] == {"trade": 7, "say": "stop"}


def test_trying_it_in_another_server(world):
    join(world, server=ONE, here=True)
    assert world.opened == [link(ONE)] and world.title == "Trade with Bob"
    world.click("again")
    assert world.letters[-1] == {"trade": 7, "say": "again"}
    world.says(trade("yes", "buyer", left=119, ends=600, joined=True, again=True))
    assert world.title == "Waiting for Bob" and world.lines == ([], 0)  # and not whether you want to go back
    world.says(meeting(again=True))
    world.settle()
    assert world.opened == [link(ONE), link(TWO)] and world.title == "Bob is on the way"  # you go there by yourself, and not to the same one
    world.says(trade("yes", "buyer", left=100, ends=500, ready=True, again=True))  # and now he wants another one
    assert world.title == "Bob wants to try it again" and world.words == "Click Join, and HiveHub brings you both to another server." and world.buttons == ["join", "stop"]


def test_trying_it_again_after_hivehub_started_again(world):
    world.here = ONE
    world.says(meeting(ONE, here=True))
    assert world.title == "Trade with Bob" and world.opened == []
    world.click("again")
    world.says(trade("yes", "buyer", left=100, ends=500, joined=True, again=True))
    world.says(meeting(again=True))  # Bob clicked Join too
    world.settle()
    assert world.opened == [link(TWO)]


def test_done_without_an_answer(world):
    """Bob said that it's done, and you didn't say that it isn't."""
    join(world, server=ONE, here=True)
    world.says(trade("done", "buyer"))
    assert world.title == "The trade is done!" and world.words == "Bob says that it's done." and world.buttons == ["seen"]
    world.click("seen")
    world.says()
    assert world.title == "The trade is done!" and world.buttons == ["back", "stay"]


def test_is_it_done(world):
    """You both have to say that. As long as you don't, it isn't sure."""
    join(world, server=ONE, here=True)
    world.here = ""  # when Roblox doesn't say where you are, HiveHub still knows it
    world.says(meeting(ONE, here=True, said="other", left=290))
    assert world.title == "Is the trade done?" and world.words == "Bob says that it is. Is that right?" and world.buttons == ["done", "not done"]
    assert "4:50" in written_on(world.trades.popup)
    world.click("not done")
    assert world.letters[-1] == {"trade": 7, "say": "not done"}
    world.says(meeting(ONE, here=True))
    assert world.title == "Trade with Bob" and world.buttons == ["done", "again", "stop"]
    world.here = ONE
    world.click("done")
    world.says(meeting(ONE, here=True, said="me"), trade("yes", number=8, name="Eve", left=100))
    assert world.title == "Trade with Eve now?"  # you can go on with somebody else
    world.says(meeting(ONE, here=True, said="me"))
    assert world.title == "The trade is done!"
    for more in ((), (trade("asked", number=8, name="Eve"),)):  # also when something else happens after that
        world.says(meeting(ONE, here=True), *more)
        assert world.title == "Trade with Bob" and world.words == "Bob says that it isn't done yet."
    world.click("done")
    world.says(meeting(ONE, here=True, said="me"))
    world.click("back")
    assert world.opened == [link(ONE), link(HOME)] and world.title is None
    world.here = HOME
    world.says(meeting(ONE, here=True))
    world.settle()
    assert len(world.opened) == 2 and world.title == "Bob is waiting for you" and world.words == "Bob says that it isn't done yet."  # it doesn't take you away from there
    world.click("go")
    assert world.opened[2:] == [link(ONE)] and world.title == "Trade with Bob"


ENDS = {  # how it ended, and what it says then: the title, and the words
    ("seller", "late", "me", 900, 1): ("You missed Bob", "You didn't answer Bob in time. Your Moai is out of the Market for 15 minutes."),
    ("seller", "missed", "me", None, 0): ("The trade didn't go through", "You didn't click Join in time. Your Moai is out of the Market until you list it again."),
    ("seller", "missed", "other", 0, 0): ("The trade didn't go through", "Bob didn't click Join in time. Your Moai is still in the Market."),
    ("seller", "missed", "both", 300, 2): ("The trade didn't go through", "You both didn't click Join in time. Your Moai is out of the Market for 5 minutes."),
    ("seller", "failed", "nobody", 900, 1): ("The trade didn't go through", "You didn't trade within 15 minutes. Your Moai is out of the Market for 15 minutes. Did you trade after all? Then unlist it."),
    ("seller", "stopped", "other", 0, 0): ("Bob stopped the trade", "Your Moai is still in the Market."),
    ("seller", "stopped", "nobody", 0, 0): ("Bob stopped the trade", "Your Moai is still in the Market."),
    ("seller", "stopped", "me", 900, 1): ("Bob stopped the trade", "You didn't click Join in time. Your Moai is out of the Market for 15 minutes."),
    ("seller", "stopped", None, 0, 0): ("Bob stopped the trade", "It was about Moai."),
    ("buyer", "no", "other", 0, 0): ("Bob said no", "Reindeer Antlers is out of the Market now."),
    ("buyer", "no", None, 0, 0): ("Bob said no", "You can't buy Reindeer Antlers for that now."),
    ("buyer", "late", "other", 0, 0): ("Bob didn't answer", "Reindeer Antlers is out of the Market now."),
    ("buyer", "missed", "me", 0, 0): ("The trade didn't go through", "You didn't click Join in time. You can't ask anybody else for 14 minutes."),
    ("buyer", "missed", "other", 0, 0): ("The trade didn't go through", "Bob didn't click Join in time. Reindeer Antlers is out of the Market now."),
    ("buyer", "failed", "nobody", 0, 0): ("The trade didn't go through", "You didn't trade within 15 minutes. Reindeer Antlers is out of the Market now."),
    ("buyer", "stopped", "me", 0, 0): ("Bob stopped the trade", "You didn't click Join in time. You can't ask anybody else for 14 minutes."),
    ("buyer", "stopped", "nobody", 0, 0): ("Bob stopped the trade", "Reindeer Antlers is out of the Market now."),
}


@pytest.mark.parametrize("me, state, fault, left, times", ENDS)
def test_what_it_means_that_it_went_wrong(world, me, state, fault, left, times):
    world.says(trade(state, me, fault=fault), wait=800, out=[out(HERS, left, state, times)] if left != 0 else [])
    assert (world.title, world.words) == ENDS[me, state, fault, left, times] and world.buttons == ["seen"]


def test_somebody_else_logs_in(world):
    world.says(trade("late", fault="me"), away=True, warnings=2, locked=500, out=[out(HERS)])
    assert world.window.shop.stall.yours and world.title == "You missed Bob"
    world.window.account.put(None)
    world.window._on_left(ME)
    assert world.window.shop.stall.standing == world.trades.standing == market.Standing() and world.title is None


def test_you_see_it_later(world):
    """Then you don't have to wait anymore."""
    world.says(trade("missed", "buyer", fault="me"))
    assert world.words == "You didn't click Join in time."


def test_too_many_warnings(world, monkeypatch):
    """Then you can't sell or buy for a month. Cloudflare says that too, but the app knows it already."""
    window = world.window
    until = market.moment(time.time() + 86400)
    gone = dict(locked=86400, out=[out(HERS, None, "lock", 0)])
    world.says(trade("late", fault="me"), **gone)
    assert world.words == f"You didn't answer Bob in time. You had 5 warnings, so you can't sell or buy until {until}."
    world.have(SIGNS)
    for part, inside, name in (("offer", 1, "Reindeer Antlers"), ("change", 2, "")):
        press(world, open_page(world, inside, name), part)
        assert window.notice.lines == ("You can't sell or buy now", f"You had 5 warnings. You can again on {until}.") and world.letters == []
    grid = window.shop.pages[2].grid
    assert grid.bars[0][1].name == f"You had 5 warnings, so you can't sell or buy until {until}" and set(parts_of(grid)) == {"change", "out"}
    now = time.time()
    monkeypatch.setattr(trades.time, "time", lambda: now + 90000)
    window.shop._clock.timeout.emit()
    assert grid.bars[0][1].name == "Beequips" and set(parts_of(grid)) == {"again", "change", "out"}


def test_why_you_can_not_ask_somebody(world):
    window, grid = world.window, open_page(world, 1, "Reindeer Antlers")
    world.have(SIGNS)
    world.says(wait=600)
    for why, lines in (("wait", ("You have to wait", "You didn't come to a trade. You can ask again in 10 minutes.")), ("twice", trades.NO["twice"])):
        world.no = cloud.NoAnswer("no", why)
        press(world, grid, "buy")
        assert window.notice.lines == lines
    world.no = None
    press(world, grid, "buy")
    assert window.notice.lines == ("Bob gets a message now", "They have 5 minutes to answer.")


def test_you_are_away(world, monkeypatch):
    """After you missed something, until you click something in HiveHub. A macro only clicks in the game."""
    world.says(trade("late", fault="me"), away=True, out=[out(HERS, 900, "late")])
    assert world.words.endswith("Other people see that you're away, until you click something in HiveHub.") and world.letters == []
    QTest.mouseClick(world.window, Qt.MouseButton.LeftButton, pos=QPoint(3, 3))
    world.settle()
    world.trades._clock.timeout.emit()
    assert world.letters == [{"say": "back"}] and world.words.endswith("for 15 minutes.")
    QTest.mouseClick(world.window, Qt.MouseButton.LeftButton, pos=QPoint(3, 3))
    world.settle()
    assert len(world.letters) == 1
    world.says(trade("missed", number=8, fault="me"), away=True)
    world.click("seen")  # that is a click too
    assert sorted(one["say"] for one in world.letters[1:]) == ["back", "seen"]
    world.says(trade("no", "buyer", number=9, fault="other"), away=True)
    assert "you're away" not in world.words  # that is only news when you missed something
    world.says(away=True)
    world.window._go()
    world.settle()
    assert world.letters[3:] == [{"say": "away"}]
    QTest.mouseClick(world.window, Qt.MouseButton.LeftButton, pos=QPoint(3, 3))  # you can't see your messages now, so this doesn't count
    world.says(away=True)
    world.settle()
    assert len(world.letters) == 4
    world.trades.pause(False)
    world.settle()
    world.trades.close()
    QTest.mouseClick(world.window, Qt.MouseButton.LeftButton, pos=QPoint(3, 3))
    world.window.account.person, sent = None, []  # you logged out
    monkeypatch.setattr(cloud, "trade", lambda person, letter: sent.append(person))
    world.trades.pause(True)
    world.settle()
    assert world.letters[4:] == [{"say": "back"}] and sent == []  # that is from the end of the macro


def test_what_is_out(world, monkeypatch):
    """It isn't in what everybody sees, but it's still yours."""
    window, looked, again = world.window, [], []
    monkeypatch.setattr(cloud, "look", lambda version, tell, key="": looked.append(bool(key)))
    monkeypatch.setattr(cloud, "list_again", lambda person, number, tell: again.append((person, number)))
    put(window, 2, [HIS, HERS, offer(4, "Red X", 3, seller=4815, name="Zoë")], {"99"})
    grid = open_page(world, 2)
    looked.clear()
    world.says(out=[out(HERS, 700, "late", 1), out(offer(5, "Saturn", 1, seller=4815, name="Zoë"), None, "month", 0)])
    assert looked == []  # what is new for everybody comes over the line too
    assert [row.offer.item for row in grid.items] == ["Saturn", "Red X", "Moai"]  # it doesn't know that yet, but the Moai is there only once
    assert window.shop.pages[2].listings.kinds.names == ["Want to sell (3)", "Want to buy (0)"]
    window.notice.lines = ()
    put(window, 3, [HIS, offer(4, "Red X", 3, seller=4815, name="Zoë")], {"99"})
    rows = {row.offer.item: row for row in grid.items}
    assert window.notice.lines == () and list(rows) == ["Saturn", "Red X", "Moai"]  # they stay where they are
    assert rows["Moai"].out == ("Back in 12 minutes", "You didn't answer in time (1 of 3)") and rows["Saturn"].out == ("Unlisted", "Nobody wanted it for a month") and not rows["Red X"].out
    parts = lambda name: set(parts_of(grid, list(rows).index(name)))
    assert parts("Moai") == {"change", "out"} and parts("Saturn") == {"again", "change", "out"} and parts("Red X") == {"change", "out"}
    window.grab()
    assert window.shop.stall.for_sale("Moai") == 3 and not open_page(world, 0, "Moai").items  # nobody can buy it now
    open_page(world, 2)
    for _ in range(2):
        press(world, grid, "again", 0)
    assert again == [(ME, 5)]
    window._on_offered(None, left=300)
    assert window.notice.lines == ("It's in the Market in 5 minutes", "Because a trade of it went wrong just now.")
    window._on_offered(None, left=300, why="unlisted")
    assert window.notice.lines == ("It's in the Market in 5 minutes", "Because you unlisted it just now.")
    world.says(out=[out(HERS, 200, "unlisted", 1) | {"fixed": 200}])  # another price for the same thing
    at = [row.offer.item for row in grid.items].index("Moai")
    assert grid.items[at].out == ("Back in 4 minutes", "You unlisted it just now") and set(parts_of(grid, at)) == {"locked", "out"}
    assert [text for _, text, _ in grid.cards.buttons(grid.items[at])[0]] == ["Change", "Remove"]
    looked.clear()
    world.says(out=[out(HERS, 640, "late", 1)])
    world.says(out=[out(HERS, 639, "late", 1)])
    assert looked == [] and grid.items[-1].out[0] == "Back in 11 minutes"
    now = time.time()
    monkeypatch.setattr(trades.time, "time", lambda: now + 120)
    window.shop._clock.timeout.emit()
    assert grid.items[-1].out[0] == "Back in 9 minutes"  # that goes on by itself
    removed = []
    monkeypatch.setattr(cloud, "take_out", lambda person, number, tell: removed.append(number))
    press(world, grid, "out", len(grid.items) - 1)
    assert removed == [2] and [row.offer.item for row in grid.items] == ["Red X"]
    window._on_not_offered(None, "", out=2)  # that didn't work
    put(window, 4, [HIS], {"99"})
    assert [row.offer.item for row in grid.items] == ["Moai"]


def test_unlisting_while_somebody_waits(world, monkeypatch):
    """That is the same as saying no, so first you see who it is."""
    window, removed = world.window, []
    monkeypatch.setattr(cloud, "take_out", lambda person, number, tell: removed.append(number))
    put(window, 2, [HIS, HERS], {"99"})
    grid = open_page(world, 2)
    world.says(trade("asked"), trade("asked", number=8, name="Eve", goods={**HERS, "id": 5}))
    for _ in range(2):
        world.click("later")
    assert world.title is None
    press(world, grid, "out")
    assert world.title == "Bob wants to buy this" and window.notice.lines == ("First answer Bob", "Unlisting it now is the same as saying no.")
    world.says(trade("asked", number=10), trade("yes", number=9, name="Kiwi", left=100, goods={**HERS, "id": 5}))
    assert world.title == "Trade with Kiwi now?"
    press(world, grid, "out")
    assert world.title == "Bob wants to buy this"  # that is the one that it's about
    world.says(trade("yes", online=False))
    press(world, grid, "out")
    assert window.notice.lines[0] == "First finish your trade with Bob" and world.title == "Bob isn't online now" and removed == []
    # To another price you can always say no, when you're together the trade goes on, and what you asked yourself has nothing to do with it
    for one in (trade("asked", offered=True, asks={"signs": 9, "wants": []}), meeting(ONE, "seller"), trade("yes", "buyer", left=100, goods=HERS)):
        world.says(one)
        put(window, 3, [HIS, HERS], {"99"})
        press(world, grid, "out")
        assert removed.pop() == 2 and grid.items == []
        window._on_not_offered(None, "", out=2)


@pytest.mark.parametrize("why, times, left, words", [
    ("no", 2, 100, "You said no to your price (2 of 3)"), ("no", 0, None, "You said no to your price (3 of 3)"), ("silent", 0, None, "You didn't answer for 3 days"),
    ("gone", 0, 100, "You unlisted it before"), ("something new", 0, 100, ""),
])  # fmt: skip
def test_why_it_is_out(world, why, times, left, words):
    world.says(out=[out(HERS, left, why, times)], warnings=2)
    grid = open_page(world, 2)
    assert grid.items[0].out[1] == words and grid.bars[0][1].name == "You have 2 of 5 warnings this month"
    world.says(out=[{"id": 3}])  # from a newer version, for example
    assert len(grid.items) == 1 and not grid.items[0].out


def test_making_an_offer(world):
    """You offer something else than what they ask."""
    window = world.window
    rest = HERS, offer(3, "Moai", 9, [("Lei", 1)], amount=2)
    put(window, 2, [HIS, *rest], {"99"})
    grid = open_page(world, 1, "Reindeer Antlers")
    press(world, grid, "offer")
    assert window.notice.lines[0] == "Press Inspect hive first"
    world.have(SIGNS, wear(1, "Kazoo", 3, "+Ability: Melody"))
    press(world, grid, "offer")
    page = window.shop.pages[1]
    form = window.shop._selling[page]
    words = written_on(form.card)
    assert {"Make an offer", "Reindeer Antlers", "2 bonuses, 0 waxes used", "Bob asks: 10 Star Signs", "What do you offer for it?", "You have 12", "Bob gets a message, and says yes or no."} < set(words)
    assert form.heading == "Click what you offer for it" and sorted(one.name for one in form.grid.items) == ["Aries Star Sign", "Kazoo", "Leo Star Sign", "Moai"]
    assert not {"sell", "kind:0", "other"} & {name for name, _ in form.card._spots}

    def click(part):
        form.card.grab()
        where = next(shape for name, shape in reversed(form.card._spots) if name == part).boundingRect().center()
        QTest.mouseClick(form.card, Qt.MouseButton.LeftButton, pos=where.toPoint())
        world.settle()

    for _ in range(7):
        click("+signs")
    form._on_thing(next(one for one in form.grid.items if one.name == "Kazoo"))
    form._on_thing(next(one for one in form.grid.items if one.name == "Moai"))
    window.grab()
    world.no = cloud.NoAnswer("no", "changed")
    click("sell")
    assert window.notice.lines[0] == "The price is different now" and form.isVisible() and not form.busy and form.sale.signs == 7  # you don't lose it
    world.no = None
    put(window, 3, [HIS | {"signs": 12}, *rest], {"99"})  # and here comes that other price
    assert form.sale.offer.signs == 12 and form.sale.signs == 7
    click("sell")
    gives = {"signs": 7, "wants": [["Kazoo", 1, [1, 1]], ["Moai", 1]]}
    assert world.letters[-1] == {"offer": 1, "amount": 1, "signs": 12, "wants": [], "gives": gives}
    assert not form.isVisible() and grid.isVisible()
    assert window.notice.lines == ("Bob gets a message now", "You hear it when there is an answer.")  # for another price there is no clock
    mine = {**HIS, "signs": 7, "wants": [["Kazoo", 1, on(wear(1, "Kazoo", 3, "+Ability: Melody"))]]}
    world.says(trade("asked", "buyer", goods=mine, offered=True))
    assert set(parts_of(grid)) == {"stop", "profile"}
    world.says(trade("no", "buyer", goods=mine, offered=True))
    assert world.title == "Bob said no" and world.trades.popup.says.words == "You can't buy Reindeer Antlers for that now. Try another offer."
    press(world, open_page(world, 0, "Moai"), "offer", 1)
    assert {"2 of them", "Bob asks: 9 Star Signs, Lei"} < set(written_on(window.shop._selling[window.shop.pages[0]].card))


def test_somebody_makes_you_an_offer(world, monkeypatch):
    """You see everything that is on what they give, and the price that you asked with a line through it."""
    kazoo = on(wear(1, "Kazoo", 3, "+27% Convert Amount", "-50% Energy"))
    offered = {**offer(2, "Reindeer Antlers", 4, [("Kazoo", 1, kazoo), ("Moai", 2)], 4815, "Zoë", about=ANTLERS)}
    asks = {"signs": 10, "wants": [["Moai", 3], ["Kazoo", 1, {"Potential": "4/5"}]]}
    lines = []
    monkeypatch.setattr(popup.Popup, "THROUGH", property(lambda self: lines.append("line") or "red"))
    world.says(trade("asked", goods=offered, offered=True, asks=asks))
    assert world.title == "Bob made you an offer" and world.buttons == ["yes", "no", "later"]
    lines.clear()
    words = written_on(world.trades.popup)
    order = ["You give:", "You get:", "Reindeer Antlers", "10 Star Signs", "3x Moai", "4", "+", "Kazoo", "4 Star Signs", "3", "Kazoo", "2x Moai"]
    order += ["Reindeer Antlers", "+13% Convert Amount", "Kazoo", "+27% Convert Amount", "-50% Energy", "Yes"]
    at = -1
    for one in order:
        at = words.index(one, at + 1)
    assert len(lines) == 3
    high = world.trades.popup.room()[1]
    world.says(trade("asked", goods=offered, offered=True))  # it isn't in the Market anymore
    assert "10 Star Signs" not in written_on(world.trades.popup) and world.trades.popup.room()[1] < high
    world.click("yes")
    world.says(trade("yes", goods=offered, offered=True, asks=asks, left=100))
    assert world.title == "Trade with Bob now?" and "10 Star Signs" not in written_on(world.trades.popup)


def test_buying_without_logging_in(world):
    window = world.window
    window.account.put(None)
    window._save_account()
    put(window, 2, [HIS, offer(3, "Moai", 5, buying=True)], set())
    for inside, name, buying, part in ((1, "Reindeer Antlers", False, "buy"), (1, "Reindeer Antlers", False, "offer"), (0, "Moai", True, "sell")):
        press(world, open_page(world, inside, name, buying), part)
        assert window.notice.lines[0] == "Log in first" and world.letters == []
        window.notice.lines = ()


def test_selling_what_somebody_wants(world):
    window = world.window
    world.have(wear(1, "Warm Scarf", 1, "+26% Energy"), wear(2, "Warm Scarf", 4, "+20% Energy", bee="Rage"), wear(3, "Snowglobe", 3), {"Book": {"Moai": 3}, "Stack": {}})
    want = [offer(3, "Moai", 5, buying=True, amount=2), offer(4, "Moai", 9, buying=True, amount=4), offer(5, "Red X", 1, buying=True), offer(6, "Warm Scarf", 7, buying=True),
            offer(7, "Warm Scarf", 9, buying=True, about={"Potential": "4/5"}), offer(8, "Snowglobe", 2, buying=True, about={"Potential": "4/5"}),
            offer(9, "Warm Scarf", 3, buying=True, about={"Modifiers": ["+21% Energy"]})]  # fmt: skip
    put(window, 2, want, {"99"})
    said = lambda: window.notice.lines[0]
    grid = open_page(world, 0, "Moai", buying=True)
    assert [row.offer.number for row in grid.items] == [4, 3] and set(parts_of(grid, 0)) == {"profile"}  # 4 of them is too many
    press(world, grid, "sell", 1)
    assert world.letters == [{"offer": 3, "amount": 2, "signs": 5, "wants": []}] and said() == "Bob gets a message now"
    assert set(parts_of(open_page(world, 0, "Red X", buying=True))) == set(parts_of(open_page(world, 1, "Snowglobe", buying=True))) == {"profile"}

    grid = open_page(world, 1, "Warm Scarf", buying=True)
    assert [row.offer.number for row in grid.items] == [7, 6, 9]
    press(world, grid, "sell", 0)  # only one of them has 4 stars
    assert world.letters[-1] == {"offer": 7, "amount": 1, "signs": 9, "wants": [], "bee": [1, 2]}
    press(world, grid, "sell", 2)  # and only the other one has that much energy
    assert world.letters[-1]["bee"] == [1, 1] and world.letters[-1]["offer"] == 9
    press(world, grid, "sell", 1)
    choosing = window.shop._choosing[window.shop.pages[1]]
    assert choosing.isVisible() and sorted(own.one.bee for own in choosing.grid.items) == ["Rad", "Rage"] and len(world.letters) == 3
    press(world, choosing.grid, "this", next(i for i, own in enumerate(choosing.grid.items) if own.one.bee == "Rad"))
    assert world.letters[-1] == {"offer": 6, "amount": 1, "signs": 7, "wants": [], "bee": [1, 1]} and not choosing.isVisible() and grid.isVisible()
    world.no = cloud.NoAnswer("no", "too few stars")
    press(world, grid, "sell", 0)
    assert said() == "That one isn't good enough"
    world.says(trade("yes", "seller", goods=want[3], asked=True, left=100))
    assert world.title == "Bob said yes!" and set(parts_of(grid, 1)) == {"join", "stop", "profile"} and set(parts_of(grid, 0)) == {"sell", "profile"}


def test_somebody_sells_you_what_you_want(world):
    """You see which one it is before you say yes."""
    wanted = offer(3, "Reindeer Antlers", 8, seller=4815, name="Zoë", buying=True, about=ANTLERS)
    world.says(trade("asked", "buyer", goods=wanted, asked=False))
    assert world.title == "Bob wants to sell you this" and world.buttons == ["yes", "no", "later"]
    words = written_on(world.trades.popup)
    assert words.index("You give:") < words.index("You get:") < words.index("Reindeer Antlers") < words.index("8 Star Signs") and {"+13% Convert Amount", "+Ability: Focus"} < set(words)
    world.says(trade("yes", "buyer", goods=wanted, asked=False, left=100))
    assert world.title == "Trade with Bob now?"
    for state, words in (("no", "You can't sell Reindeer Antlers for that now."), ("gone", "Bob doesn't want it now.")):
        world.says(trade(state, "seller", goods=wanted, asked=True))
        assert words in world.trades.popup.says.words


def test_your_own_listings_are_for_somebody_else(world):
    """You can only change them, or take them out. In the Market itself it's the same, between those of everybody."""
    wanted = offer(3, "Moai", 4, seller=4815, name="Zoë", buying=True)
    put(world.window, 2, [HIS, HERS, wanted], {"99"})
    world.have({"Book": {"Moai": 9, "Leo Star Sign": 50}, "Stack": {}})
    for inside, name in ((2, ""), (0, "Moai")):
        for buying in (False, True):
            grid = open_page(world, inside, name, buying)
            assert [set(parts_of(grid, i)) - {"profile"} for i in range(len(grid.items))] == [{"change", "out"}], (inside, buying)


def test_after_a_trade_the_graph_is_new(world, monkeypatch):
    """Because that trade is in it now."""
    asked = []
    monkeypatch.setattr(cloud, "prices", lambda item, tell, key="": asked.append((item, bool(key))))
    world.says(trade("meeting", "buyer", ONE))
    open_page(world, 1, "Reindeer Antlers")
    world.says(trade("meeting", "buyer", TWO))
    assert asked == [("Reindeer Antlers", False)]
    world.says(trade("done", "buyer"))
    assert len(asked) == 1  # it could be another one that is over
    past = {"id": 7, "me": "buyer", "at": time.time(), "other": 99, "name": "Bob", "username": "bob", "item": "Moai", "about": None, "amount": 1, "signs": 5, "wants": []}
    world.window._tell("past", person=ME, trades=[past])
    assert len(asked) == 1  # that's in another graph
    world.window._tell("past", person=ME, trades=[past | {"item": "Reindeer Antlers"}])
    assert asked[1:] == [("Reindeer Antlers", True)]  # and not the answer that everybody gets for a minute


def test_what_you_sold_is_not_lost(world):
    """When the buyer says that it's done, your offer goes away. That isn't because you don't have it anymore."""
    world.says(trade("meeting", server=ONE))
    world.window.notice.lines = ()
    put(world.window, 2, [HIS], set())
    assert world.window.notice.lines == ()


# ---------------------------------------------------------- the line


class Wire:
    """One end of a line that says these things, and then what is in `after`."""

    def __init__(self, said, after) -> None:
        self.said, self.after, self.sent, self.closed, self.sock = list(said), after, [], threading.Event(), self

    def settimeout(self, seconds):
        self.seconds = seconds

    def recv(self):
        if self.said:
            one = self.said.pop(0)
            if isinstance(one, Exception):
                raise one
            return one
        self.after.wait(5)
        raise websocket.WebSocketConnectionClosedException("gone")

    def send(self, words):
        self.sent.append(words)

    def send_close(self):
        self.sent.append("bye")

    def shutdown(self, *_):
        self.closed.set()


@pytest.fixture
def phone(monkeypatch):
    """Gives a line that says this, and one after that for the next time, and so on. Without more of them there is no internet."""
    here = type("Phone", (), {})()
    here.wires, here.asked, here.told, here.after = [], [], [], threading.Event()
    monkeypatch.setattr(line._Talk, "AGAIN", 0.01)
    monkeypatch.setattr(cloud, "ADDRESS", "https://hivehub.test")

    def call(address, key, _):
        here.asked.append((address, key))
        if not here.wires:
            raise OSError("no internet")
        wire = here.wires.pop(0)
        if isinstance(wire, Exception):
            raise wire
        return wire

    monkeypatch.setattr(line, "dial", call)
    here.line = line.Line(lambda name, **about: here.told.append((name, about)), lambda: 1012)
    here.call = lambda person: FOLLOW(here.line, person)

    yield here
    here.after.set()
    here.line.hang_up()
    until(lambda: over("line"))


def test_the_line(phone):
    late = websocket.WebSocketTimeoutException("quiet")
    first = Wire(['{"trades": []}', late, "pong", '{"something": "from later"}', json.dumps({"trades": [trade("asked")], "you": {"away": True}}), late, late], phone.after)
    second = Wire(['{"trades": []}', "", '{"trades": [1]}'], phone.after)
    phone.wires = [first, OSError("no internet"), second]
    phone.call(ME)
    phone.call(ME._replace(picture=b"new"))  # that's the same line
    until(lambda: len(phone.told) == 7 and len(phone.asked) > 3)
    assert phone.asked[0] == (f"https://hivehub.test/line?version={files.version()[0]}&market=1012", "my key")  # so that it only gets what is new
    heard = [(name, len(about["trades"]), about["you"]) if name == "trades" else about["there"] for name, about in phone.told]
    assert heard == [True, ("trades", 0, {}), ("trades", 1, {"away": True}), False, True, ("trades", 0, {}), False] and phone.told[0][1]["follows"]
    assert all(about["person"] == ME for _, about in phone.told)
    assert first.sent == ["ping", "ping", "bye"] and first.closed.is_set() and second.closed.is_set()  # after the second one nobody answered


class Busy(Wire):
    """Something comes every 25 seconds, for 5 minutes. It has a clock of its own, so it doesn't really take that long."""

    now = 0

    def monotonic(self):
        return self.now

    def recv(self):
        next_ = self.now - self.now % 25 + 25
        if next_ > 300:
            return super().recv()
        if next_ > self.now + self.seconds:
            self.now += self.seconds
            raise websocket.WebSocketTimeoutException("quiet")
        self.now = next_
        return '{"trades": []}'

    def send(self, words):
        super().send((self.now, words))


def test_the_line_says_every_minute_that_you_are_there(phone, monkeypatch):
    """Also when there is never a quiet minute. Otherwise Cloudflare thinks after a while that nobody is there."""
    phone.wires = [wire := Busy([], phone.after)]
    monkeypatch.setattr(line, "time", wire)
    phone.call(ME)
    until(lambda: len(wire.sent) == 5)
    assert wire.sent == [(60, "ping"), (120, "ping"), (180, "ping"), (240, "ping"), (300, "ping")]
    until(lambda: wire.seconds == line._Talk.PATIENCE)  # and that's how long it waits for an answer


def test_the_line_hears_it_when_you_open_the_market(phone, monkeypatch):
    """Until then it says nothing about that."""
    first, second = Wire(['{"trades": []}', ""], phone.after), Wire(['{"trades": []}'], phone.after)
    phone.wires, versions = [first, second], [0, None]  # it's open for the first time, and then closed
    phone.line = line.Line(lambda name, **about: phone.told.append((name, about)), lambda: versions.pop(0))
    assert not phone.line.say({"market": 1012})
    phone.call(ME)
    until(lambda: len(phone.told) == 5)
    address = f"https://hivehub.test/line?version={files.version()[0]}"
    assert [one for one, _ in phone.asked] == [f"{address}&market=0", address]
    assert [about.get("follows") for name, about in phone.told if name == "line"] == [True, None, False]
    assert phone.line.say({"market": 1012}) and phone.line.say({"market": None}) and second.sent == ['{"market": 1012}', '{"market": null}']
    for problem in (OSError("gone"), websocket.WebSocketConnectionClosedException("gone")):
        monkeypatch.setattr(second, "send", lambda _, problem=problem: (_ for _ in ()).throw(problem))
        assert not phone.line.say({"market": 1012})


def test_nobody_hears_anything_without_internet(phone):
    phone.call(ME)
    until(lambda: phone.asked)
    assert not phone.line.say({"market": 1012})


def test_the_line_says_that_there_is_a_new_version(phone):
    phone.wires = [Wire(['{"trades": []}', '{"newest": {"version": "0.40"}}', '{"trades": []}'], phone.after)]
    phone.call(ME)
    until(lambda: len(phone.told) == 4)
    assert phone.told[2] == ("newest", {"said": {"version": "0.40"}}) and [name for name, _ in phone.told[1::2]] == ["trades", "trades"]


def test_everything_comes_over_one_line(phone):
    first = {"trades": [], "done": 3, "collected": 1798570000, "market": {"version": 1013, "from": 1012, "offers": [], "gone": [5], "online": [99]}}
    phone.wires = [Wire([json.dumps(first), '{"market": {"version": 1013, "left": [99]}}', '{"trades": [], "past": [{"id": 7}]}'], phone.after)]
    phone.call(ME)
    until(lambda: len(phone.told) == 7)
    names = ["line", "trades", "opened", "changed", "changed", "trades", "past"]
    assert [name for name, _ in phone.told] == names
    said = dict(zip(range(7), (about for _, about in phone.told)))
    assert said[2] == {"person": ME, "done": 3, "collected": 1798570000} and [said[3], said[4]] == [{"said": first["market"]}, {"said": {"version": 1013, "left": [99]}}]
    assert said[6] == {"person": ME, "trades": [{"id": 7}]}


@pytest.mark.parametrize("odd", ["what?", "[1]", '{"trades": 5}', '{"trades": [], "done": "x"}', '{"market": 5}'])
def test_something_strange_on_the_line(phone, odd):
    """Then it tries it with a new one."""
    phone.wires = [Wire([odd], phone.after), Wire(['{"trades": []}'], phone.after)]
    phone.call(ME)
    until(lambda: [about.get("there") for name, about in phone.told if name == "line"] == [True, False, True])


def test_the_line_after_you_logged_out(phone):
    wire = Wire(['{"trades": []}'], phone.after)
    phone.wires = [wire]
    phone.call(ME)
    until(lambda: phone.told)
    phone.call(None)
    assert wire.sent == ["bye"] and wire.closed.is_set()
    phone.after.set()
    until(lambda: over("line"))
    assert len(phone.asked) == 1


def test_the_line_does_not_take_your_key(phone):
    phone.wires = [websocket.WebSocketBadStatusException("no", 500), websocket.WebSocketBadStatusException("no", 401)]
    phone.call(ME)
    until(lambda: phone.told)
    assert phone.told == [("key_ended", {"person": ME})] and len(phone.asked) == 2


# ---------------------------------------------------------- the servers of the game

LOG = """2026-12-24T20:30:44.100Z,100.1,1a00,6,Warning [FLog::Output] Tray NoReload receiving deeplink
2026-12-24T20:30:45.500Z,101.5,2b00,6 [FLog::Output] ! Joining game '{}' place {} at 10.0.0.1
2026-12-24T20:30:45.500Z,101.5,2b00,6 [FLog::GameJoinLoadTime] Report game_join_loadtime: placeid:1537690962
"""
LEFT = "2026-12-24T20:31:28.600Z,144.6,1a00,6 [FLog::SingleSurfaceApp] leaveUGCGameInternal\n"


@pytest.fixture
def logs(tmp_path, monkeypatch):
    monkeypatch.setattr(servers, "LOGS", tmp_path)
    return lambda name, *texts: (tmp_path / f"0.751.0.1_{name}_last.log").write_text("".join(texts), encoding="utf-8")


def test_a_private_server(logs):
    """There is no link that brings somebody there. Not the other one, and not you after the trade."""
    private = LOG.replace("placeid:1537690962", "placeid:1537690962, clienttime:1.2, userid:4815, universeid:601130232, referral_page:RequestPrivateGame, sid:x")
    logs("20261224T190000Z_Player_AAAA1", LOG.format(TWO, servers.GAME), LEFT, private.format(ONE, servers.GAME))
    assert servers.last_visit() == (ONE, 1798144245, False, True) and servers.here() == ""
    logs("20261224T190000Z_Player_AAAA1", private.format(ONE, servers.GAME), LEFT, LOG.replace("1537690962\n", "1537690962, referral_page:PlayButton\n").format(TWO, servers.GAME))
    assert servers.here() == TWO


def test_where_you_are(logs):
    assert servers.here() == "" and servers.last_visit() is None
    logs("20261224T190000Z_Player_AAAA1", LOG.format(TWO, servers.GAME), LEFT, LOG.format(ONE, servers.GAME))
    logs("20261224T190001Z_Player_BBBB1_CrashHandler", LOG.format(TWO, servers.GAME))
    logs("20261224T203044Z_Player_AAAA2", "nothing about a server\n")
    visit = servers.last_visit()
    assert visit == (ONE, 1798144245, False, False) and servers.here() == ONE
    logs("20261224T203130Z_Player_AAAA3", LOG.format(TWO, servers.GAME).replace("T20:30", "T19:10"))  # that was before
    assert servers.here() == ONE
    for left in (LEFT, LEFT.replace("[FLog::SingleSurfaceApp] leaveUGCGameInternal", "[FLog::Network] Time to disconnect replication data: 0.2")):
        logs("20261224T190000Z_Player_AAAA1", LOG.format(ONE, servers.GAME), left)
        assert servers.here() == "" and servers.last_visit().over
    logs("20261224T210000Z_Player_AAAA4", LOG.format(TWO, 920587237).replace("T20:30", "T21:10"))  # another game
    assert servers.last_visit() is None and servers.here() == ""


def test_arriving(logs, tmp_path, monkeypatch):
    after = 1798144244
    logs("20261224T190000Z_Player_AAAA1", LOG.format(TWO, servers.GAME).replace("T20:30", "T19:55"))
    timer = threading.Timer(0.3, lambda: logs("20261224T203130Z_Player_AAAA3", LOG.format(ONE, servers.GAME)))
    timer.start()
    assert servers.arrival(after, 5, lambda: True) == ONE
    assert servers.arrival(after + 60, 0.1, lambda: True) == "" and servers.arrival(after + 60, 5, lambda: False) == ""
    began = time.monotonic()
    assert servers.awake(after) and servers.arrival(after + 1, 30, lambda: True, full=0) == ONE  # it's in there
    logs("20261224T203130Z_Player_AAAA3", LOG.format(ONE, servers.GAME), "2026-12-24T20:31:50.100Z,166.1,1a00,6 [FLog::Output] You have to wait\n")
    assert servers.awake(after + 60) and servers.arrival(after + 60, 30, lambda: True, full=0.2) == ""  # Roblox is open, but it's full
    assert not servers.awake(after + 90) and time.monotonic() - began < 10  # and now it didn't even open
    monkeypatch.setattr(servers, "LOGS", tmp_path / "nothing")
    assert servers.arrival(after, 5, lambda: True) is None


def test_a_server_with_room(monkeypatch):
    server = lambda name, playing: {"id": name, "maxPlayers": 6, "playing": playing}
    said = {"data": [server("full", 6), server("four", 4), server("three", 3), server("one", 1), {"id": "empty", "maxPlayers": 6}]}
    monkeypatch.setattr(servers, "AGAIN", (0, 0))
    monkeypatch.setattr(servers, "ask", lambda address: io.BytesIO(json.dumps(said).encode()))
    assert {servers.quiet() for _ in range(200)} == {"three", "one", "empty"} and {servers.quiet("one") for _ in range(100)} == {"three", "empty"}
    for wrong in ({"data": []}, {}, [], {"data": [server("full", 6)]}, {"errors": [{"code": 0}]}):
        said = wrong
        with pytest.raises(servers.NoServer):
            servers.quiet()

    asked = []

    def busy(address):
        asked.append(address)
        if len(asked) % 4 == 0:
            return io.BytesIO(b'{"data": [{"id": "one", "maxPlayers": 6}]}')
        raise OSError("too many requests")

    monkeypatch.setattr(servers, "ask", busy)
    with pytest.raises(servers.NoServer):
        servers.quiet()
    assert len(asked) == 3 and servers.quiet() == "one"
    asked += ["one more"]
    assert servers.quiet() == "one" and len(asked) == 8  # it was only busy for a moment
