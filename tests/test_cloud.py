"""Your account: what you collected is there too, and on your other computers. With a pretend Cloudflare that does the same as worker/index.js."""
import gzip
import http.server
import json
import threading
import time
import urllib.parse

import pytest
import waiting
from PySide6.QtWidgets import QApplication
from waiting import until

from hivehub import cloud, files, line, roblox
from hivehub import window as window_file

SYNC, LOG_OUT = cloud.sync, cloud.log_out  # the real ones, because the windows of the other tests don't have those
ME, OTHER = roblox.Person("4815", "Zoë", "zoe_bees", b"", "my key"), roblox.Person("99", "Bob", "bob", b"", "his key")
SPICY = {"Column": 1, "Row": 1, "Bee": "Spicy", "Level": 16, "Gifted": "yes", "Bond": "1M / 5M", "Beequip": "Beret"}
RAGE = {"Column": 2, "Row": 9, "Bee": "Rage", "Level": 12, "Beequip": "", "Combo": []}
BOOK = {"Book": {"Moai": 2, "Red X": 1}, "Stack": {"Red X": True, "Saturn": True, "Moai": False}}
WORN = {
    "Buffs": {"Polar Power": 316}, "Items": [["Demon Mask", "+25% Pollen"]], "Vouchers": [["x2 Bee Gather"]], "Stats": [["Convert Rate", "6938%"]],
    "Badges": [["Quest", 4, 0.2526, "1,263"]],
}  # fmt: skip


class Cloudflare:
    def __init__(self) -> None:
        self.keys = {"my key": "4815", "his key": "99"}  # who is logged in
        self.accounts: dict[str, tuple[int, dict]] = {}  # when it was collected, and that itself
        self.trades: list[dict] = []  # what everybody sold and bought
        self.asked: list[str] = []
        self.odd: tuple[int, bytes] | None = None  # something else than it should answer
        self.wait = threading.Event()  # until this it doesn't answer
        self.wait.set()
        self.packs = False  # whether it makes its answers smaller
        self.has_lines = True

    def newest(self, person: str, after: int) -> dict:
        collected, things = self.accounts.get(person, (0, None))
        return {"collected": collected} | ({"mine": things} if collected > after else {})

    def answer(self, way: str, path: str, key: str, letter: dict | None) -> tuple[int, bytes]:
        asked = urllib.parse.urlsplit(path)
        self.asked.append(f"{way} {path}")
        self.wait.wait(10)
        if self.odd:
            return self.odd
        if asked.path == "/login":
            return (200, b'{"key": "my key"}') if letter == {"token": "from Roblox"} else (403, b'{"error": "signature"}')
        if asked.path == "/logout":
            self.keys.pop(key, None)
            return 200, b"{}"
        person = self.keys.get(key)
        if not person:
            return 401, b'{"error": "log in again"}'
        if asked.path == "/account":
            return 200, json.dumps({"since": 1_797_000_000, "done": len(self.trades), "trades": self.trades}).encode()
        if way == "PUT":
            assert set(letter) == {"age", "hive", "book", "stack", "case", "storage", *(name.lower() for name in WORN)} and letter["age"] >= 0
            collected = round(time.time() - letter.pop("age"))
            if letter == self.accounts.get(person, (0, None))[1]:  # it's the same as what is there
                return 200, json.dumps({"collected": self.accounts[person][0]}).encode()
            if collected >= self.accounts.get(person, (0, None))[0]:
                self.accounts[person] = collected, letter
                return 200, json.dumps({"collected": collected}).encode()
            return 200, json.dumps(self.newest(person, 0)).encode()
        return 200, json.dumps(self.newest(person, int(dict(urllib.parse.parse_qsl(asked.query))["after"]))).encode()


@pytest.fixture
def there(monkeypatch):
    here = Cloudflare()

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            sent = self.rfile.read(int(self.headers["Content-Length"] or 0))
            number, words = here.answer(self.command, self.path, (self.headers["Authorization"] or "").removeprefix("Bearer "), json.loads(sent) if sent else None)
            self.send_response(number)
            if self.headers["Accept-Encoding"] == "gzip" and here.packs:
                words = gzip.compress(words)
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(words)))
            self.end_headers()
            self.wfile.write(words)

        do_POST = do_PUT = do_DELETE = do_GET

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(cloud, "ADDRESS", f"http://127.0.0.1:{server.server_port}")
    yield here
    here.wait.set()
    server.shutdown()
    server.server_close()


@pytest.fixture
def computer(there, make_window, monkeypatch):
    """Turns on another computer, with nothing on it, or this one again."""
    monkeypatch.setattr(cloud, "sync", SYNC)
    monkeypatch.setattr(cloud, "log_out", LOG_OUT)

    def follow(self, person):
        """As soon as somebody is logged in there is a line, and that says first when the newest in this account is from."""
        before, self.key = getattr(self, "key", None), person and person.key
        if self.key and self.key != before and there.has_lines:
            if person.key in there.keys:
                about = "opened", dict(person=person, done=0, collected=there.accounts.get(there.keys[person.key], (0, None))[0])
            else:
                about = "key_ended", dict(person=person)
            threading.Thread(target=lambda: self._tell(about[0], **about[1]), name="account").start()

    monkeypatch.setattr(line.Line, "follow", follow)

    def turn_on(again=False):
        if not again:
            for name in ("hive.json", "mine.json", "user.json", "market.json", "trades.json"):
                (files.FOLDER / name).unlink(missing_ok=True)
        return make_window()

    return turn_on


def settle():
    """Until your account answered, and the window did something with that."""
    waiting.settle("account", "log out")


def log_in(window, person=ME):
    window._login = object()
    window._on_logged_in(window._login, person)
    settle()


def collect(window, *rows, how="done"):
    """What the macro reads, from the start to the end."""
    window._go()
    for row in rows:
        window._on_row(json.loads(json.dumps(row)))
    window._on_finished(how, "", "")
    settle()


def yours(window):
    """The bees in the hive, and what is in the tab User."""
    for tab in (0, 1):
        window.tabs.go(4)
        window.user.tabs.go(tab)
        QApplication.processEvents()
    bees = sorted(bee["Bee"] for bee in window.hive.cells.values())
    return bees, [one.name for one in window.your_beequips.grid.items], {one.sticker.name: one.amount for one in window.your_stickers.grid.items}


EVERYTHING = ["Rage", "Spicy"], ["Beret"], {"Moai": 2, "Red X": 1}


# ---------------------------------------------------------- your computers


def test_it_is_on_your_other_computer(there, computer):
    one = computer()
    log_in(one)
    assert there.asked == [] and there.accounts == {}  # there is nothing yet, and the line said that
    collect(one, SPICY, RAGE, BOOK)
    assert there.asked == ["PUT /mine"] and yours(one) == EVERYTHING
    when, things = there.accounts["4815"]
    assert abs(when - time.time()) < 5 and [bee["Bee"] for bee in things["hive"]] == ["Spicy", "Rage"] and (things["book"], things["stack"]) == tuple(BOOK.values())
    one.close()

    two = computer()
    assert yours(two) == ([], [], {})
    log_in(two)
    assert yours(two) == EVERYTHING and two.mine.hive.cells[0, 0]["Bond"] == "1M / 5M"
    two.tabs.go(1)
    two.collectables.tabs.go(1)
    QApplication.processEvents()
    assert [one.sticker.name for one in two.stickers.grid.items if one.check] == ["Red X", "Saturn"]
    assert two.load.isEnabled() and not two.undo.isEnabled()
    two.close()

    there.asked.clear()
    again = computer(again=True)  # it stays there, also without your account
    assert yours(again) == EVERYTHING
    settle()
    assert there.asked == [] and not again._later.isActive()  # and that one has nothing newer
    there.accounts["4815"] = when + 5, {"hive": [RAGE], "book": None, "stack": None}
    for has_lines in (True, False):
        there.asked.clear()
        there.has_lines = has_lines
        third = computer(again=True)
        settle()
        if not has_lines:  # then it asks that itself after a while
            assert there.asked == [] and third._later.isActive() and third._later.interval() == window_file.SOON
            third._later.timeout.emit()
            settle()
        assert there.asked == [f"GET /mine?after={when if has_lines else when + 5}"] and yours(third)[0] == ["Rage"]
        third.close()


def test_what_you_changed_in_the_hive_stays(there, computer):
    window = computer()
    log_in(window)
    collect(window, SPICY)
    window.hive.change((4, 4), Bee="Photon", Level=20)
    window.side.open((4, 4))
    there.accounts["4815"] = round(time.time()) + 60, {"hive": [RAGE], "book": {"Moai": 5}, "stack": None}  # from your other computer
    window._sync()
    settle()
    assert yours(window) == (["Photon", "Spicy"], [], {"Moai": 5}) and window.load.isEnabled() and window.hive.selected == (4, 4)
    window._load()
    assert yours(window)[0] == ["Rage"]
    window._undo()
    assert yours(window)[0] == ["Photon", "Spicy"]


def test_load_hive(there, computer):
    """It's there at once. And at most once a minute it asks whether another computer has something newer."""
    window = computer()
    log_in(window)
    collect(window, SPICY)
    window.hive.change((4, 4), Bee="Photon", Level=20)
    there.asked.clear()
    window._load()
    settle()
    assert yours(window)[0] == ["Spicy"] and there.asked == []
    there.accounts["4815"] = newer = round(time.time()) + 60, {"hive": [RAGE], "book": {}, "stack": None}
    window._asked -= window_file.FRESH
    there.wait.clear()
    window._load()
    assert yours(window)[0] == ["Spicy"]
    there.wait.set()
    settle()
    assert yours(window)[0] == ["Rage"] and len(there.asked) == 1 and window.mine.saved == newer[0]
    window._load()
    settle()
    assert len(there.asked) == 1 and window.undo.isEnabled()
    window._undo()
    assert yours(window)[0] == ["Photon", "Spicy"]  # what came from the other computer isn't something that you did


def test_the_beequips_that_no_bee_wears(there, computer):
    """They are on your other computer too."""
    beret = {"Beequip": "Beret", "Potential": "3/5", "Modifiers": ["+7% Bee Ability Pollen"], "Waxes": 0, "WaxKinds": []}
    window = computer()
    log_in(window)
    collect(window, SPICY)
    assert there.accounts["4815"][1]["case"] is there.accounts["4815"][1]["storage"] is None  # it didn't look there
    collect(window, SPICY, {"Case": [beret]}, {"Storage": []})
    assert (there.accounts["4815"][1]["case"], there.accounts["4815"][1]["storage"]) == ([beret], [])
    other = computer()
    log_in(other)
    assert yours(other)[1] == ["Beret", "Beret"] and other.mine.kept == {"Case": [beret], "Storage": []}
    del there.accounts["4815"][1]["case"], there.accounts["4815"][1]["storage"]  # somebody with an older version
    third = computer()
    log_in(third)
    assert yours(third)[1] == ["Beret"] and third.mine.kept == {}


def test_what_you_wear(there, computer):
    """That is on your other computer too, in the tab Equipment. An app that doesn't know about it takes nothing away."""
    window = computer()
    log_in(window)
    collect(window, SPICY, WORN)
    assert {name: there.accounts["4815"][1][name.lower()] for name in WORN} == WORN
    other = computer()
    log_in(other)
    assert other.mine.gear == window.mine.gear and [one.name for one in other.mine.gear.items] == ["Demon Mask"]
    collect(window, {"Vouchers": []})  # the rest isn't there the next time, so that stays like it was
    assert there.accounts["4815"][1]["vouchers"] == [] and there.accounts["4815"][1]["items"] == WORN["Items"]
    there.accounts["4815"] = round(time.time()) + 60, {"hive": [RAGE], "book": None, "stack": None}
    other._sync()
    settle()
    assert yours(other)[0] == ["Rage"] and other.mine.gear.buffs == WORN["Buffs"]
    log_in(other, OTHER)  # and he has nothing yet
    assert other.mine.gear.items is None


def test_the_same_hive_again(there, computer):
    """Then nothing is written in your account. What is there stays from the time before."""
    window = computer()
    log_in(window)
    collect(window, SPICY)
    there.accounts["4815"] = 1000, there.accounts["4815"][1]
    window.mine.saved = 1000
    there.asked.clear()
    collect(window, SPICY)
    assert there.asked == ["PUT /mine"] and there.accounts["4815"][0] == window.mine.saved == 1000 and window.mine.when > 1000
    window._sync()
    settle()
    assert there.asked[1:] == ["GET /mine?after=1000"] and yours(window)[0] == ["Spicy"]


def test_after_a_year(there, computer):
    """Your account forgot what you collected, and this computer still has it. So it brings that again, and only once."""
    window = computer()
    log_in(window)
    collect(window, SPICY)
    window.close()
    del there.accounts["4815"]
    there.asked.clear()
    window = computer(again=True)
    settle()
    settle()
    assert there.asked == [f"GET /mine?after={there.asked[0].split('=')[-1]}", "PUT /mine"] and yours(window)[0] == ["Spicy"]
    assert there.accounts["4815"][0] == window.mine.saved and there.accounts["4815"][1]["hive"] == window.mine.hive.bees()


def test_the_newest_counts(there, computer):
    one = computer()
    log_in(one)
    collect(one, SPICY)
    one.mine.when -= 5000  # it was some time ago, and there was no internet
    one.mine.saved = 0
    there.accounts["4815"] = newer = round(time.time()) - 60, {"hive": [RAGE], "book": {}, "stack": {}}
    one._sync()
    settle()
    assert yours(one)[0] == ["Rage"] and there.accounts["4815"] == newer and one.mine.saved == newer[0]


def test_nobody_was_logged_in(there, computer):
    """It's of who logs in after that. And somebody else who logs in doesn't see it."""
    window = computer()
    collect(window, SPICY, BOOK)
    assert there.asked == [] and window.mine.owner == ""
    window.mine.when -= 600
    log_in(window)
    assert yours(window) == (["Spicy"], ["Beret"], {"Moai": 2, "Red X": 1}) and window.mine.owner == "4815"
    assert there.accounts["4815"][0] == pytest.approx(time.time() - 600, abs=5)

    window._on_left(ME)
    window.account.put(None)
    settle()
    assert there.keys == {"his key": "99"} and yours(window)[0] == ["Spicy"]  # it's still on this computer
    log_in(window, OTHER)
    assert yours(window) == ([], [], {}) and "99" not in there.accounts and not window.load.isEnabled()
    collect(window, RAGE)
    assert there.accounts["99"][1]["hive"][0]["Bee"] == "Rage"

    there.keys["my key"] = "4815"
    log_in(window)
    assert yours(window) == (["Spicy"], ["Beret"], {"Moai": 2, "Red X": 1})
    log_in(window, OTHER)
    assert yours(window) == (["Rage"], [], {})


# ---------------------------------------------------------- when it goes on


def test_a_run_that_stops_halfway(there, computer):
    window = computer()
    log_in(window)
    collect(window, SPICY, BOOK)
    was, there.asked[:] = there.accounts["4815"], []
    collect(window, RAGE, how="failed")
    assert yours(window)[0] == ["Rage"] and there.accounts["4815"] == was and there.asked == [f"GET /mine?after={was[0]}"]


def test_nothing_changes_while_the_macro_runs(there, computer):
    window = computer()
    there.accounts["4815"] = 1000, {"hive": [RAGE], "book": {}, "stack": {}}
    there.wait.clear()
    window._login = object()
    window._on_logged_in(window._login, ME)
    window._go()
    window._on_row(SPICY)
    there.wait.set()
    settle()
    assert yours(window)[0] == ["Spicy"] and not window.mine.hive.cells
    window._on_finished("stopped", "", "")
    settle()
    assert yours(window) == (["Spicy"], [], {}) and window.mine.hive.cells[1, 8]["Bee"] == "Rage" and window.load.isEnabled()


def test_something_new_while_your_account_answers(there, computer):
    window = computer()
    log_in(window)
    there.wait.clear()
    window._sync()
    until(lambda: there.asked)
    window._go()
    window._on_row(SPICY)
    window._on_finished("done", "", "")
    there.wait.set()
    settle()
    assert there.accounts["4815"][1]["hive"][0]["Bee"] == "Spicy" and window.mine.saved == there.accounts["4815"][0]


def test_without_internet(there, computer, monkeypatch):
    window = computer()
    log_in(window)
    address = cloud.ADDRESS
    for wrong in ("http://127.0.0.1:1", ""):  # and the last one is before npm run deploy
        monkeypatch.setattr(cloud, "ADDRESS", wrong)
        collect(window, SPICY)
        assert yours(window)[0] == ["Spicy"] and window._later.isActive() and not window.mine.saved and window.account.person == ME
        assert window.notice.lines == ()  # nothing that you have to do something about
    monkeypatch.setattr(cloud, "ADDRESS", address)
    window._later.timeout.emit()
    settle()
    assert there.accounts["4815"][1]["hive"][0]["Bee"] == "Spicy" and window.mine.saved and not window._later.isActive()
    window._on_left(ME)
    window.account.put(None)
    settle()
    count = len(there.asked)
    window._later.timeout.emit()
    settle()
    assert len(there.asked) == count  # nobody is logged in


@pytest.mark.parametrize(
    "odd",
    [
        (500, b'{"error": "something went wrong"}'), (429, b""), (200, b""), (200, b"[]"), (200, b"null"), (200, b"{}"), (200, b"<html>"), (200, b'{"collected": "x"}'),
        (200, b'{"collected": null}'), (200, b'{"collected": 5, "mine": [1]}'),
    ],
)  # fmt: skip
def test_a_strange_answer(there, computer, odd):
    window = computer()
    log_in(window)
    there.odd = odd
    collect(window, SPICY)
    assert yours(window)[0] == ["Spicy"] and window._later.isActive() and not window.mine.saved and window.account.person == ME


def test_strange_things_in_your_account(there, computer):
    window = computer()
    there.accounts["4815"] = 1000, {"hive": [5, SPICY, {"Column": 9}], "book": {"Moai": "x", "Unknown": 3, "Red X": 1}, "stack": 7}
    log_in(window)
    assert yours(window)[2] == {"Red X": 1} and window.mine.saved == 1000


def test_your_key_ended(there, computer):
    window = computer()
    log_in(window)
    there.keys.clear()
    collect(window, SPICY)
    assert window.account.person is None and window.account.button.isVisible() and json.loads(files.saved("user")) == {}
    assert yours(window)[0] == ["Spicy"] and not window._later.isActive()


def test_it_belongs_to_who_is_logged_in_now(there, computer):
    """An answer for who was logged in before that doesn't count."""
    window = computer()
    there.accounts["4815"] = 1000, {"hive": [RAGE], "book": {}, "stack": {}}
    log_in(window, OTHER)
    window._on_synced(ME, window.mine.when, 1000, there.accounts["4815"][1])
    window._on_key_ended(ME)
    window._on_picture(ME)
    assert yours(window) == ([], [], {}) and window.account.person == OTHER


# ---------------------------------------------------------- the rest


def test_the_tab_account(there):
    told = []
    look = lambda person=ME, after=0: (told.clear(), cloud.account(person, lambda name, **about: told.append((name, about)), after), until(lambda: told))
    there.trades = [{"id": 1, "item": "Moai"}]
    look()
    answer = {"person": ME, "since": 1_797_000_000, "done": 1, "trades": there.trades, "whole": True}
    assert told == [("account", answer)] and there.asked == ["GET /account?after=0"]
    there.packs = True
    look(after=1_798_000_000)  # only what is new since then, and that can come packed
    assert told == [("account", answer | {"whole": False})] and there.asked[1:] == ["GET /account?after=1798000000"]
    there.packs = False
    look(ME._replace(key="an old key"))
    assert [name for name, _ in told] == ["key_ended"]
    for odd in ((500, b""), (429, b'{"error": "too often"}'), (200, b"{}"), (200, b"[]"), (200, b'{"since": null, "done": 0, "trades": []}'), (200, b'{"since": 5, "done": 1, "trades": [5]}'), (200, b'{"since": 5, "done": 0}')):
        there.odd = odd
        look()
        assert told == [("no_account", {"person": ME})], odd


def test_logging_in(there):
    assert cloud.log_in("from Roblox") == "my key"
    with pytest.raises(cloud.NoAnswer, match="signature"):
        cloud.log_in("made up")
    for odd in ((200, b"{}"), (200, b'{"key": 5}'), (200, b'{"key": ""}'), (200, b"[]"), (502, b"")):
        there.odd = odd
        with pytest.raises(cloud.NoAnswer):
            cloud.log_in("from Roblox")
