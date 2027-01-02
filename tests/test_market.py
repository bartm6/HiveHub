"""The Market: what everybody wants to sell and to buy, and your own listings. With a pretend Cloudflare that does the same as
worker/market.js."""
import json
import re
import time
import urllib.parse

import pytest
import waiting
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from test_cloud import ME, RAGE, SPICY, Cloudflare, collect, computer, log_in, there  # noqa: F401
from waiting import until

from hivehub import beequips, cards, cloud, draw, honey_tab, listings, market, prices, selling, shop, stickers, theme, wish
from hivehub.facts import BEEQUIPS, stars_in
from hivehub.market import Offer, Part
from hivehub.mine import Having, beequips_of
from hivehub.widgets import wide_of

REAL = {name: getattr(cloud, name) for name in ("look", "sell", "take_out", "list_again", "prices")}  # because the windows of the other tests don't have those
SCARF = {
    "Column": 4, "Row": 7, "Bee": "Rad", "Level": 15, "Beequip": "Warm Scarf", "Potential": "1/5", "Modifiers": ["+29% Convert Amount (28+1)", "+26% Energy"],
    "Waxes": 1, "WaxKinds": ["Soft Wax"],
}  # fmt: skip
ON_SCARF = {name: SCARF[name] for name in ("Potential", "Modifiers", "Waxes", "WaxKinds")}
MANY = {"Book": {"Moai": 3, "Red X": 1, "Saturn": 2}, "Stack": {}}
SIGNS = {"Book": {**MANY["Book"], "Leo Star Sign": 3, "Libra Star Sign": 1}, "Stack": {}}
SIZES = (940, 600), (1360, 1040), (2560, 1392), (2000, 640), (940, 1392)  # of the window: the smallest one, how it starts, maximised, and two odd ones


def kazoo(column, stars, *bonuses, bee="Rage"):
    """Somebody in the first row who wears one."""
    return {"Column": column, "Row": 1, "Bee": bee, "Level": 15, "Beequip": "Kazoo", "Potential": f"{stars}/5", "Modifiers": [*bonuses], "Waxes": 0, "WaxKinds": []}


def on(bee):
    return {name: bee[name] for name in ON_SCARF}


def offer(number, item, signs=1, wants=(), seller="99", name="Bob", amount=1, about=None, age=60, buying=False, rep=0, username=None):
    price = dict(amount=amount, signs=signs, wants=[list(one) for one in wants])
    return dict(id=number, item=item, about=about, **price, age=age, seller=int(seller), name=name, username=username or name.lower(), rep=rep, buying=buying)


OFFERS = [
    offer(1, "Moai", 5), offer(2, "Moai", 2, name="Zoë"), offer(3, "Brown Cub Skin", 0, [("Kazoo", 2), ("Red X", 1)]), offer(4, "Offline Voucher", 1, amount=3),
    offer(5, "Warm Scarf", 9, about=ON_SCARF), offer(6, "Kazoo", 3, about={"Potential": "5/5", "Modifiers": ["+Ability: Melody"]}, name="Honey King"),
]  # fmt: skip


class Practice(Cloudflare):
    def __init__(self) -> None:
        super().__init__()
        self.version, self.offers, self.letters, self.no, self.online = 1, [], [], None, []
        self.sold, self.unknown, self.graphs = {}, [], []  # what items sold for, what nobody knows the worth of, and which ones somebody looked at
        self.kept = None  # as a dict it gives everybody the same answers, like Cloudflare does for some seconds
        self.before: dict[int, list[dict]] = {}  # what was in the Market in the versions that somebody got

    def answer(self, way, path, key, letter):
        same = way == "GET" and not key and self.kept is not None
        if same and path in self.kept:
            return self.kept[path]
        said = self.new_answer(way, path, key, letter)
        if same:
            self.kept[path] = said
        return said

    def different(self, after):
        """What changed since that version, or everything when nobody knows that one."""
        known = {one["id"]: one for one in self.before.get(after, ())}
        self.before[self.version] = list(self.offers)
        if after == self.version:
            return {}
        new = [one for one in self.offers if known.get(one["id"]) != one]
        kinds = {name: [{k: v for k, v in one.items() if k != "buying"} for one in new if one.get("buying", False) == buying] for name, buying in (("offers", False), ("wanted", True))}
        return kinds | ({"gone": [*(known.keys() - {one["id"] for one in self.offers})]} if after in self.before else {})

    def new_answer(self, way, path, key, letter):
        asked = urllib.parse.urlsplit(path)
        if asked.path == "/prices":
            item = dict(urllib.parse.parse_qsl(asked.query))["item"]
            self.graphs.append(item)
            return self.odd or (200, json.dumps({"sold": self.sold.get(item, []), "unknown": self.unknown}).encode())
        if asked.path != "/market" or self.odd:
            return super().answer(way, path, key, letter)
        self.asked.append(f"{way} {path}")
        self.wait.wait(10)
        about = dict(urllib.parse.parse_qsl(asked.query))
        if way == "GET":
            return 200, json.dumps({"version": self.version, "online": self.online} | self.different(int(about["after"]))).encode()
        person = self.keys.get(key)
        if not person:
            return 401, b'{"error": "log in again"}'
        if self.no:
            return self.no[0], json.dumps({"error": self.no[1]}).encode()
        self.version += 1
        if way == "DELETE":
            self.offers = [one for one in self.offers if one["id"] != int(about["id"]) or str(one["seller"]) != person]
            return 200, b"{}"
        self.letters.append(letter)
        assert set(letter) == {"item", "amount", "signs", "wants", "instead"} | ({"buying", "about"} if letter.get("buying") else {"bee"})
        number, buying = letter["instead"] or 100 + len(self.letters), bool(letter.get("buying"))
        mine = self.accounts[person][1] if person in self.accounts else {}
        placed = {(bee["Column"], bee["Row"]): bee for bee in mine.get("hive", [])}
        placed |= {(0, i): one for i, one in enumerate([*(mine.get("case") or []), *(mine.get("storage") or [])], 1)}
        yours = lambda place: on(placed[tuple(place)])
        on_it = letter["about"] if buying else yours(letter["bee"]) if letter["bee"] else None
        wants = [[name, amount, *(yours(more) if buying else more for more in rest)] for name, amount, *rest in letter["wants"]]
        self.offers = [one for one in self.offers if one["id"] != number]
        self.offers.insert(0, offer(number, letter["item"], letter["signs"], wants, person, "Zoë", letter["amount"], on_it, 0, buying))
        return 200, json.dumps({"id": number}).encode()


@pytest.fixture
def cloudflare(monkeypatch):
    """The one that the fixture `there` makes."""
    here = Practice()
    monkeypatch.setattr("test_cloud.Cloudflare", lambda: here)
    return here


@pytest.fixture
def turn_on(cloudflare, computer, monkeypatch):  # noqa: F811
    for name, real in REAL.items():
        monkeypatch.setattr(cloud, name, real)

    def go():
        window = computer()
        window.resize(1360, 1000)
        QApplication.processEvents()
        return window

    return go


def settle():
    waiting.settle("account", "log out", "market")


def show(window, tab, inside=0):
    window.tabs.go(tab)
    (window.shop.section if tab == 3 else window.user).tabs.go(inside)
    settle()
    return (window.shop.pages if tab == 3 else (window.your_beequips, window.your_stickers))[inside]


def rows(page):
    """The grid with the listings."""
    return page.listings.grid if hasattr(page, "listings") else page.grid


def names(page):
    return [row.offer.item for row in rows(page).items]


def numbers(page):
    return [row.offer.number for row in rows(page).items]


def search(page, words):
    """The listings with these words. With one letter that is in all of them, those are all of them."""
    page.search.entry.setText(words)
    QApplication.processEvents()
    return numbers(page)


def click(card, part):
    """On this part of a card."""
    card.grab()
    where = next(shape for name, shape in reversed(card._spots) if name == part).boundingRect().center()
    QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=where.toPoint())
    settle()


def name_of(one):
    return getattr(getattr(one, "sticker", None) or getattr(one, "what", None) or one, "name", "")


def pick(grid, name):
    """Click a small picture."""
    assert grid.isVisible(), "something else is in front of it"
    number = next(i for i, one in enumerate(grid.items) if name_of(one) == name)
    grid.verticalScrollBar().setValue(round(grid.places[number].top()) - 50)
    place = grid.places[number].translated(0, -grid.verticalScrollBar().value())
    QTest.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=place.center().toPoint())
    QApplication.processEvents()


def press(grid, number, part):
    """Click a button of the listing with this number."""
    at = next(i for i, row in enumerate(grid.items) if row.offer.number == number)
    grid.verticalScrollBar().setValue(round(grid.places[at].top()) - 20)
    box = grid.places[at]
    where = next(place for name, place in grid.cards.parts(grid.items[at], box.width(), box.height()) if name == part)
    QTest.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=where.translated(box.topLeft()).translated(0, -grid.verticalScrollBar().value()).center().toPoint())
    settle()


def words_of(draw_it):
    words = []
    with pytest.MonkeyPatch.context() as patch:
        for place in (cards, stickers, beequips, listings, market, selling, wish, prices, honey_tab):
            patch.setattr(place, "write", lambda p, text, *_, **__: words.append(text))
        draw_it()
    return words


def written_on(card):
    return words_of(card.grab)


def written_at(grid, at):
    """The texts on this card."""
    box = grid.places[at]
    paper, p = draw.paper(box.width(), box.height(), 1)
    words = words_of(lambda: grid.cards.draw(p, grid.items[at], box.width(), box.height(), ""))
    p.end()
    return words


def written_in(grid, number=None):
    """The texts on one listing, or on the only one that there is."""
    return written_at(grid, 0 if number is None else next(i for i, row in enumerate(grid.items) if row.offer.number == number))


def said(window):
    return window.notice.lines


# ---------------------------------------------------------- what everybody sells and wants

WANTED = [
    offer(11, "Moai", 4, amount=2, buying=True, name="Eve"), offer(12, "Moai", 6, buying=True, rep=8), offer(13, "Warm Scarf", 3, about={"Potential": "4/5"}, buying=True),
    offer(14, "Kazoo", 2, buying=True), offer(15, "Snowglobe", 9, about={"Potential": "5/5"}, buying=True, name="Eve"),
]  # fmt: skip


def test_what_is_in_the_market(cloudflare, turn_on):
    window = turn_on()
    assert cloudflare.asked == []  # only when you want to see it
    cloudflare.offers = OFFERS + WANTED
    page = show(window, 3)
    assert cloudflare.asked == ["GET /market?after=0"]
    assert numbers(page) == [] and rows(page).words == "Click a sticker to see its listings."
    assert page.listings.kinds.names == ["Want to sell", "Want to buy"] and page.listings.add.isVisible() and not page.listings.graph.isVisible()
    window.stickers.prepare()
    assert [name_of(one) for one in page.grid.items] == [name_of(one) for one in window.stickers.grid.items]  # the same list as in Collectables
    assert [group.name for _, group in page.grid.bars] == ["Cub Skins", "Hive Skins", "Vouchers", "Stickers"]
    assert written_at(page.grid, next(i for i, one in enumerate(page.grid.items) if name_of(one) == "Moai")) == []  # no numbers on the icons
    page.listings.kinds.go(1)
    assert numbers(page) == []
    page = show(window, 3, 1)
    assert names(page) == [] and rows(page).words == "Click a beequip to see its listings." and [group.name for _, group in page.grid.bars] == ["Non-event", "Beesmas"]
    page = show(window, 3, 2)
    assert window.shop.section.tabs.names == ["Stickers", "Beequips", "Your listings"]
    assert names(page) == [] and page.grid.words == "Log in to sell and buy stickers and beequips."
    assert page.listings.kinds.names == ["Want to sell", "Want to buy"] and [group.name for _, group in page.grid.bars] == ["Beequips", "Stickers"]
    window.grab()


def test_the_listings_of_one_thing(cloudflare, turn_on):
    cloudflare.offers = OFFERS + WANTED
    window = turn_on()
    page = show(window, 3)
    grid = page.listings.grid
    pick(page.grid, "Moai")
    assert numbers(page) == [2, 1] and grid.bars == []  # the cheapest first, and without a name above them
    page.listings.kinds.go(1)
    assert numbers(page) == [12, 11] and page.chosen.name == "Moai"  # and here the one who gives the most
    pick(page.grid, "Red X")
    assert numbers(page) == [] and grid.words == "Nobody wants to buy Red X now."
    pick(page.grid, "Moai")
    page.listings.kinds.go(0)
    pick(page.grid, "Moai")  # again
    box = page.grid.places[page.grid.items.index(page.grid.chosen)].translated(0, -page.grid.verticalScrollBar().value())
    for beside in (page.grid.viewport(), box.topRight() + QPointF(3, 30)), (grid.viewport(), QPointF(300, grid.height() - 9)), (window, QPointF(20, 20)):
        QTest.mouseClick(beside[0], Qt.MouseButton.LeftButton, pos=beside[1].toPoint())
        assert numbers(page) == [2, 1] and page.chosen.name == "Moai", "only a click on another one closes it"
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert numbers(page) == [] and page.chosen is None and grid.words == "Click a sticker to see its listings."


def test_search_in_it(cloudflare, turn_on):
    cloudflare.offers = OFFERS + WANTED
    window = turn_on()
    page = show(window, 3)
    assert search(page, "moai") == [2, 1] and list(map(name_of, page.grid.items)) == ["Moai"]
    assert [group.name for _, group in page.grid.bars] == ["Cub Skins", "Hive Skins", "Vouchers", "Stickers"]  # those stay
    assert search(page, "moai zoë") == [2] and search(page, "KAZOO") == [3]  # who wants one for it
    assert search(page, "offline star sign") == [4] and search(page, "cub skin") == [3]
    assert search(page, "bob") == [4, 3, 1] and list(map(name_of, page.grid.items)) == ["Brown Cub Skin", "Offline Voucher", "Moai"]  # what he has
    assert search(page, "nothing like this") == [] and page.listings.grid.words == page.grid.words == "Nothing found for \u201cnothing like this\u201d."
    search(page, "zoë")
    pick(page.grid, "Moai")
    assert numbers(page) == [2] and search(page, "bob") == [1]  # of what you clicked you only see theirs
    assert search(page, "sticker") == search(page, "") == [2, 1] and page.chosen.name == "Moai"
    page.close_one()
    page.listings.kinds.go(1)
    assert search(page, "eve") == [11] and search(page, "") == []
    page = show(window, 3, 1)
    assert search(page, "honey king melody") == [6] and search(page, "rad") == [5] and "Warm Scarf" in map(name_of, page.grid.items)


def test_what_a_listing_says(cloudflare, turn_on, monkeypatch):
    cloudflare.offers = [*OFFERS, offer(7, "Moai", 1, name="Honey King", username="hk_2016", seller="77", rep=27), *WANTED]
    cloudflare.online = [77]
    window = turn_on()
    page = show(window, 3)
    grid = rows(page)
    assert search(page, "o") == [7, 4, 3, 2, 1]  # the newest first
    assert "Brown Cub Skin" in " ".join(written_in(grid, 3)) and "x3" in written_in(grid, 4)
    assert {"2x Kazoo", "Red X", "Bob", "0", "1 minute ago", "Buy", "Make an offer"} <= set(written_in(grid, 3))
    order = ["Price:", "1 Star Sign", "Honey King", "27", "@hk_2016 \u2022 1 minute ago"]
    assert [text for text in written_in(grid, 7) if text in order] == order
    assert [row.offer.online for row in grid.items] == [True, False, False, False, False]
    page.listings.kinds.go(1)
    assert {"4 Star Signs", "Eve", "Sell yours", "x2"} <= set(written_in(grid, 11)) and "8" in written_in(grid, 12)
    page = show(window, 3, 1)
    search(page, "o")
    assert {"+29% Convert Amount (28+1)", "+26% Energy", "9 Star Signs", "Bob", "1"} <= set(written_in(rows(page), 5))
    page.listings.kinds.go(1)
    every = [bonus.least for bonus in BEEQUIPS["Warm Scarf"].bonuses if bonus.always]  # that is there too
    assert [text for text in written_in(rows(page), 13) if text in ("4", "+", "It needs at least:", *every)] == ["4", "+", "It needs at least:", *every]
    assert {"Any one is fine:", "+20% Convert Amount", "-55% Energy", "+Ability: Melody"} < set(written_in(rows(page), 14))
    assert {"5", "It needs at least:"} < set(written_in(rows(page), 15)) and "+" not in written_in(rows(page), 15)
    opened = []
    monkeypatch.setattr(shop, "QDesktopServices", type("Browser", (), {"openUrl": staticmethod(lambda page: opened.append(page.toString()))}))
    press(rows(page), 13, "profile")
    assert opened == ["https://www.roblox.com/users/99/profile"]


def test_waxes_and_a_monitor(cloudflare, turn_on, monkeypatch):
    """A place for every wax, like on the card of a beequip. And whether somebody has HiveHub open."""
    waxed = {**ON_SCARF, "Waxes": 2, "WaxKinds": ["Soft Wax", "Hard Wax, failed"]}
    cloudflare.offers = [offer(5, "Warm Scarf", 9, about=waxed), offer(6, "Kazoo", 3, about={"Potential": "5/5", "Modifiers": ["+Ability: Melody"]}, seller="77", name="Eve"), *WANTED]
    cloudflare.online = [77]
    window = turn_on()
    page = show(window, 3, 1)
    search(page, "o")
    seen = []
    monkeypatch.setattr(listings, "blend", lambda box, *_, **__: seen.append(box) or QColor("gray"))
    monkeypatch.setattr(listings, "draw_mark", lambda p, middle, size, worked: seen.append(worked))
    monkeypatch.setattr(market, "draw_monitor", lambda p, middle, online, wide: seen.append("green" if online else "gray"))
    for number, more in ((5, [True, False, "gray"]), (6, ["green"])):
        seen.clear()
        written_in(rows(page), number)
        places = [one for one in seen if isinstance(one, QRectF)]
        assert [one for one in seen if not isinstance(one, QRectF)] == more and len(places) == 5
        assert all(one.right() < other.left() and one.top() == other.top() for one, other in zip(places, places[1:]))
    page.listings.kinds.go(1)
    seen.clear()
    written_in(rows(page), 13)
    assert seen == ["gray"]  # on one that somebody wants there is no wax yet


def test_only_the_buttons_can_be_clicked(cloudflare, turn_on):
    cloudflare.offers = OFFERS
    window = turn_on()
    page = show(window, 3)
    pick(page.grid, "Moai")
    grid = rows(page)
    box, heard = grid.places[0], []
    grid.pressed.connect(lambda row, part: heard.append(part))
    parts = dict(grid.cards.parts(grid.items[0], box.width(), box.height()))
    assert set(parts) == {"buy", "offer", "profile"} and parts["offer"].right() < parts["buy"].left() and parts["buy"].bottom() < box.height()
    for where, cursor in ((box.topLeft() + parts["buy"].center(), Qt.CursorShape.PointingHandCursor), (box.topLeft() + QPointF(50, 50), Qt.CursorShape.ArrowCursor)):
        place = QMouseEvent(QEvent.Type.MouseMove, where, grid.viewport().mapToGlobal(where), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(grid.viewport(), place)  # and not QTest.mouseMove(), because then the real mouse can get in between
        assert grid.viewport().cursor().shape() == cursor
        QTest.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=where.toPoint())
    assert heard == ["buy"]


def test_every_price_and_size(cloudflare, turn_on):
    everything = {"Potential": "5/5", "Modifiers": ["+9 Gather Amount", "+25 Convert Amount", "+37% Red Bomb Pollen", "+7% Mark Duration", "+Ability: Festive Mark"], "Waxes": 5, "WaxKinds": ["Hard Wax"] * 5}
    much = {"Potential": "4/5", "Modifiers": [bonus.least for bonus in BEEQUIPS["Demon Talisman"].bonuses]}
    wants = [("Demon Talisman", 1, much), ("Brown Cub Skin", 1), ("x2 Convert Speed Voucher", 99), ("Peppermint Antennas", 99)]
    cloudflare.offers = [offer(i, item, signs, wants[:many], name="A very long name that somebody has", rep=99_999, amount=999, about=about, buying=buying) for i, (item, signs, many, about, buying) in enumerate((
        ("Moai", 9999, 4, None, False), ("x2 Convert Speed Voucher", 0, 1, None, False), ("Festive Wreath", 9999, 4, everything, False), ("Moai", 0, 4, None, True), ("Festive Wreath", 1, 0, None, True),
        ("Demon Talisman", 1, 1, much, True),
    ))]  # fmt: skip
    window = turn_on()
    for wide, high in SIZES:
        window.resize(wide, high)
        for inside in (0, 1):
            page = show(window, 3, inside)
            for kind in (0, 1):
                page.listings.kinds.go(kind)
                grid = rows(page)
                assert len(search(page, "somebody")) == (2 if kind == 0 and inside == 0 else 1 if inside == 0 or kind == 0 else 2)
                for row, box in zip(grid.items, grid.places):
                    middle = grid.cards._middle(row, box.width())
                    size = grid.cards._wax(middle.width())
                    assert inside == 0 or 20 < size <= grid.cards.WAX and 5 * size + 4 * grid.cards.APART <= middle.width() + 0.01
                    parts = [place for _, place in grid.cards.parts(row, box.width(), box.height())]
                    assert all(0 <= place.left() and place.right() <= box.width() and place.bottom() <= box.height() for place in parts)
                    assert not any(one.intersects(other) for i, one in enumerate(parts) for other in parts[i + 1 :]), (wide, row)
                    assert box.right() <= grid.width()
                window.grab()


def test_a_sticker_is_a_beequip_without_the_middle(cloudflare, turn_on):
    """In your listings they are below each other. The picture, the price and the buttons are as big on both, and of the stickers there
    are more next to each other. Those fill the whole row."""
    cloudflare.offers = [offer(i, "Warm Scarf", 9, about=ON_SCARF, seller="4815") for i in (1, 2)] + [offer(i, "Moai", 9, seller="4815") for i in range(3, 14)]
    window = turn_on()
    log_in(window)
    page, buttons = show(window, 3, 2), lambda grid, i: [where for name, where in grid.cards.parts(grid.items[i], grid.places[i].width(), grid.places[i].height()) if name in ("change", "out")]
    window.resize(1360, 1040)
    QApplication.processEvents()
    grid = page.grid
    assert [sum(box.top() == top for box in grid.places) for top in (grid.places[0].top(), grid.places[2].top())] == [2, 3]
    assert all(abs(one.width() - other.width()) < 1 for one, other in zip(buttons(grid, 0), buttons(grid, 2), strict=True))
    for page in (page, show(window, 3)):  # and also where there is nothing but stickers
        page.search.entry.setText("moai")
        for wide in range(940, 2600, 53):
            window.resize(wide, 1040)
            QApplication.processEvents()
            grid = rows(page)
            row = [box for box in grid.places if box.top() == grid.places[0].top()]
            assert len(grid.items) == 11 > len(row) and abs(row[-1].right() - (grid.width() - grid.verticalScrollBar().sizeHint().width() - grid.EDGE)) <= 4
            one, room = grid.cards._right(grid.items[0], row[0].width()), row[0].width() - 2 * grid.cards.ROOM - grid.cards.TILE - grid.cards.BETWEEN
            assert grid.cards.LEAST - 1 <= one.width() <= room and room - one.width() <= grid.cards.SPACE + 0.01
            assert len(row) > 1 or wide < 1212  # so there are at least two of them on a screen of 1920 x 1080


def test_something_from_a_newer_version(cloudflare, turn_on):
    """Of a sticker that this version doesn't know, nobody can see what it is."""
    cloudflare.offers = [offer(1, "New Sticker"), offer(2, "Moai", 0, [("New Sticker", 1)]), {"id": 3}, {"id": 4, "item": "Moai", "wants": 5}, offer(5, "Moai")]
    window = turn_on()
    assert search(show(window, 3), "o") == [5]


def test_the_market_is_closed(cloudflare, turn_on, monkeypatch):
    window = turn_on()
    cloudflare.odd = 503, b"no"
    page = show(window, 3)
    grid = rows(page)
    assert grid.words == "The Market can't be reached now."
    cloudflare.odd = None
    window.shop.look()
    settle()
    assert grid.words == "Click a sticker to see its listings."
    search(page, "o")
    cloudflare.offers, cloudflare.version = OFFERS, 5
    window.shop.look()
    settle()
    assert len(grid.items) == 4
    for odd in ((500, b""), (200, b"[]"), (200, b'{"version": "x"}'), (200, b'{"version": 9, "offers": [1]}'), (200, b'{"version": 9, "offers": [], "wanted": 3}'), (200, b"{}")):
        cloudflare.odd = odd
        window.shop.look()
        settle()
        assert len(grid.items) == 4, "what was there stays"


def test_it_does_not_keep_old_pictures(cloudflare, turn_on):
    """The Market changes all the time, and HiveHub can be open for days."""
    window = turn_on()
    page = show(window, 3)
    pick(page.grid, "Moai")
    grid = rows(page)
    for version in range(2, 8):
        cloudflare.offers, cloudflare.version = [offer(version * 100 + i, "Moai", i) for i in range(1, 400)], version
        window.shop.look()
        settle()
        for _ in range(400):
            QApplication.processEvents()
        assert 50 < len(grid._drawn) <= grid.AHEAD + 30
    grid.verticalScrollBar().setValue(10**6)
    window.grab()
    assert (grid.items[-1], "") in grid._drawn


def test_it_looks_again(cloudflare, turn_on, monkeypatch):
    cloudflare.offers = [*OFFERS, *(offer(100 + i, "Moai", i) for i in range(1, 200))]
    window = turn_on()
    page = show(window, 3)
    pick(page.grid, "Moai")
    bar, left = rows(page).verticalScrollBar(), page.grid.verticalScrollBar()
    bar.setValue(700)
    was = left.value()
    show(window, 4), show(window, 3)
    assert len(cloudflare.asked) == 1, "not every time that you open a tab"
    cloudflare.offers, cloudflare.version = [offer(500, "Moai", 1000), *cloudflare.offers], 2
    window.shop._looked -= 60
    window.shop._clock.timeout.emit()  # after a minute
    settle()
    assert cloudflare.asked[-1] == "GET /market?after=1" and len(rows(page).items) == 202
    assert (bar.value(), left.value(), page.chosen.name) == (700, was, "Moai") and was > 0  # you don't lose where you were
    window.tabs.go(0)
    count = len(cloudflare.asked)
    window.shop._clock.timeout.emit()
    settle()
    assert len(cloudflare.asked) == count  # nobody sees it


def test_the_same_answer_for_everybody(cloudflare, turn_on):
    """Cloudflare gives that for some seconds. But what you do yourself is there at once."""
    cloudflare.offers, cloudflare.kept = OFFERS, {}
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page = show(window, 3, 2)
    assert list(cloudflare.kept) == ["/market?after=0"] and names(page) == []
    for new in (True, False):  # put it there, and then change it
        if new:
            page.listings.add.click()
            form = window.shop._selling[page]
            pick(form.grid, "Moai")
        else:
            press(page.grid, 101, "change")
        click(form.card, "+signs")
        click(form.card, "sell")
        assert names(page) == ["Moai"] and window.shop.stall.version == cloudflare.version
    assert page.grid.items[0].offer.signs == 2 and len(cloudflare.kept) == 1
    old = json.loads(cloudflare.kept["/market?after=0"][1])
    window._on_market(old | {"from": 0, "online": [99]}, newest=False)  # somebody asked this before that, and it comes now
    assert names(page) == ["Moai"] and window.shop.stall.version == cloudflare.version and any(one.online for one in window.shop.stall.offers if one.seller == "99")
    assert said(window) == ("Your offer is changed",)  # and not that it's gone
    press(page.grid, 101, "out")
    assert names(page) == [] and window.shop.stall.version == cloudflare.version


# ---------------------------------------------------------- what it sold for


def test_the_graph_of_an_item(cloudflare, turn_on):
    """The completed trades, above the listings of what you clicked."""
    day = 24 * 3600
    cloudflare.offers = OFFERS
    cloudflare.sold = {"Moai": [[5 * day, 1, 0, 4, 4, []], [2 * day, 3, 0, 4, 4, []], [600, 1, 0, 1, 1, []]], "Kazoo": [[40 * day, 1, 4, 12.4, 2, [["Moai", 2], ["Lei", 1]]]]}
    window = turn_on()
    page = show(window, 3)
    graph, below = page.listings.graph, page.listings.grid
    assert not graph.isVisible() and cloudflare.graphs == []
    top = below.y()
    pick(page.grid, "Moai")
    settle()
    assert graph.isVisible() and cloudflare.graphs == ["Moai"] and below.y() == graph.geometry().bottom() + 11 > top
    assert [(round(one.price, 2), one.title) for one in graph.dots] == [(4, "4 Star Signs"), (1.33, "3 for 4 Star Signs"), (1, "1 Star Sign")]
    assert graph.steps == [0, 1, 2, 3, 4, 5] and "Completed trades, in Star Signs" in words_of(graph.grab)
    places = [graph.place(one) for one in graph.dots]
    assert [spot.x() for spot in places] == sorted(spot.x() for spot in places) and places[0].y() < places[1].y() < places[2].y()
    assert all(graph._plot().contains(spot) for spot in places)
    mouse = QMouseEvent(QEvent.Type.MouseMove, places[1] + QPointF(6, -9), graph.mapToGlobal(places[1]), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(graph, mouse)
    assert "3 for 4 Star Signs" in words_of(graph.grab)
    graph.leaveEvent(None)
    assert "3 for 4 Star Signs" not in words_of(graph.grab)
    seen, corner = window.grab().toImage(), graph.mapTo(window, QPointF(0, 0))  # it stands out from the page behind it
    colour = lambda x, y: seen.pixelColor(*(round(at * seen.devicePixelRatio()) for at in (corner.x() + x, corner.y() + y))).name().upper()
    assert colour(graph.width() - 9, 9) == theme.CARD != theme.INSIDE == colour(graph.width() / 2, -4)
    page.listings.kinds.go(1)
    window.shop._renew()
    settle()
    assert cloudflare.graphs == ["Moai"] and graph.isVisible()  # it doesn't ask that all the time
    pick(page.grid, "Red X")
    settle()
    words = words_of(graph.grab)
    assert graph.dots == [] and "No sales of this item yet" in words and {"0", "5"} < set(words)  # with the lines and the days below it
    assert len([text for text in words if re.fullmatch(r"(?:[A-Z][a-z]+ )?\d+ [A-Z][a-z]+", text)]) > 3  # just after midnight there is room for the name of a day too
    image, plot = graph.grab().toImage(), graph._plot()
    colour = lambda x, y: image.pixelColor(round(x), round(y)).name().upper()
    assert colour(plot.center().x() - 60, plot.center().y() - 15) == theme.RED and colour(plot.left() + 3, plot.center().y() + 5) == theme.CARD
    cloudflare.unknown = ["Kazoo", "Lei"]  # somebody paid with those, and nobody ever sold them
    window.shop._sold.clear()
    window.shop._renew()
    settle()
    assert {"Paid with Kazoo, Lei", "What that is worth isn't known yet"} < set(words_of(graph.grab))
    graph.put([], "")  # as long as it's looking, there are only the lines
    assert "5" in words_of(graph.grab) and theme.RED not in {graph.grab().toImage().pixelColor(x, round(plot.center().y() - 15)).name().upper() for x in range(0, graph.width(), 5)}
    page.close_one()
    assert not graph.isVisible() and below.y() == top
    page = show(window, 3, 1)
    pick(page.grid, "Kazoo")
    settle()
    graph = page.listings.graph
    assert graph.end - graph.start > 40 * day and [one.title for one in graph.dots] == ["About 12 Star Signs"]  # worked out from what those are worth
    assert graph.dots[0].words.endswith(", 4 stars: 2 Star Signs, 2x Moai, Lei") and graph.dots[0].price == 12.4
    window.grab()
    cloudflare.sold["Kazoo"].append([1, 1, 5, 9, 9, []])
    window.shop._sold.clear()  # as after a trade of your own
    window.shop._renew()
    settle()
    assert len(graph.dots) == 2 and cloudflare.graphs == ["Moai", "Red X", "Red X", "Kazoo", "Kazoo"]


def test_the_graph_can_not_be_reached(cloudflare, turn_on, monkeypatch):
    cloudflare.sold = {"Moai": [[600, 1, 0, 4, 4, []]]}
    window = turn_on()
    page = show(window, 3)
    graph = page.listings.graph
    now = time.monotonic()
    for odd in ((500, b""), (404, b'{"error": "there is nothing here"}'), (200, b"{}"), (200, b'{"sold": 5, "unknown": []}'), (200, b'{"sold": []}')):
        cloudflare.odd = odd
        pick(page.grid, "Moai")
        settle()
        assert graph.dots == [] and market.CLOSED.rstrip(".") in words_of(graph.grab)
        page.close_one()
        now += shop.Shop.AGAIN + 1
        monkeypatch.setattr(shop.time, "monotonic", lambda now=now: now)
    cloudflare.odd = 200, b'{"sold": [[600, 1, 0, 4, 4, []], [5], "x", null, [1, 1, 0, 1, 1, 5], [500, 0, 0, 6, 6, []]], "unknown": []}'
    pick(page.grid, "Moai")
    settle()
    assert [one.title for one in graph.dots] == ["4 Star Signs", "6 Star Signs"]
    cloudflare.odd = 500, b""
    now += shop.Shop.PRICES + 1
    window.shop._renew()
    settle()
    assert len(graph.dots) == 2  # what was there stays


def test_a_graph_of_many_trades():
    now = time.time()
    sold = [prices.Sold(now - 1000 * (400 - i), 1, 0, 10 + i % 3, 10 + i % 3) for i in range(400)]
    dots = prices.dots_of(sold, 40)
    assert len(dots) == 40 and all(10 < one.price < 12 for one in dots) and dots[5].title == "About 11 Star Signs" and dots[5].words.endswith(", 10 trades")
    assert [one.at for one in dots] == sorted(one.at for one in dots) and sold[0].at <= dots[0].at and dots[-1].at <= sold[-1].at
    assert len(prices.dots_of(sold[:40], 40)) == 40 and prices.dots_of([], 40) == []
    same = [prices.Sold(now, 1, 0, 1, 1)] * 50  # all at the same moment
    assert [one.title for one in prices.dots_of(same, 40)] == ["About 1 Star Sign"]
    for one, title in (
        (prices.Sold(now, 1, 0, 1, 1), "1 Star Sign"), (prices.Sold(now, 1, 0, 1234, 1234), "1,234 Star Signs"), (prices.Sold(now, 3, 0, 4, 4), "3 for 4 Star Signs"),
        (prices.Sold(now, 1, 0, 2.52, 1, (Part("Moai"),)), "About 2.5 Star Signs"), (prices.Sold(now, 1, 0, 0.98, 0, (Part("Moai"),)), "About 1 Star Sign"),
        (prices.Sold(now, 2, 0, 25.4, 1, (Part("Moai"),)), "2 for about 25 Star Signs"),
    ):  # fmt: skip
        assert one.dot.title == title
    for high, steps in ((1, [0, 1, 2]), (0.3, [0, 1]), (4, [0, 1, 2, 3, 4, 5]), (5, [0, 2, 4, 6]), (19, [0, 5, 10, 15, 20]), (20, [0, 5, 10, 15, 20, 25]), (120, [0, 50, 100, 150]), (9999, [0, 5000, 10000, 15000])):
        assert prices.steps_to(high) == steps, high


# ---------------------------------------------------------- a beequip with what you want on it


def melody(number, stars, convert, critical, energy, *more, signs=1, name="Bob", **about):
    """A Kazoo in the Market with this on it."""
    has = [f"+{convert}% Convert Amount", f"+{critical}% Critical Power", f"-{energy}% Energy", "+Ability: Melody", *more]
    return offer(number, "Kazoo", signs, about={"Potential": f"{stars}/5", "Modifiers": has, "Waxes": 0, "WaxKinds": []}, name=name, **about)


KAZOOS = [
    melody(1, 1, 20, 20, 55, signs=1), melody(2, 3, 25, 21, 50, signs=2), melody(3, 4, 25, 30, 46, "[Hive Bonus] +4% Critical Power", signs=3, name="Eve"),
    melody(4, 5, 29, 22, 48, "[Hive Bonus] +2% Critical Power", signs=4), offer(5, "Warm Scarf", 9, about=ON_SCARF),
    offer(6, "Kazoo", 7, buying=True), offer(7, "Kazoo", 8, buying=True, about={"Potential": "4/5", "Modifiers": ["+27% Convert Amount"]}),
]  # fmt: skip


def still(page):
    """Until nothing moves anymore."""
    until(lambda: not page.stand._turn.isVisible())


def test_only_beequips_with_what_you_want(cloudflare, turn_on):
    """What you click becomes a card in the place of all of them. It starts with the lowest that every one has, and the rest is below that."""
    cloudflare.offers = KAZOOS
    window = turn_on()
    page = show(window, 3, 1)
    card, grid = page.card, page.listings.grid
    assert page.grid.isVisible() and not card.isVisible()
    pick(page.grid, "Kazoo")
    still(page)
    assert card.isVisible() and not page.grid.isVisible() and numbers(page) == [1, 2, 3, 4]
    lowest = ["+20% Convert Amount", "+20% Critical Power", "-55% Energy", "+Ability: Melody"]
    assert card.values["Modifiers"] == lowest and {"Kazoo", "Any one is fine", "With at least:", "Click a bonus to add it:", *lowest} < set(written_on(card))
    parts = lambda: {name for name, _ in card._spots}
    assert {"add:4", "add:5", "+bonus:0", "stars:5", "close"} < parts() and not {"-bonus:0", "+bonus:3", "drop:0", "reset"} & parts()
    for stars, found in ((3, [2, 3, 4]), (5, [4]), (4, [3, 4])):
        click(card, f"stars:{stars}")
        assert numbers(page) == found and f"{stars} star" in " ".join(written_on(card))
    click(card, "stars:4")  # once more, so any one is fine again
    for _ in range(5):
        click(card, "+bonus:0")
    assert card.values["Modifiers"][0] == "+25% Convert Amount" and numbers(page) == [2, 3, 4]
    click(card, "type:bonus:1")
    card._entry.setText("22")
    card.stop_asking()
    settle()
    assert numbers(page) == [3, 4]
    for _ in range(8):
        click(card, "+bonus:2")
    assert card.values["Modifiers"][2] == "-47% Energy" and numbers(page) == [3]  # of this one less is better
    click(card, "reset")
    card.grab()
    assert card.values["Modifiers"] == lowest and numbers(page) == [1, 2, 3, 4] and "reset" not in parts()
    click(card, "add:4")
    assert card.values["Modifiers"][-1] == "[Hive Bonus] +2% Critical Power" and numbers(page) == [3, 4]
    click(card, "+bonus:4")
    assert numbers(page) == [3]
    click(card, "stars:5")
    assert numbers(page) == [] and grid.words == "Nobody sells one like that now."
    click(card, "drop:4")
    assert numbers(page) == [4] and "add:4" in parts()
    page.listings.kinds.go(1)  # and for who wants to buy one it's about what they need
    assert numbers(page) == [] and grid.words == "Nobody wants to buy one like that now."
    click(card, "stars:4")
    assert numbers(page) == [7]
    click(card, "reset")
    assert numbers(page) == [7, 6]
    assert page.search.entry.text() == "" and cloudflare.graphs == ["Kazoo"]


def test_back_and_forth(cloudflare, turn_on):
    """You can close the card in every way, and what you chose is still there when you come back."""
    cloudflare.offers = KAZOOS
    window = turn_on()
    page = show(window, 3, 1)
    card, bar = page.card, page.grid.verticalScrollBar()
    close = (lambda: click(card, "close"), lambda: QTest.keyClick(window.focusWidget() or window, Qt.Key.Key_Escape), page.close_one)
    for i, closed in enumerate(close):
        pick(page.grid, "Kazoo")
        assert card.isVisible() and card.values["Modifiers"][0] == f"+{20 + i}% Convert Amount" and len(numbers(page)) == (3 if i else 4)
        far = bar.value()
        click(card, "+bonus:0")
        closed()
        assert page.grid.isVisible() and not card.isVisible() and page.chosen is None and bar.value() == far
        assert numbers(page) == [] and page.listings.grid.words == "Click a beequip to see its listings." and not page.listings.graph.isVisible()
        assert not isinstance(window.focusWidget(), QPushButton)  # the space bar would press it
    pick(page.grid, "Warm Scarf")
    assert card.get("Beequip") == "Warm Scarf" and not card.searches and numbers(page) == [5]
    window._on_market({"version": 2, "offers": KAZOOS[:4]})  # something new while you're choosing
    assert card.isVisible() and numbers(page) == [] and page.listings.grid.words == "Nobody sells Warm Scarf now."
    page.search.entry.setText("warm")
    assert card.isVisible()
    page.search.entry.setText("kaz")  # that is about something else, so there you see it
    still(page)
    assert page.grid.isVisible() and not card.isVisible() and [one.name for one in page.grid.items] == ["Kazoo"]


def test_only_what_you_can_click_lights_up(cloudflare, turn_on):
    """Reset looked like the mouse was on it, every time that the mouse was on nothing. And everything that takes something away is as
    red as the X."""
    window = turn_on()
    page = show(window, 3, 1)
    pick(page.grid, "Rose Headband")
    still(page)
    card = page.card
    where = lambda part: next(shape for name, shape in reversed(card._spots) if name == part).boundingRect()
    colour = lambda image, place: image.pixelColor(*(round(at * image.devicePixelRatio()) for at in (place.x(), place.y()))).name().upper()
    left = lambda part: QPointF(where(part).left() + 4, where(part).center().y())

    def over(place):
        """How it looks with the mouse there. Not with QTest.mouseMove(), because then the real mouse can get in between."""
        no = Qt.MouseButton.NoButton
        QApplication.sendEvent(card, QMouseEvent(QEvent.Type.MouseMove, place, card.mapToGlobal(place), no, no, Qt.KeyboardModifier.NoModifier))
        return card.grab().toImage()

    without = card.grab().toImage()
    first, second = where("type:bonus:0"), where("type:bonus:1")
    between = QPointF(first.center().x(), (first.bottom() + second.top()) / 2)
    bottom = QPointF(card.width() / 2, card.height() - 40 * card._k)  # there is Reset, but it doesn't do anything now
    assert all(card._part_at(place) == "" for place in (between, bottom, QPointF(9, 100)))
    assert over(between) == without and over(bottom) == without and over(first.center()) != without

    click(card, "add:4")
    seen = over(between)
    assert {colour(seen, left(part)) for part in ("close", "drop:4", "reset")} == {cards.RED}
    for part in ("close", "drop:4", "reset"):
        assert colour(over(where(part).center()), left(part)) == cards.RED_OVER
    assert over(between) == seen


def test_how_it_changes(cloudflare, turn_on, monkeypatch):
    """The small picture grows into the card, and goes back to its place. Nothing has to wait for that."""
    cloudflare.offers = KAZOOS
    window = turn_on()
    page = show(window, 3, 1)
    turn, seen = page.stand._turn, []
    go, steps = turn._go, lambda: [abs(b - a) for a, b in zip(seen, seen[1:])]
    monkeypatch.setattr(turn, "_go", lambda part: (seen.append(part), go(part)))
    places = lambda: (turn._from.center(), page.grid.places[[one.name for one in page.grid.items].index("Kazoo")].translated(0, -page.grid._shift).center())
    pick(page.grid, "Kazoo")
    assert turn.isVisible() and page.card.isVisible() and numbers(page) and not turn.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert places()[0] == places()[1] and turn._to == QRectF(page.card.geometry()) and turn.width() == page.grid.viewport().width()
    for part in (0.0, 0.2, 0.5, 1.0):
        go(part)
        window.grab()
    assert 0 < seen[0] < 0.1  # it starts right away
    time.sleep(0.3)  # the computer is busy with something else. Also then you see all of it
    still(page)
    assert seen == sorted(seen) and seen[-1] == 1.0 and turn._card.isNull() and max(steps()) < 0.13
    seen.clear()
    page.close_one()
    assert turn.isVisible() and page.grid.isVisible() and turn.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents) and places()[0] == places()[1]
    still(page)
    assert seen == sorted(seen, reverse=True) and seen[-1] == 0.0 and max(steps()) < 0.13
    pick(page.grid, "Kazoo")
    page.close_one()
    pick(page.grid, "Warm Scarf")  # that works right away
    assert page.card.get("Beequip") == "Warm Scarf" and turn.isVisible()
    window.resize(window.width() + 40, window.height())
    QApplication.processEvents()
    assert not turn.isVisible()
    page.open(None)
    window.tabs.go(0)
    turn.stop()
    page.open(page.grid.items[0])  # nobody sees it now
    assert not turn.isVisible() and page.chosen == page.grid.items[0]


def test_your_new_listing_is_there(cloudflare, turn_on):
    """Also when you were looking for something else."""
    window = turn_on()
    log_in(window)
    collect(window, SPICY, kazoo(1, 2, "+21% Convert Amount", "+20% Critical Power", "-55% Energy", "+Ability: Melody"))
    page = show(window, 3, 1)
    pick(page.grid, "Kazoo")
    click(page.card, "stars:5")
    page.listings.add.click()
    form = window.shop._selling[page]
    assert not page.card.isVisible() and not page.stand._turn.isVisible()
    click(form.card, "+signs")
    click(form.card, "sell")
    assert len(numbers(page)) == 1 and page.card.isVisible() and not page.card.searches


@pytest.mark.parametrize("wide, high", SIZES)
def test_the_card_of_every_beequip(cloudflare, turn_on, wide, high):
    """It's always as wide, and it scrolls when there is no room for all of it."""
    window = turn_on()
    window.resize(wide, high)
    page = show(window, 3, 1)
    card, sheet, seen = page.card, page.stand._sheet, set()
    bar = sheet.verticalScrollBar()
    for one in list(page.grid.items)[:: 1 if high == 600 else 5]:
        page.open(one)
        page.stand._turn.stop()
        seen.add(card.width())
        more = card.height() + 2 * page.grid.EDGE - sheet.height()
        assert bar.isVisible() and bar.maximum() == max(0, more) and card.y() == page.grid.EDGE and card.geometry().right() < sheet.viewport().width(), one.name
        bar.setValue(bar.maximum())
        assert card.geometry().bottom() < sheet.height()
        texts = card.values["Modifiers"]
        assert len(texts) == sum(bonus.always for bonus in one.bonuses) and len(card._to_add()) == len(one.bonuses) - len(texts)
        card.grab()
    assert len(seen) == 1


# ---------------------------------------------------------- what you put there yourself


def test_selling_a_sticker(cloudflare, turn_on):
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page = show(window, 4, 1)
    pick(page.grid, "Moai")
    assert page.card.values["Sell"] == "Sell" and page.card.values["Yours"] == ("In Book: 3",)
    click(page.card, "sell")
    form = window.shop._selling[page]
    assert form.isVisible() and not page.grid.isVisible() and not page.card.isVisible() and page.search.entry.placeholderText() == "Search an item"
    assert form.sale.most == 3 and "sell" not in [name for name, _ in form.card._spots] and form.heading == "Click what you want for it"
    click(form.card, "+amount")
    click(form.card, "+signs")
    click(form.card, "type:signs")
    form.card._entry.setText("12")
    QTest.keyClick(form.card._entry, Qt.Key.Key_Return)
    for name in ("Saturn", "Red X", "Saturn"):  # you can want everything, also what you don't have
        pick(form.grid, name)
    page.search.entry.setText("offline")
    assert [one.name for one in form.grid.items] == ["Offline Voucher"] and len(form.grid.bars) == 5
    pick(form.grid, "Offline Voucher")
    click(form.card, "less:1")
    click(form.card, "less:0")
    assert (form.sale.amount, form.sale.signs, form.sale.wants) == (2, 12, (Part("Saturn"), Part("Offline Voucher")))
    window.grab()
    click(form.card, "sell")
    assert cloudflare.letters == [{"item": "Moai", "bee": None, "amount": 2, "signs": 12, "wants": [["Saturn", 1], ["Offline Voucher", 1]], "instead": None}]
    assert not form.isVisible() and page.grid.isVisible() and page.card.isVisible() and page.search.entry.text() == ""
    assert said(window) == ("Moai is in the Market",) and page.to_sell(page.grid.chosen) == 1
    click(page.card, "sell")
    assert form.sale.most == 1 and "The only one that you" in written_on(form.card)  # the other two are for sale
    click(form.card, "+signs")
    click(form.card, "sell")
    assert page.card.values["Sell"] == "In the Market"
    window.shop.pages[2].listings.kinds.go(1)
    window.shop.pages[2].search.entry.setText("something else")  # you don't look there now
    click(page.card, "sell")
    page = window.shop.pages[2]
    assert window.tabs.now == 3 and page.isVisible() and names(page) == ["Moai", "Moai"] and sorted(row.offer.amount for row in page.grid.items) == [1, 2]


def test_selling_a_beequip(cloudflare, turn_on):
    window = turn_on()
    log_in(window)
    collect(window, SPICY, SCARF, MANY)
    page = show(window, 4, 0)
    pick(page.grid, "Warm Scarf")
    click(page.card, "sell")
    form = window.shop._selling[page]
    assert "2 bonuses, 1 wax used" in written_on(form.card)
    pick(form.grid, "Kazoo")
    click(form.wish, "done")
    window.grab()
    click(form.card, "sell")
    assert cloudflare.letters == [{"item": "Warm Scarf", "bee": [4, 7], "amount": 1, "signs": 0, "wants": [["Kazoo", 1]], "instead": None}]
    assert page.card.values["Sell"] == "In the Market"
    page = show(window, 3, 1)
    pick(page.grid, "Warm Scarf")
    assert names(page) == ["Warm Scarf"] and dict(rows(page).items[0].offer.about) == {**ON_SCARF, "Modifiers": tuple(SCARF["Modifiers"]), "WaxKinds": ("Soft Wax",)}


def test_what_a_beequip_needs_to_have(cloudflare, turn_on):
    """How many stars, which bonuses and how high. For one that you want for what you sell, and also later on."""
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page = show(window, 4, 1)
    pick(page.grid, "Moai")
    click(page.card, "sell")
    form = window.shop._selling[page]
    pick(form.grid, "Kazoo")
    assert form.wish.isVisible() and not form.grid.isVisible() and form.heading == "What does it need at least?"
    assert {"Kazoo", "Any one is fine", "Click a bonus to add it:"} < set(written_on(form.wish))
    parts = lambda: {name for name, _ in form.wish._spots}
    every = ["+20% Convert Amount", "+20% Critical Power", "-55% Energy", "+Ability: Melody"]  # every Kazoo has that, so there is nothing to choose
    assert form.wish.values["Modifiers"] == every and form.sale.wants == (Part("Kazoo"),)
    assert {"add:4", "add:5", "+bonus:0", "type:bonus:0", "+bonus:2"} <= parts() and not [part for part in parts() if part.startswith("drop")]
    assert not {"add:0", "add:3", "-bonus:0", "+bonus:3"} & parts()
    for part, words in (("stars:4", "4 stars or more"), ("stars:5", "Only with 5 stars"), ("stars:5", "Any one is fine"), ("stars:1", "1 star or more"), ("stars:3", "3 stars or more")):
        click(form.wish, part)
        assert words in written_on(form.wish)
    for number in (5, 4):
        click(form.wish, f"add:{number}")
        assert f"add:{number}" not in parts()
    more = ["[Hive Bonus] +2% Critical Power", "[Hive Bonus] +1% Super-Crit Power"]
    assert form.wish.values["Modifiers"] == [*every, *more]  # in the order of the list, and with the least that it can be
    form.wish.grab()
    assert {"drop:4", "drop:5"} <= parts() and not {"drop:0", "drop:3"} & parts()
    assert dict(form.sale.wants[0].about)["Modifiers"] == tuple(more)
    click(form.wish, "drop:5")
    click(form.wish, "+bonus:0")
    click(form.wish, "+bonus:0")
    click(form.wish, "-bonus:0")
    assert form.wish.values["Modifiers"][0] == "+21% Convert Amount"
    click(form.wish, "type:bonus:0")
    form.wish._entry.setText("+27")
    window.grab()
    click(form.wish, "done")  # and that also takes what you were typing
    assert form.grid.isVisible() and not form.wish.isVisible()
    assert form.sale.wants == (Part("Kazoo", 1, (("Potential", "3/5"), ("Modifiers", ("+27% Convert Amount", more[0])))),)
    assert "Kazoo: 3 stars or more, +27% Convert Amount," in written_on(form.card)
    pick(form.grid, "Kazoo")  # another one, because those can be different
    click(form.wish, "done")
    pick(form.grid, "Lei")
    click(form.card, "less:2")  # that one is still open at the left
    assert form.grid.isVisible() and [part.name for part in form.sale.wants] == ["Kazoo", "Kazoo"]
    pick(form.grid, "Red X")
    click(form.card, "wish:1")
    click(form.wish, "stars:5")
    QTest.keyClick(window, Qt.Key.Key_Escape)  # one step back
    assert form.isVisible() and form.grid.isVisible()
    pick(form.grid, "Saturn")
    pick(form.grid, "Beret")
    assert len(form.sale.wants) == 4 and form.grid.isVisible()  # there is no room for more
    click(form.card, "less:3")
    click(form.card, "sell")
    needs = {"Potential": "3/5", "Modifiers": ["+27% Convert Amount", more[0]]}
    assert cloudflare.letters[-1]["wants"] == [["Kazoo", 1, needs], ["Kazoo", 1, {"Potential": "5/5"}], ["Red X", 1]]

    page = show(window, 3, 2)
    assert [text for text in written_in(page.grid) if text in ("Kazoo", "3", "5", "+", "+27% Convert Amount", more[0], "Red X")] == ["Kazoo", "3", "+", "+27% Convert Amount", more[0], "Kazoo", "5", "Red X"]
    press(page.grid, 101, "change")
    form = window.shop._selling[page]
    click(form.card, "wish:0")
    assert form.wish.values["Modifiers"] == ["+27% Convert Amount", *every[1:], more[0]]
    click(form.wish, "drop:4")
    click(form.wish, "stars:3")
    click(form.wish, "type:bonus:0")
    form.wish._entry.setText("3")  # that is less than it can be, so it's the least
    click(form.wish, "done")
    click(form.card, "sell")
    assert cloudflare.letters[-1]["wants"] == [["Kazoo", 1], ["Kazoo", 1, {"Potential": "5/5"}], ["Red X", 1]] and cloudflare.letters[-1]["instead"] == 101
    assert said(window) == ("Your offer is changed",)


def shown(page):
    """What is in your listings: the names of the groups, and the numbers of the listings in them."""
    return [(group.name, [row.offer.number for row in group.items]) for _, group in page.grid.bars]


def test_your_listings(cloudflare, turn_on):
    """What you sell and what you want to buy are apart, with the same two buttons as on the other pages. Only here those also say how many
    there are, whatever you search for."""
    yours = dict(seller="4815", name="Zoë")
    cloudflare.offers = [
        offer(1, "Moai", 4, **yours), offer(2, "Warm Scarf", 9, about=ON_SCARF, **yours), offer(3, "Moai", 1), offer(4, "Saturn", 1, buying=True, **yours),
        offer(5, "Kazoo", 2, buying=True, **yours),
    ]  # fmt: skip
    window = turn_on()
    log_in(window)
    collect(window, SPICY, SCARF, MANY)
    page = show(window, 3, 2)
    kinds, entry = page.listings.kinds, page.search.entry
    many = lambda: [int(re.fullmatch(rf"{name} \((\d+)\)", text)[1]) for name, text in zip(("Want to sell", "Want to buy"), kinds.names)]
    assert kinds.isVisible() and shown(page) == [("Beequips", [2]), ("Stickers", [1])] and many() == [2, 2]
    assert kinds.accessibleName() == "Want to sell (2), Want to buy (2)" and window.shop.pages[0].listings.kinds.names == ["Want to sell", "Want to buy"]
    QTest.mouseClick(kinds, Qt.MouseButton.LeftButton, pos=kinds.place(1).center().toPoint())
    assert shown(page) == [("Beequips", [5]), ("Stickers", [4])]
    entry.setText("saturn")
    assert shown(page) == [("Beequips", []), ("Stickers", [4])]
    kinds.go(0)
    assert shown(page) == [("Beequips", []), ("Stickers", [])] and page.grid.words == "Nothing found for \u201csaturn\u201d." and many() == [2, 2]
    window.grab()

    kinds.go(1)
    page.listings.add.click()
    form = window.shop._selling[page]
    assert form.sale == selling.Sale(buying=True) and form.heading == "Click what you want to buy"  # that is what you're looking at
    click(form.card, "kind:0")
    pick(form.grid, "Saturn")
    click(form.card, "+signs")
    click(form.card, "sell")
    assert entry.text() == "" and kinds.now == 0 and shown(page) == [("Beequips", [2]), ("Stickers", [101, 1])]  # so that you see it
    assert many() == [3, 2]
    cloudflare.offers, cloudflare.version = cloudflare.offers[1:], 9
    window.shop.look(newest=True)
    settle()
    for number in (1, 2):
        press(page.grid, number, "out")
    assert shown(page) == [("Beequips", []), ("Stickers", [])] and page.grid.words == "You don't sell anything now."
    left = many()
    kinds.go(1)
    for number in (4, 5):
        press(page.grid, number, "out")
    assert page.grid.words == "You don't want to buy anything now." and left == [0, 2] and many() == [0, 0]
    window._on_left(window.account.person)
    window.account.put(None)
    window._save_account()
    assert kinds.names == ["Want to sell", "Want to buy"]  # without you there is nothing to count


def test_how_many_listings_you_have(cloudflare, turn_on):
    """As long as it never could reach the Market, nobody knows that."""
    cloudflare.odd = 500, b"no"
    window = turn_on()
    log_in(window)
    page = show(window, 3, 2)
    assert window.shop.stall.words and page.listings.kinds.names == ["Want to sell", "Want to buy"]
    cloudflare.odd = None
    yours = dict(seller="4815", name="Zo\u00eb")
    cloudflare.offers = [offer(1, "Moai", 4, **yours), offer(2, "Red X", 1), offer(3, "Kazoo", 2, buying=True), *(offer(4 + i, "Saturn", 1 + i, **yours) for i in range(57))]
    window.shop.look(newest=True)
    settle()
    assert page.listings.kinds.names == ["Want to sell (58)", "Want to buy (0)"]
    room = page.listings.kinds.place(0).width() - 20
    assert max(wide_of(f"{name} (60)", 18) for name in listings.Listings.KINDS) < room  # that is the most, and its letters don't get smaller


def test_a_price_stays_for_a_while(cloudflare, turn_on, monkeypatch):
    """Cloudflare says for how long. Until then the button is gray with a lock on it, and a click says when you can change it."""
    yours = dict(seller="4815", name="Zoë")
    cloudflare.offers = [offer(1, "Moai", 4, **yours) | {"fixed": 200}, offer(2, "Red X", 4, **yours), offer(3, "Saturn", 1, buying=True, **yours) | {"fixed": 100}]
    cloudflare.offers.append(offer(4, "Brown Cub Skin", 1, buying=True) | {"fixed": 300})  # that is somebody else's business
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page, later = show(window, 3, 2), window.shop._unlock
    drawn = []
    monkeypatch.setattr(listings.icons, "paint", lambda p, name, *_: drawn.append(name))
    monkeypatch.setattr(listings, "draw_button", lambda p, box, text, size, look, on, works, down: drawn.append((text, works)))

    def buttons(number, grid=page.grid):
        drawn.clear()
        written_in(grid, number)
        return [one for one in drawn if one == "lock" or "Test" not in one[0]]

    assert buttons(1)[0] == ("Change", False) and set(buttons(1)[1:]) == {"lock", ("Unlist", True)} and buttons(2) == [("Change", True), ("Unlist", True)]
    press(page.grid, 1, "locked")
    assert said(window) == ("You can change it in 4 minutes", "A price stays for at least 5 minutes.") and not window.shop._selling
    page.listings.kinds.go(1)
    press(page.grid, 3, "locked")
    assert said(window)[0] == "You can change it in 2 minutes"
    shelf = show(window, 3)
    shelf.listings.kinds.go(1)
    pick(shelf.grid, "Brown Cub Skin")
    assert buttons(4, rows(shelf)) == [("You don't have it", False)]
    pick(shelf.grid, "Saturn")
    window.notice.lines = ()
    shelf.listings.add.click()  # you want it only once, so this is to change that
    assert said(window)[0] == "You can change it in 2 minutes" and not window.shop._selling
    press(rows(shelf), 3, "locked")

    now = time.time()
    assert later.isActive() and 80_000 < later.interval() <= 100_000  # until the first one is over
    monkeypatch.setattr(market.time, "time", lambda: now + 101)
    later.timeout.emit()
    press(rows(shelf), 3, "change")
    assert window.shop._selling[shelf].isVisible() and later.isActive() and 80_000 < later.interval() <= 99_000
    shelf.close_one()
    page = show(window, 3, 2)
    page.listings.kinds.go(0)
    assert ("Change", False) in buttons(1)
    monkeypatch.setattr(market.time, "time", lambda: now + 201)
    later.timeout.emit()
    assert buttons(1) == [("Change", True), ("Unlist", True)]


def test_a_letter_that_was_misread(cloudflare, turn_on):
    """Cloudflare writes the words of the list. It's still yours then, and another price works too."""
    window = turn_on()
    log_in(window)
    collect(window, SCARF | {"Modifiers": ["+29% Convert Ameunt (28+1)", "+26% Energv"]}, RAGE | {"Beequip": "Warm Scarf", "Potential": "2/5"})
    page = show(window, 4, 0)
    first, second = sorted(page.grid.items, key=lambda one: one.bee)
    page.open(first)
    click(page.card, "sell")
    selling = window.shop._selling[page]
    click(selling.card, "+signs")
    click(selling.card, "sell")
    assert page.card.values["Sell"] == "In the Market" and page.to_sell(second) == 1
    page = show(window, 3, 2)
    press(page.grid, 101, "change")
    click(window.shop._selling[page].card, "+signs")
    click(window.shop._selling[page].card, "sell")
    assert cloudflare.letters[-1] == {"item": "Warm Scarf", "bee": [4, 7], "amount": 1, "signs": 2, "wants": [], "instead": 101}


def test_another_price_and_out_again(cloudflare, turn_on):
    cloudflare.offers = [offer(7, "Moai", 4, [("Saturn", 1)], seller="4815", name="Zoë", amount=2), offer(8, "Moai", 1)]
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page = show(window, 3, 2)
    assert names(page) == ["Moai"] and {"You", "Change", "Unlist", "x2"} < set(written_in(page.grid)) and "Buy" not in written_in(page.grid)
    press(page.grid, 7, "change")
    form = window.shop._selling[page]
    click(form.card, "sell")
    assert cloudflare.letters == [] and not form.isVisible() and said(window) == ()  # nothing is different
    for many, step in ((3, "+amount"), (2, "-amount")):
        press(page.grid, 7, "change")
        click(form.card, step)
        click(form.card, "sell")
        assert [(one["amount"], one["signs"]) for one in cloudflare.letters] == [(3, 4), (2, 4)][: 4 - many]
    press(page.grid, 7, "change")
    assert (form.sale.most, form.sale.amount, form.sale.signs, form.sale.wants) == (3, 2, 4, (Part("Saturn"),))
    assert {"Change your offer", "Save it"} < set(written_on(form.card)) and not {"kind:0", "other"} & {name for name, _ in form.card._spots}
    click(form.card, "-signs")
    click(form.card, "sell")
    assert cloudflare.letters[-1] == {"item": "Moai", "bee": None, "amount": 2, "signs": 3, "wants": [["Saturn", 1]], "instead": 7}
    assert said(window) == ("Your offer is changed",) and [row.offer.signs for row in page.grid.items] == [3]


def test_listing_it_again(monkeypatch):
    """What goes to Cloudflare for that, and what comes back: it can take a while before it's really there."""
    asked, told = [], []
    monkeypatch.setattr(cloud, "_say", lambda *letter: asked.append(letter) or {"id": 5, "left": 540, "why": "no"})
    REAL["list_again"](ME, 5, lambda what, **more: told.append((what, more)))
    until(lambda: told)
    assert asked == [("POST", "/market", ME.key, {"again": 5})] and told == [("offered", {"sale": None, "left": 540, "why": "no", "out": 0})]


def test_taking_it_out(cloudflare, turn_on, monkeypatch):
    """The button goes down like every other one, and when you let go of it the listing is gone. It doesn't wait for Cloudflare."""
    cloudflare.offers = [offer(9, "Moai", 4, seller="4815", name="Zoë"), offer(8, "Moai", 1), offer(7, "Saturn", 1, seller="4815", name="Zoë")]
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page = show(window, 3, 2)
    grid, over, asked = page.grid, [], len(cloudflare.asked)
    look = grid.cards.draw
    monkeypatch.setattr(grid.cards, "draw", lambda p, row, wide, high, how: (over.append((row.offer.number, how)), look(p, row, wide, high, how)))
    box = grid.places[0]
    where = (dict(grid.cards.parts(grid.items[0], box.width(), box.height()))["out"].center() + box.topLeft()).toPoint()
    away = (dict(grid.cards.parts(grid.items[0], box.width(), box.height()))["change"].center() + box.topLeft()).toPoint()
    cloudflare.wait.clear()
    grid._mouse = QPointF(where)
    grid._look_below_mouse()
    QTest.mousePress(grid.viewport(), Qt.MouseButton.LeftButton, pos=where)
    grid.grab()
    assert over[-1] == (9, "out!") and len(cloudflare.asked) == asked
    grid._mouse = QPointF(away)
    grid._look_below_mouse()
    QTest.mouseRelease(grid.viewport(), Qt.MouseButton.LeftButton, pos=away)  # you changed your mind
    QApplication.processEvents()
    assert len(cloudflare.asked) == asked and names(page) == ["Moai", "Saturn"]
    window.notice.lines = ()
    for click_ in (QTest.mouseClick, QTest.mouseDClick, QTest.mouseRelease):  # a double click: by then the next one is there, and that has to stay
        click_(grid.viewport(), Qt.MouseButton.LeftButton, pos=where)
        assert names(page) == ["Saturn"]
    assert window.shop.stall.for_sale("Moai") == 0 and len(cloudflare.offers) == 3  # it didn't answer yet
    cloudflare.wait.set()
    settle()
    assert [one["id"] for one in cloudflare.offers] == [8, 7] and said(window) == ()  # you know that you did that
    cloudflare.no = 429, "too often"
    press(grid, 7, "out")
    assert said(window)[0] == "That goes too fast"
    until(lambda: names(page) == ["Saturn"])  # it's there again
    cloudflare.no = None
    press(grid, 7, "out")
    until(lambda: names(page) == [])
    assert grid.words == "You don't sell anything now." and [one["id"] for one in cloudflare.offers] == [8]


def test_who_is_not_logged_in(cloudflare, turn_on):
    window = turn_on()
    collect(window, SPICY, MANY)
    page = show(window, 4, 1)
    pick(page.grid, "Moai")
    click(page.card, "sell")
    assert said(window)[0] == "Log in first" and not window.shop._selling
    window._login = object()
    cloudflare.odd = 500, b""  # it can't bring there what you collected
    window._on_logged_in(window._login, ME)
    settle()
    click(page.card, "sell")
    assert said(window)[0] == "Your account doesn't have this yet" and not window.shop._selling
    cloudflare.odd = None
    click(page.card, "sell")
    click(page.card, "sell")
    assert window.shop._selling[page].isVisible()
    window._on_left(window.account.person)  # you log out in the middle of it
    window.account.put(None)
    window._save_account()
    assert not window.shop._selling[page].isVisible() and page.grid.isVisible()


@pytest.mark.parametrize("no, words", [
    ((409, "gone"), "You don't have that anymore"), ((409, "too many"), "You have 60 listings already"), ((409, "unknown"), "This beequip can't be sold yet"),
    ((409, "too soon"), "You can't change it yet"), ((429, "too often"), "That goes too fast"), ((500, "something went wrong"), "The Market can't be reached now"), ((400, "this is not an offer"), "The Market can't be reached now"),
])  # fmt: skip
def test_cloudflare_says_no(cloudflare, turn_on, no, words):
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page = show(window, 4, 1)
    pick(page.grid, "Moai")
    click(page.card, "sell")
    selling = window.shop._selling[page]
    click(selling.card, "+signs")
    cloudflare.no = no
    click(selling.card, "sell")
    assert said(window)[0] == words and selling.isVisible() and selling.sale.signs == 1 and not selling.busy
    cloudflare.no = None
    click(selling.card, "sell")
    assert said(window) == ("Moai is in the Market",)


def test_while_it_waits(cloudflare, turn_on):
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page = show(window, 4, 1)
    pick(page.grid, "Moai")
    click(page.card, "sell")
    selling = window.shop._selling[page]
    click(selling.card, "+signs")
    cloudflare.wait.clear()
    where = next(shape for name, shape in selling.card._spots if name == "sell").boundingRect().center().toPoint()
    for _ in range(3):
        QTest.mouseClick(selling.card, Qt.MouseButton.LeftButton, pos=where)
        selling.card.grab()
    pick(selling.grid, "Kazoo")
    assert selling.busy and selling.sale.wants == () and "sell" not in [name for name, _ in selling.card._spots]
    cloudflare.wait.set()
    settle()
    assert len(cloudflare.letters) == 1 and not selling.busy and not selling.isVisible()


def test_two_things_at_the_same_time(cloudflare, turn_on):
    """You take something out while Cloudflare still has to answer about something else."""
    cloudflare.offers = [offer(7, "Moai", 4, seller="4815", name="Zoë")]
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    yours = show(window, 3, 2)
    page = show(window, 4, 1)
    pick(page.grid, "Saturn")
    click(page.card, "sell")
    selling = window.shop._selling[page]
    click(selling.card, "+signs")
    cloudflare.wait.clear()
    window.shop._send(page, selling.sale)
    window.shop._on_offer(yours, "out", yours.grid.items[0].offer)
    selling.closed.emit()  # you don't wait for it, and start with another one
    window.shop._sell(page, next(one for one in page.grid.items if one.sticker.name == "Red X"))
    cloudflare.wait.set()
    settle()
    assert selling.isVisible() and selling.sale.item == "Red X" and not selling.busy
    assert said(window) == ("Saturn is in the Market",) and [one["item"] for one in cloudflare.offers] == ["Saturn"]


def test_your_key_does_not_work_anymore(cloudflare, turn_on):
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page = show(window, 4, 1)
    pick(page.grid, "Moai")
    click(page.card, "sell")
    selling = window.shop._selling[page]
    click(selling.card, "+signs")
    cloudflare.keys.clear()
    click(selling.card, "sell")
    assert said(window)[0] == "You're not logged in anymore" and window.account.person is None and not selling.isVisible()


def test_what_you_do_not_have_anymore(cloudflare, turn_on):
    """Cloudflare takes it out when you collect your data again."""
    cloudflare.offers = [offer(7, "Moai", 4, seller="4815", name="Zoë"), offer(8, "Saturn", 1, seller="4815", name="Zoë"), offer(9, "Moai")]
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    show(window, 3, 2)
    cloudflare.offers, cloudflare.version = cloudflare.offers[1:2], 2
    collect(window, SPICY, {"Book": {"Saturn": 2}, "Stack": {}})
    settle()
    assert said(window) == ("Unlisted: Moai", "You don't have that anymore.") and names(show(window, 3, 2)) == ["Saturn"]


def test_the_space_bar_never_starts_inspect_hive(cloudflare, turn_on):
    """What you clicked last goes away, and then the keyboard shouldn't go to the first button of the window."""
    cloudflare.offers = [offer(7, "Moai", 4, seller="4815", name="Zoë")]
    window = turn_on()
    log_in(window)
    collect(window, SPICY, SCARF, MANY)

    def right(page):
        assert window.focusWidget() is page.shelf, window.focusWidget()

    page = show(window, 4, 1)
    pick(page.grid, "Saturn")
    click(page.card, "close"), right(page)
    pick(page.grid, "Saturn")
    click(page.card, "sell")
    click(window.shop._selling[page].card, "+signs")
    click(window.shop._selling[page].card, "sell"), right(page)
    click(page.card, "sell")
    click(window.shop._selling[page].card, "type:signs")
    click(window.shop._selling[page].card, "close"), right(page)
    page.search.entry.setFocus()
    page.search.entry.setText("moai")  # then it's still in that field
    assert not page.card.isVisible() and window.focusWidget() is page.search.entry
    page = show(window, 3, 2)
    press(page.grid, 7, "change")
    click(window.shop._selling[page].card, "close")
    assert window.focusWidget() is page.inside


def test_a_new_offer(cloudflare, turn_on):
    """With one button, that is always there. First you choose what it's about."""
    window = turn_on()
    page = show(window, 3)
    page.listings.add.click()
    assert said(window)[0] == "Log in first"
    log_in(window)
    page.listings.add.click()
    assert said(window) == ("Press Inspect hive first", "Then HiveHub knows what you have.") and not window.shop._selling
    collect(window, SPICY, SCARF, kazoo(3, 3, "+Ability: Melody"), SIGNS)
    show(window, 3)
    page.listings.add.click()
    form = window.shop._selling[page]
    assert form.isVisible() and form.heading == "Click what you want to sell" and form.sale == selling.Sale()
    assert "Put it in the Market" not in written_on(form.card) and {"New offer", "Click at the left", "what you want to sell"} < set(written_on(form.card))
    have = ["Beret", "Kazoo", "Warm Scarf", "Leo Star Sign", "Libra Star Sign", "Moai", "Red X", "Saturn"]
    assert sorted(one.name for one in form.grid.items) == sorted(have)  # and nothing else
    assert [group.name for _, group in form.grid.bars] == ["Beequips", "Cub Skins", "Hive Skins", "Vouchers", "Stickers"]
    assert {one.name: one.have for one in form.grid.items}["Moai"] == 3
    pick(form.grid, "Moai")
    assert form.heading == "Click what you want for it" and len(form.grid.items) > 100
    click(form.card, "other")  # something else
    assert form.sale.item == "" and len(form.grid.items) == len(have)
    pick(form.grid, "Warm Scarf")
    assert (form.sale.bee, form.sale.about) == ((4, 7), beequips_of({(3, 6): SCARF}, {})[0].sold)
    click(form.card, "+signs")
    click(form.card, "sell")
    assert cloudflare.letters == [{"item": "Warm Scarf", "bee": [4, 7], "amount": 1, "signs": 1, "wants": [], "instead": None}] and not form.isVisible()
    assert page.chosen is None and numbers(page) == []  # that isn't a sticker, so it's not on this page
    page.listings.add.click()
    assert "Warm Scarf" not in [one.name for one in form.grid.items]  # that is for sale already
    page.close_one()

    pick(page.grid, "Moai")  # with something open at the left it's about that
    page.listings.add.click()
    assert (form.sale.item, form.sale.most, form.sale.buying) == ("Moai", 3, False)
    page.close_one()
    pick(page.grid, "Baby Bee Sticker" if any(name_of(one) == "Baby Bee Sticker" for one in page.grid.items) else "Cub Buddy Voucher")
    page.listings.add.click()  # you don't have it, so you can only buy that
    assert form.sale.buying and form.sale.item == name_of(page.grid.chosen)
    click(form.card, "kind:0")
    assert not form.sale.buying and form.sale.item == ""
    page.close_one()
    page = show(window, 3, 2)
    page.listings.add.click()
    assert window.shop._selling[page].heading == "Click what you want to sell"


def test_you_see_what_you_just_listed(cloudflare, turn_on):
    """Also when it's far down in the list, and with something else open or searched."""
    cloudflare.offers = [offer(1, "Saturn", 1), offer(2, "Saturn", 2, buying=True)]
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page = show(window, 3)
    page.listings.kinds.go(1)
    assert search(page, "bob") == [2]
    page.listings.add.click()
    form = window.shop._selling[page]
    assert page.search.entry.text() == ""  # this is to search in the form
    page.search.entry.setText("sat")
    click(form.card, "kind:0")
    pick(form.grid, "Saturn")
    click(form.card, "+signs")
    click(form.card, "sell")
    assert page.chosen.name == "Saturn" and not page.listings.buying and sorted(numbers(page)) == [1, 101] and page.listings.graph.isVisible()
    assert page.search.entry.text() == "" and len(page.grid.items) > 200  # what you searched was about something else
    place = page.grid.places[page.grid.items.index(page.grid.chosen)].translated(0, -page.grid.verticalScrollBar().value())
    assert 0 <= place.top() and place.bottom() <= page.grid.viewport().height()


def test_what_you_searched_comes_back(cloudflare, turn_on):
    """After something was on top of the page. That uses the same field."""
    cloudflare.offers = [offer(1, "Moai", 1), offer(7, "Moai", 4, seller="4815", name="Zoë")]
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page, entry = show(window, 3), window.shop.pages[0].search.entry
    assert search(page, "moai zoë") == [7]
    press(rows(page), 7, "change")
    assert entry.text() == ""
    entry.setText("cub")
    page.close_one()
    assert (entry.text(), entry.placeholderText(), numbers(page)) == ("moai zoë", "Search a sticker or player", [7])
    press(rows(page), 7, "change")
    click(window.shop._selling[page].card, "+signs")
    click(window.shop._selling[page].card, "sell")
    assert entry.text() == "moai zoë" and [row.offer.signs for row in rows(page).items] == [5]
    window._on_left(window.account.person)
    window.account.put(None)
    window._save_account()  # nothing is on top of the page, so nothing happens with what you typed
    assert entry.text() == "moai zoë"


def test_what_you_want_to_buy(cloudflare, turn_on):
    window = turn_on()
    log_in(window)
    collect(window, SPICY, SCARF, kazoo(3, 3, "+Ability: Melody"), kazoo(4, 5, "+Ability: Melody", "+22% Convert Amount", bee="Shy"), SIGNS)
    page = show(window, 3)
    page.listings.kinds.go(1)
    page.listings.add.click()
    form = window.shop._selling[page]
    assert form.sale.buying and form.heading == "Click what you want to buy" and len(form.grid.items) > 100
    pick(form.grid, "Moai")
    assert form.heading == "Click what you give for it" and {"How many?", "What do you give for it?", "You have 4"} < set(written_on(form.card))
    have = ["Beret", "Kazoo", "Leo Star Sign", "Libra Star Sign", "Moai", "Red X", "Saturn", "Warm Scarf"]
    assert sorted(one.name for one in form.grid.items) == have and {one.name: one.have for one in form.grid.items}["Kazoo"] == 2
    for part in ("+amount", *["+signs"] * 6):
        click(form.card, part)
    assert form.sale.signs == 4 and "What do you give for these 2?" in written_on(form.card)  # that is all of them
    for _ in range(4):
        pick(form.grid, "Leo Star Sign")
    assert form.sale.wants == (Part("Leo Star Sign", 3),) and form.sale.signs == 1
    click(form.card, "less:0")
    click(form.card, "+signs")
    pick(form.grid, "Kazoo")
    assert form.owns.isVisible() and form.heading == "Which one do you give?" and [own.one.bee for own in form.owns.items] == ["Rage", "Shy"]
    window.grab()
    page.search.entry.setText("shy")
    assert [own.one.bee for own in form.owns.items] == ["Shy"]
    page.search.entry.clear()
    form.back.click()
    assert form.grid.isVisible() and len(form.sale.wants) == 1
    pick(form.grid, "Kazoo")
    press_own(form.owns, "Shy")
    assert form.grid.isVisible() and form.sale.wants[1] == Part("Kazoo", 1, tuple({**on(kazoo(4, 5)), "Modifiers": ("+Ability: Melody", "+22% Convert Amount"), "WaxKinds": ()}.items()), (4, 1))
    pick(form.grid, "Kazoo")  # there is only one left now
    pick(form.grid, "Kazoo")
    assert [part.bee for part in form.sale.wants] == [None, (4, 1), (3, 1)] and "Kazoo: 3 stars, +Ability: Melody" in written_on(form.card)
    click(form.card, "less:2")
    click(form.card, "sell")
    assert cloudflare.letters == [{"item": "Moai", "buying": True, "about": None, "amount": 2, "signs": 2, "wants": [["Leo Star Sign", 2], ["Kazoo", 1, [4, 1]]], "instead": None}]
    assert said(window) == ("Moai is in the Market",) and numbers(page) == [101] and page.listings.buying
    assert {"2 Star Signs", "2x Leo Star Sign", "Kazoo", "5", "+22% Convert Amount"} < set(written_in(rows(page)))
    assert page.chosen.name == "Moai"  # so that you see it
    page.listings.add.click()  # you want it only once, so this is to change that
    assert (form.sale.number, form.sale.amount, form.sale.signs, [part.bee for part in form.sale.wants]) == (101, 2, 2, [None, (4, 1)])
    page.close_one()

    page = show(window, 3, 1)
    page.listings.kinds.go(1)
    pick(page.grid, "Snowglobe")
    page.listings.add.click()
    form = window.shop._selling[page]
    assert form.wish.isVisible()  # first what it needs
    assert {"Any one", "+30% Bomb Pollen", "+Ability: Snowglobe Shake"} < set(written_on(form.card))  # what every one has
    click(form.wish, "stars:4")
    click(form.wish, "+bonus:0")
    click(form.wish, "add:1")
    least = "+31% Bomb Pollen"
    assert {"or more", least, "+1% Ability Rate", "+Ability: Snowglobe Shake"} < set(written_on(form.card))
    click(form.wish, "drop:1")
    click(form.wish, "done")
    click(form.card, "+signs")
    click(form.card, "sell")
    needs = {"Potential": "4/5", "Modifiers": [least]}
    assert cloudflare.letters[-1] == {"item": "Snowglobe", "buying": True, "about": needs, "amount": 1, "signs": 1, "wants": [], "instead": None}
    assert {"It needs at least:", least, "4", "+"} < set(written_in(rows(page)))
    press(rows(page), 102, "change")
    click(form.card, "wish")
    click(form.wish, "stars:4")
    click(form.wish, "-bonus:0")
    click(form.wish, "done")
    click(form.card, "sell")
    assert cloudflare.letters[-1]["about"] is None and "Any one is fine:" in written_in(rows(page))
    page = show(window, 3, 2)
    page.listings.kinds.go(1)
    assert [(group.name, [row.offer.item for row in group.items]) for _, group in page.grid.bars] == [("Beequips", ["Snowglobe"]), ("Stickers", ["Moai"])]


def press_own(grid, bee):
    """This one, of the beequips that you can choose from."""
    at = next(i for i, own in enumerate(grid.items) if own.one.bee == bee)
    box = grid.places[at]
    where = dict(grid.cards.parts(grid.items[at], box.width(), box.height()))["this"].center() + box.topLeft()
    QTest.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=(where - QPointF(0, grid.verticalScrollBar().value())).toPoint())
    settle()


def test_which_one_you_sell(cloudflare, turn_on):
    """With more of the same beequip you choose one."""
    window = turn_on()
    log_in(window)
    collect(window, SPICY, SCARF, RAGE | {"Beequip": "Warm Scarf", "Potential": "4/5", "Modifiers": ["+15% Energy"]}, MANY)
    page = show(window, 3, 1)
    pick(page.grid, "Warm Scarf")
    page.listings.add.click()
    form = window.shop._selling[page]
    assert form.owns.isVisible() and form.heading == "Which one do you want to sell?" and sorted(own.one.bee for own in form.owns.items) == ["Rad", "Rage"]
    assert {"Rad Bee", "Rage Bee", "This one", "+26% Energy"} < {text for at in (0, 1) for text in written_at(form.owns, at)}
    window.grab()
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert form.isVisible() and form.heading == "Click what you want to sell"
    pick(form.grid, "Warm Scarf")
    press_own(form.owns, "Rad")
    assert form.grid.isVisible() and form.sale.bee == (4, 7) and dict(form.sale.about)["Potential"] == "1/5"
    window._on_left(window.account.person)
    window.account.put(None)
    window._save_account()
    assert not form.isVisible() and page.listings.isVisible()


def test_what_you_gave_away(cloudflare, turn_on):
    """What you give for something has to be yours too. Cloudflare takes it out when you collect your data again."""
    cloudflare.offers = [offer(7, "Red X", 0, [("Kazoo", 1, on(kazoo(3, 3))), ("Moai", 1)], seller="4815", name="Zoë", buying=True)]
    window = turn_on()
    log_in(window)
    collect(window, SPICY, kazoo(3, 3), SIGNS)
    page = show(window, 3, 2)
    page.listings.kinds.go(1)
    press(page.grid, 7, "change")
    form = window.shop._selling[page]
    assert form.sale.wants[0].bee == (3, 1)
    click(form.card, "sell")
    assert cloudflare.letters == [] and not form.isVisible()  # that is what it says already
    collect(window, SPICY, kazoo(3, 5), SIGNS)
    press(page.grid, 7, "change")
    assert form.sale.wants == (Part("Moai"),)  # that Kazoo isn't yours anymore
    click(form.card, "sell")
    assert cloudflare.letters[-1]["wants"] == [["Moai", 1]] and cloudflare.letters[-1]["instead"] == 7  # so now that is different
    cloudflare.offers, cloudflare.version = [], 9
    collect(window, SPICY, SIGNS)
    settle()
    assert said(window) == ("Unlisted: Red X", "You don't have what you give for that anymore.")


def test_beequips_that_no_bee_wears(cloudflare, turn_on):
    """You can sell those too, and give them for something."""
    window, bare = turn_on(), lambda *about: {name: value for name, value in kazoo(*about).items() if name not in ("Column", "Row", "Bee", "Level")}
    log_in(window)
    collect(window, SPICY, kazoo(3, 2), {"Case": [bare(0, 3)]}, {"Storage": [bare(0, 4), bare(0, 5, "+Ability: Melody")]}, SIGNS)
    page = show(window, 4)
    page.open(next(one for one in page.grid.items if one.place == (0, 1)))
    assert "In your Beequip Case" in written_on(page.card) and "Worn by:" not in written_on(page.card)
    click(page.card, "sell")
    form = window.shop._selling[page]
    assert (form.sale.bee, form.sale.item) == ((0, 1), "Kazoo")
    click(form.card, "+signs")
    click(form.card, "sell")
    settle()
    assert cloudflare.letters[-1]["bee"] == [0, 1] and cloudflare.offers[0]["about"]["Potential"] == "3/5"
    # somebody wants one, and then you can choose out of all four
    cloudflare.offers, cloudflare.version = [offer(14, "Kazoo", 2, buying=True)], 7
    window.shop.look()
    settle()
    page = show(window, 3, 1)
    page.listings.kinds.go(1)
    pick(page.grid, "Kazoo")
    asked = []
    window.shop.trades.answer = lambda one, **more: asked.append(more)
    press(page.listings.grid, 14, "sell")
    grid = window.shop._choosing[page].grid
    found = {own.one.place: written_at(grid, at) for at, own in enumerate(grid.items)}
    where = {(3, 1): "Rage Bee", (0, 1): "Beequip Case", (0, 2): "Beequip Storage", (0, 3): "Beequip Storage"}
    assert found.keys() == where.keys() and all(where[place] in words for place, words in found.items())
    page.search.entry.setText("storage")
    assert sorted(own.one.place for own in grid.items) == [(0, 2), (0, 3)]
    press_own(grid, "")
    assert asked == [{"bee": [0, 2]}]


def test_what_you_have():
    """Which of these prices can you pay?"""
    hive = {(i, 0): bee for i, bee in enumerate((kazoo(1, 1), kazoo(2, 4, "+Ability: Melody"), kazoo(3, 5), SCARF))}
    have = Having({"Moai": 3, "Leo Star Sign": 2, "Aries Star Sign": 3}, beequips_of(hive, {}))
    good, melody = (("Potential", "4/5"),), (("Modifiers", ("+Ability: Melody",)),)
    for price, lacks in (
        ([Part("", 5)], ()), ([Part("", 6)], (0,)), ([Part("", 4), Part("Leo Star Sign", 1)], ()), ([Part("", 5), Part("Leo Star Sign", 1)], (0,)),
        ([Part("Moai", 3), Part("Leo Star Sign", 3), Part("Saturn")], (1, 2)), ([Part("Kazoo", 3)], ()), ([Part("Moai"), Part("Kazoo", 4)], (1,)), ([Part("Lei")], (0,)),
        ([Part("Kazoo", 1, good)] * 2, ()), ([Part("Kazoo", 1, good)] * 3, (2,)), ([Part("Kazoo"), Part("Kazoo", 1, good), Part("Kazoo", 1, melody)], ()),
        ([Part("Kazoo", 1, melody), Part("Kazoo", 1, melody)], (1,)), ([Part("Kazoo", 99)], (0,)),
    ):  # fmt: skip
        assert have.lacks(price) == lacks, price
    of_all = lambda beequips: [stars_in(dict(one.about)) for one in beequips]
    stars = lambda needs, *chosen: of_all(have.choices(needs, chosen))
    needs = [Part("Kazoo"), Part("Kazoo", 1, good), Part("Kazoo", 1, melody)]
    assert stars(needs) == [1] and stars(needs[:2]) == [1, 4, 5]  # the others have to be left
    assert stars(needs[1:]) == [5] and stars([needs[1], needs[0]], have.beequips[2]) == [1, 4]
    unknown = Having(None, beequips_of(hive, {}))
    assert unknown.lacks([Part("", 5), Part("Moai", 9), Part("Lei")]) == (2,)  # it never looked in the Sticker Book
    stall = market.Stall()
    stall.me = "4815"
    yours = [offer(1, "Moai", 1, amount=2, seller="4815"), offer(2, "Kazoo", 1, about=on(hive[2, 0]), seller="4815")]
    stall.put({"version": 1, "offers": [*yours, offer(3, "Kazoo", 1, about=on(hive[0, 0]))]})
    left = stall.unsold(have)
    assert left.book == {"Moai": 1, "Leo Star Sign": 2, "Aries Star Sign": 3} and of_all(left.beequips) == [1, 4, 1]


def test_the_letters_about_a_price(cloudflare, turn_on):
    """Cloudflare looks whether the price that you saw is still the same, so what goes back has to be exactly that."""
    wants = [["Kazoo", 1, {"Potential": "4/5", "Modifiers": ["+20% Convert Amount"]}], ["Moai", 2], ["Lei", 3], ["Kazoo", 1, on(SCARF)]]
    one: Offer = market.read_offer(offer(1, "Moai", 1, wants))
    assert json.dumps([part.letter() for part in one.wants]) == json.dumps(wants)
    assert [part.words for part in one.price] == ["1 Star Sign", "Kazoo", "2x Moai", "3x Lei", "Kazoo"]


def test_escape(cloudflare, turn_on):
    window = turn_on()
    log_in(window)
    collect(window, SPICY, MANY)
    page = show(window, 4, 1)
    pick(page.grid, "Moai")
    click(page.card, "sell")
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert not window.shop._selling[page].isVisible() and page.card.isVisible() and page.search.entry.placeholderText() == "Search a sticker"
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert not page.card.isVisible()
    click_x = lambda: click(window.shop._selling[page].card, "close")
    pick(page.grid, "Saturn")
    click(page.card, "sell")
    assert window.shop._selling[page].sale.item == "Saturn"
    click_x()
    assert page.card.isVisible() and page.card.values["Sticker"].name == "Saturn"


def test_how_long_ago():
    stall = market.Stall()
    for age, words in ((0, "Just now"), (59, "Just now"), (61, "1 minute ago"), (3599, "59 minutes ago"), (7300, "2 hours ago"), (90_000, "1 day ago"), (900_000, "10 days ago")):
        stall.put({"version": 1, "offers": [offer(1, "Moai", age=age)]})
        assert stall.ago(stall.offers[0]) == words
