"""Your account of HiveHub, and the Market. What Inspect hive finds is kept in your account too, so that you have it on every
computer where you log in.

The other side of this is in the folder worker/, and runs on Cloudflare.
"""
from __future__ import annotations

import gzip
import json
import logging
import threading
import urllib.error
import urllib.parse
import zlib
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from .web import ask

if TYPE_CHECKING:
    from .mine import Mine
    from .roblox import Person
    from .selling import Sale

log = logging.getLogger(__name__)


def _address() -> str:
    """Where it is. `npm run deploy` writes that down."""
    try:
        return json.loads(Path(__file__).with_name("cloud.json").read_text(encoding="utf-8"))["address"]
    except (OSError, ValueError, LookupError, TypeError):
        return ""


ADDRESS = _address()


class NoAnswer(Exception):
    """It can't be reached, or it says that something is wrong. `why` is the word that it has for that."""

    def __init__(self, words: str, why: str = "") -> None:
        super().__init__(words)
        self.why = why


class KeyEnded(NoAnswer):
    """You have to log in again."""


def _why(said: str) -> str:
    try:
        return str(json.loads(said)["error"])
    except (ValueError, LookupError, TypeError):
        return ""


def _say(way: str, path: str, key: str = "", letter: dict | None = None) -> dict:
    more = {"Accept-Encoding": "gzip"} | ({"Authorization": f"Bearer {key}"} if key else {})
    try:
        with ask(ADDRESS + path, way=way, letter=letter, **more) as page:
            raw = page.read(5_000_000)
            answer = json.loads(gzip.decompress(raw) if page.headers.get("Content-Encoding") == "gzip" else raw)
    except urllib.error.HTTPError as problem:
        said = problem.read(500).decode(errors="replace")
        raise (KeyEnded if problem.code == 401 else NoAnswer)(f"{way} {path}: {problem.code} {said}", _why(said)) from None
    except (OSError, ValueError, EOFError, zlib.error) as problem:  # no internet, or npm run deploy hasn't put it there yet
        raise NoAnswer(f"{way} {path}: {problem!r}") from None
    if not isinstance(answer, dict):
        raise NoAnswer(f"{way} {path}: that isn't an answer")
    return answer


def log_in(proof: str) -> str:
    """Gives the key of your account. The proof is what Roblox says about you, with its signature under it."""
    key = _say("POST", "/login", letter={"token": proof}).get("key")
    if not isinstance(key, str) or not key:
        raise NoAnswer("POST /login: there was no key in the answer")
    return key


def log_out(person: Person) -> None:
    """The key doesn't work anymore after this. Without internet it ends by itself, after 90 days."""

    def go() -> None:
        try:
            _say("POST", "/logout", person.key, {})
        except NoAnswer as problem:
            log.info("Your key couldn't be ended: %s", problem)

    threading.Thread(target=go, name="log out", daemon=True).start()


def sync(person: Person, mine: Mine, tell: Callable[..., None]) -> None:
    """Brings what you collected just now to your account, or asks whether that has something newer from another computer.
    Tells "synced" with the answer, "not_synced" when it didn't work, or "key_ended" when you have to log in again."""
    when, letter = mine.when, mine.letter() if mine.is_new_for(person.number) else None
    after = mine.saved if mine.is_of(person.number) else 0

    def go() -> None:
        try:
            answer = _say("PUT", "/mine", person.key, letter) if letter else _say("GET", f"/mine?after={after}", person.key)
            collected, things = int(answer["collected"]), answer.get("mine")
            if things is not None and not isinstance(things, dict):
                raise NoAnswer("that isn't something that you collected")
        except KeyEnded as problem:
            log.info("You have to log in again: %s", problem)
            tell("key_ended", person=person)
        except (NoAnswer, LookupError, TypeError, ValueError) as problem:
            log.info("Your account couldn't be reached: %s", problem)
            tell("not_synced")
        else:
            log.info("Your account %s", "has the same now" if things is None else "had something newer")
            tell("synced", person=person, when=when, collected=collected, things=things)

    threading.Thread(target=go, name="account", daemon=True).start()


def account(person: Person, tell: Callable[..., None], after: float = 0) -> None:
    """What is in the tab Account. Tells "account" with when they logged in for the first time, how many trades they did and what those
    are. With `after` it only gets the ones since that moment. When it can't be reached it tells "no_account"."""

    def go() -> None:
        try:
            said = _say("GET", f"/account?after={int(after)}", person.key)
            since, done, trades = int(said["since"]), int(said["done"]), [dict(one) for one in said["trades"]]
        except KeyEnded as problem:
            log.info("You have to log in again: %s", problem)
            tell("key_ended", person=person)
        except (NoAnswer, LookupError, TypeError, ValueError) as problem:
            log.info("Your account couldn't be reached: %s", problem)
            tell("no_account", person=person)
        else:
            tell("account", person=person, since=since, done=done, trades=trades, whole=not after)

    threading.Thread(target=go, name="account", daemon=True).start()


# ---------------------------------------------------------- the Market


def look(version: int, tell: Callable[..., None], key: str = "") -> None:
    """What everybody wants to sell and to buy, and which of them have HiveHub open. Tells "market" with what is different since this
    version, see Stall.put() in market.py. When it can't be reached it tells "no_market".

    Cloudflare gives everybody the same answer for some seconds. Only with a key it's always a new one."""

    def go() -> None:
        try:
            said = _say("GET", f"/market?after={version}", key)
        except NoAnswer as problem:
            log.info("The Market couldn't be reached: %s", problem)
            tell("no_market")
        else:
            tell("market", said=said | {"from": version}, newest=bool(key))

    threading.Thread(target=go, name="market", daemon=True).start()


def prices(item: str, tell: Callable[..., None], key: str = "") -> None:
    """What people really paid for this. Tells "prices" with every trade that is done, or "no_prices" when it can't be reached.
    For the key see look()."""

    def go() -> None:
        try:
            said = _say("GET", f"/prices?item={urllib.parse.quote(item)}", key)
            sold, unknown = said["sold"], said["unknown"]
            if not isinstance(sold, list) or not isinstance(unknown, list):
                raise TypeError("that isn't a list")
        except (NoAnswer, LookupError, TypeError) as problem:
            log.info("The prices couldn't be reached: %s", problem)
            tell("no_prices", item=item)
        else:
            tell("prices", item=item, sold=sold, unknown=unknown)

    threading.Thread(target=go, name="market", daemon=True).start()


def _change(person: Person, tell: Callable[..., None], way: str, path: str, sale: Sale | None = None, letter: dict | None = None, out: int = 0) -> None:
    """Tells "offered" when it worked, or "not_offered" with why it didn't. The sale comes back with that, or the number of what had to
    go out. And how many seconds it takes before it's really there."""

    def go() -> None:
        try:
            answer = _say(way, path, person.key, sale.letter() if sale else letter)
        except KeyEnded as problem:
            log.info("You have to log in again: %s", problem)
            tell("not_offered", sale=sale, why="key", out=out)
            tell("key_ended", person=person)
        except NoAnswer as problem:
            log.info("The Market said no: %s", problem)
            tell("not_offered", sale=sale, why=problem.why, out=out)
        else:
            tell("offered", sale=sale, left=int(answer.get("left") or 0), why=str(answer.get("why") or ""), out=out)

    threading.Thread(target=go, name="market", daemon=True).start()


def sell(person: Person, sale: Sale, tell: Callable[..., None]) -> None:
    """Put something in the Market, or change the price of what is there."""
    _change(person, tell, "POST", "/market", sale)


def list_again(person: Person, number: int, tell: Callable[..., None]) -> None:
    """This listing of yours is out."""
    _change(person, tell, "POST", "/market", letter={"again": number})


def take_out(person: Person, number: int, tell: Callable[..., None]) -> None:
    _change(person, tell, "DELETE", f"/market?id={number}", out=number)


def trade(person: Person, letter: dict) -> dict:
    """You answer a listing, or you say something about a trade (worker/trades.js). This waits for the answer."""
    return _say("POST", "/trades", person.key, letter)
