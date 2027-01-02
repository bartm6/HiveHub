"""Finds a newer version of the program, and puts it in the place of this one when you want that.

`npm run deploy` makes a release on GitHub with two files in it: the program, and version.json that tells about it. As long as there
is a line, Cloudflare says what is in that last one as soon as it's there. Otherwise this finds it on GitHub.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
from pathlib import Path
from typing import Callable

from . import NAME
from .web import ask

log = logging.getLogger(__name__)

RELEASES = "https://github.com/bartm6/HiveHub/releases"
NEWEST = RELEASES + "/latest/download/version.json"


def number(version: str) -> tuple[int, int]:
    """To compare versions: 0.10 is newer than 0.09."""
    found = re.fullmatch(r"v?(\d+)\.(\d+)", str(version).strip())
    return (int(found[1]), int(found[2])) if found else (0, 0)


def program() -> Path | None:
    """The file that is running now. None when it runs from the source files, because then there is nothing to replace."""
    return Path(sys.executable) if getattr(sys, "frozen", False) else None


def checked(found: dict) -> dict:
    """What a release says about itself: version, updatedAt, size and sha256."""
    if number(found["version"]) == (0, 0) or not re.fullmatch(r"[0-9a-f]{64}", found["sha256"]) or not 0 < int(found["size"]) < 2**30:
        raise ValueError("The newest version can't be read")
    return found


def newest() -> dict:
    with ask(NEWEST) as page:
        return checked(json.loads(page.read(100_000)))


def download(found: dict, to: Path, told: Callable[[float], None], stopped: Callable[[], bool] = lambda: False) -> None:
    """Get the program of a release. It only counts when it's exactly the file that was put there."""
    size, seen, sha = int(found["size"]), 0, hashlib.sha256()
    with ask(f"{RELEASES}/download/v{found['version']}/{NAME}.exe") as page, to.open("wb") as file:
        while piece := page.read(1 << 18):
            if stopped():
                raise OSError("Stopped")
            file.write(piece)
            sha.update(piece)
            seen += len(piece)
            told(min(1.0, seen / size))
    if seen != size or sha.hexdigest() != found["sha256"]:
        raise ValueError("The download isn't complete")


def _patient(what: Callable, seconds: float = 6) -> None:
    """A virus scanner can keep a new file busy for a moment, so try it a few times."""
    end = time.monotonic() + seconds
    while True:
        try:
            return what()
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.2)


def replace(old: Path, new: Path) -> None:
    """Windows doesn't let you overwrite a program that is running, but it can get another name."""
    aside = old.with_suffix(".old")
    for i in range(20):
        try:
            aside.unlink(missing_ok=True)
            break
        except OSError:  # an even older one that is still running
            aside = old.with_suffix(f".old{i}")
    old.rename(aside)
    try:
        _patient(lambda: new.rename(old))
    except OSError:
        aside.rename(old)
        raise


def clean_up() -> None:
    """Throw away what an update left behind. The old program needs a moment to close."""
    here = program()

    def later():
        for _ in range(30):
            left = [one for one in here.parent.glob("*.*") if one.stem == here.stem and re.fullmatch(r"\.(old\d*|new)", one.suffix)]
            for one in left:
                try:
                    one.unlink()
                except OSError:
                    pass
            if not left:
                return
            time.sleep(1)

    if here:
        threading.Thread(target=later, name="clean up", daemon=True).start()


def start_again() -> None:
    """Start the program that is now in the place of this one."""
    around = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI"))}
    around["PYINSTALLER_RESET_ENVIRONMENT"] = "1"  # so that it unpacks itself instead of using the files of this one
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    apart = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0  # on its own, so that it stays when this one closes
    subprocess.Popen([str(program())], env=around, cwd=str(program().parent), close_fds=True, creationflags=apart)


class Updates:
    """With a line you hear about a new version at once, so then it only looks for one itself to be sure: when the program starts, and
    once an hour. Without a line it does that every 2 minutes, and when you come back to its window."""

    EVERY, SOONEST, SURE = 120, 20, 3600  # seconds. The second one is for when you switch between windows a lot

    def __init__(self, version: str, tell: Callable[..., None]) -> None:
        self._version, self._tell = version, tell
        self.found: dict | None = None  # the newer version
        self.looked: float | None = None  # when the last search worked
        self.busy = False
        self.told = False  # whether there is a line
        self._tried = 0.0  # when the last search was, also when that one didn't work
        self._stop = threading.Event()
        self._hurry = threading.Event()  # don't wait any longer

    def start(self) -> None:
        if program():
            threading.Thread(target=self._search, name="updates", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._hurry.set()

    def look_now(self) -> None:
        """You came back to the window, so maybe there just is a new version."""
        if self._tried and time.monotonic() - self._tried > self.SOONEST:
            self._hurry.set()

    def heard(self, said: dict) -> None:
        """Cloudflare said over the line what the newest version is (worker/updates.js)."""
        try:
            self._take(checked(said))
        except (LookupError, TypeError, ValueError):
            log.warning("What Cloudflare said about a new version can't be read: %.200s", said)

    def _take(self, found: dict) -> None:
        """This is a version that you can get. GitHub can say an older one for a while, after Cloudflare said the newest."""
        known = self.found["version"] if self.found else self._version
        if program() and not self.busy and number(found["version"]) > number(known):
            self.found = found
            log.info("Version %s is there", found["version"])
            self._tell("newer", version=found["version"])

    def _search(self) -> None:
        pause, failed = 2.0, False
        while True:
            self._hurry.wait(pause)
            self._hurry.clear()
            if self._stop.is_set():
                return
            pause = self.EVERY
            if self.busy or (self.told and self._tried and time.monotonic() - self._tried < self.SURE):
                continue
            self._tried = time.monotonic()
            try:
                self._take(newest())
                self.looked, failed = time.time(), False
            except Exception as problem:  # no internet, or there is no release yet
                if not failed:
                    log.info("Couldn't look for a new version: %s", problem)
                failed = True

    def install(self) -> None:
        """Download the newer version and put it in place. Tells how far it is, and then either "updated" or "not_updated"."""
        if self.found and not self.busy:
            self.busy = True
            threading.Thread(target=self._install, name="update", daemon=True).start()

    def _install(self) -> None:
        here, last = program(), [-1]
        new = here.with_suffix(".new")

        def told(part: float) -> None:
            if int(part * 100) != last[0]:
                last[0] = int(part * 100)
                self._tell("updating", part=part)

        try:
            download(self.found, new, told, self._stop.is_set)
            replace(here, new)
        except PermissionError:
            log.exception("The new version couldn't be put in place")
            why = f"Put {here.name} in another folder, such as Documents, and try again."
        except (OSError, ValueError, KeyError) as problem:
            log.exception("The new version couldn't be downloaded")
            why = "The download didn't work. Try again later." if not isinstance(problem, urllib.error.HTTPError) else f"GitHub said: {problem}"
        else:
            log.info("Version %s is in place", self.found["version"])
            self._tell("updated")
            return
        try:
            new.unlink(missing_ok=True)
        except OSError:
            pass
        self.busy = False
        self._tell("not_updated", why=why)
