"""The servers of Bee Swarm Simulator: one that is almost empty, a link that brings you there, and which one you are in.

The last one is in the log of Roblox. That is an ordinary text file, and this only looks for the lines about servers in it.
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, NamedTuple

from .web import ask

log = logging.getLogger(__name__)

GAME = 1537690962  # the number of Bee Swarm Simulator at Roblox
LIST = f"https://games.roblox.com/v1/games/{GAME}/servers/Public?sortOrder=Asc&excludeFullGames=true&limit=100"
LOGS = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Roblox" / "logs"
ROOM = 3  # so many places have to be free, because somebody else can come in too
AGAIN = 1, 3  # seconds before it asks that list again. Now and then Roblox is too busy, or gives an empty one
FULL, STARTS = 25, 45  # so many seconds after it opened, Roblox is in a server. The second one is when it wasn't open yet

JOINED, LEFT = b"! Joining game '", re.compile(rb"leaveUGCGameInternal|Time to disconnect replication data")  # the last one also when it stops by itself
PRIVATE = re.compile(rb"referral_page:[^,\s]*(?:RequestPrivateGame|GameDetailPageJSHybridEvent)")  # how you came in a private server
_LINE = re.compile(rb"(\d[\d-]+T[\d:]+)\S*Z,.*! Joining game '([0-9a-f-]{36})' place (\d+)")
_TIME = re.compile(rb"^(\d[\d-]+T[\d:]+)\S*Z,", re.MULTILINE)


class NoServer(Exception):
    """There is none, or Roblox didn't give its list."""


def quiet(besides: str = "") -> str:
    """The number of a public server with almost nobody in it, but not this one. There are always a lot of those."""
    for wait in (*AGAIN, None):
        try:
            with ask(LIST) as page:
                found = [one["id"] for one in json.loads(page.read(1_000_000))["data"] if one["maxPlayers"] - one.get("playing", 0) >= ROOM]
            return random.choice([one for one in found if one != besides])
        except (OSError, ValueError, LookupError, TypeError) as problem:
            if wait is None:
                raise NoServer(repr(problem)) from None
        time.sleep(wait)


def link(server: str) -> str:
    """Windows gives this to Roblox. That leaves the server that you're in, and joins this one."""
    return f"roblox://experiences/start?placeId={GAME}&gameInstanceId={server}"


class Visit(NamedTuple):
    server: str
    since: float  # in seconds since 1970
    over: bool = False  # you left it
    private: bool = False  # nobody can come there with a link


def _seconds(when: bytes) -> float:
    """The logs have the time of Greenwich."""
    return datetime.fromisoformat(when.decode()).replace(tzinfo=timezone.utc).timestamp()


def _last_in(text: bytes) -> tuple[Visit, int] | None:
    """The last one in a log, and the number of that game."""
    at = text.rfind(JOINED)
    found = _LINE.search(text, text.rfind(b"\n", 0, max(0, at)) + 1) if at >= 0 else None
    if not found:
        return None
    return Visit(found[2].decode(), _seconds(found[1]), bool(LEFT.search(text, at)), bool(PRIVATE.search(text, at))), int(found[3])


def _logs() -> list[Path]:
    """The newest ones. Roblox makes a new log every time that it starts, and the time of that is in the name."""
    return sorted((one for one in LOGS.glob("*_Player_*.log") if "CrashHandler" not in one.name), key=lambda one: one.name.split("_")[1:2])[-10:]


def last_visit() -> Visit | None:
    """The server of Bee Swarm Simulator that you're in, or were in last. None when the logs don't say it, or when you went to
    another game after that."""
    found = []
    try:
        for file in _logs():
            last = _last_in(file.read_bytes())
            found += [last] if last else []
    except (OSError, ValueError) as problem:
        log.info("The logs of Roblox can't be read: %r", problem)
    visit, game = max(found, key=lambda one: one[0].since, default=(None, 0))
    return visit if game == GAME else None


def here() -> str:
    """The server that you're in now, or nothing. A private one doesn't count, because there is no link that brings you there."""
    visit = last_visit()
    return visit.server if visit and not visit.over and not visit.private else ""


def awake(after: float) -> bool:
    """Whether Roblox wrote something in its logs after that time. When it updates itself first, that can take minutes."""
    try:
        for file in reversed(_logs()):
            with file.open("rb") as text:
                text.seek(max(0, text.seek(0, os.SEEK_END) - 20_000))
                times = _TIME.findall(text.read())
            if times and _seconds(times[-1]) >= after - 1:
                return True
    except (OSError, ValueError) as problem:
        log.info("The logs of Roblox can't be read: %r", problem)
    return False


def arrival(after: float, seconds: float, wanted: Callable[[], bool], full: float = FULL) -> str | None:
    """Waits until Roblox joined a server after that time, and gives which one that is. Nothing when it takes longer than so
    many seconds, and None when the logs can't say it.

    When a server is full, Roblox only shows that you have to wait, and nobody else can see how many players are in it. So it's
    full when Roblox is open for `full` seconds, and still isn't in there. Then this gives nothing too."""
    if not LOGS.is_dir():
        return None
    end, opened = time.monotonic() + seconds, 0.0
    while time.monotonic() < end and wanted():
        visit = last_visit()
        if visit and visit.since >= after - 1:
            return visit.server
        opened = opened or (time.monotonic() if awake(after) else 0.0)
        if opened and time.monotonic() - opened > full:
            break
        time.sleep(0.7)
    return ""
