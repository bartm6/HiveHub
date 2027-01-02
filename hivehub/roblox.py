"""Logging in with Roblox. You do that on Roblox's own page in your browser, so this program never sees your password.

After that Roblox sends the browser back to a page of this program (BACK) with a code. That only works together with something
that was made up for this one time (PKCE), so nobody else can do anything with it. It's used once, to ask who you are and to get
into your account of HiveHub. Your number, your names, your pictures and the key of that account stay. Nothing that gives access
to your account at Roblox does.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import logging
import secrets
import socketserver
import sys
import threading
import time
import urllib.parse
from typing import Callable, NamedTuple

from . import cloud
from .web import ask

log = logging.getLogger(__name__)

CLIENT = "4006148853030684007"  # the number of HiveHub at Roblox. That isn't a secret
PORT = 43117
BACK = f"http://localhost:{PORT}/login"  # exactly like in the settings of HiveHub at Roblox
ROBLOX = "https://apis.roblox.com/oauth/v1"
PICTURES = "https://thumbnails.roblox.com/v1/users"
HEAD, WHOLE = ("avatar-headshot", 150), ("avatar", 420)  # how Roblox calls these pictures of your character, and how big they are

_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>HiveHub</title><style>
body { margin: 0; height: 100vh; display: grid; place-items: center; background: #9BCDD1; color: #1B2A35; font: 20px/1.5 system-ui, sans-serif }
main { background: #D2E6F3; border: 2px solid #615833; min-width: 380px; text-align: center }
h1 { margin: 0; padding: 8px; background: #FFE85D; border-bottom: 2px solid #615833; font-size: 26px }
p { margin: 22px }
</style><main><h1>HiveHub</h1><p>%s</p></main><script>history.replaceState(null, "", "/login")</script></html>"""


class Person(NamedTuple):
    number: str
    name: str
    username: str
    picture: bytes = b""  # the head of your character as a png, or nothing
    key: str = ""  # of your account of HiveHub, see cloud.py
    avatar: bytes = b""  # your whole character
    shown: tuple[str, str] = "", ""  # where Roblox has those two pictures. It's another place when you look different


def _read(page) -> dict:
    return json.loads(page.read(100_000))


def _picture(address: str | None) -> bytes:
    if not address:
        return b""
    with ask(address) as page:
        return page.read(2_000_000)


def _who(code: str, secret: str) -> Person:
    """Who logged in. The code works only once, and only together with the secret."""
    with ask(f"{ROBLOX}/token", {"grant_type": "authorization_code", "client_id": CLIENT, "code": code, "code_verifier": secret}) as page:
        got = _read(page)
    with ask(f"{ROBLOX}/userinfo", Authorization=f"Bearer {got['access_token']}") as page:
        found = _read(page)
    number, username = str(found["sub"]), str(found["preferred_username"])
    key = cloud.log_in(got["id_token"])
    try:
        picture = picture_of(number) or _picture(found.get("picture"))
    except Exception:  # you can do without
        log.exception("Your picture couldn't be read")
        picture = b""
    return Person(number, str(found.get("name") or username), username, picture, key)


def _place_of(number: str, kind: tuple[str, int]) -> str:
    """Where the picture is of someone's character as it looks now. Everybody can see that on Roblox. Nothing when it isn't ready."""
    name, size = kind
    with ask(f"{PICTURES}/{name}?userIds={int(number)}&size={size}x{size}&format=Png&isCircular=false") as page:
        return str(_read(page)["data"][0].get("imageUrl") or "")


def picture_of(number: str, kind: tuple[str, int] = HEAD) -> bytes:
    return _picture(_place_of(number, kind))


def _why(problem: Exception) -> str:
    """What Roblox itself says about a problem."""
    try:
        return problem.read(500).decode(errors="replace")
    except Exception:
        return ""


class _Door(http.server.ThreadingHTTPServer):
    """Only for programs on this computer. It takes more than one visitor, because browsers like to hold a second line."""

    allow_reuse_address = sys.platform != "win32"  # there two programs could have the same place with it
    timeout = 0.3

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)  # the one of HTTPServer looks up a name too, and Windows can take seconds for that


class Login:
    """One time that you log in. It tells "logged_in" with who you are, or "not_logged_in" with why."""

    PATIENCE = 300  # seconds, for the page of Roblox
    TOO_LATE = "This page is too old. Click Log in again in HiveHub."

    def __init__(self, tell: Callable[..., None]) -> None:
        self._tell = tell
        self._secret, self._state = secrets.token_urlsafe(64), secrets.token_urlsafe(24)
        self._answer = ""  # what the page says that you come back to
        self._once, self._done = threading.Lock(), threading.Event()
        self._page, self._until = "", 0.0

    @property
    def over(self) -> bool:
        return bool(self._answer)

    def open(self) -> str:
        """Gives the address of the page of Roblox, and waits for you to come back from there. The next time it's the same page,
        and then it waits longer. It raises an OSError when another program is in the way."""
        self._until = time.monotonic() + self.PATIENCE
        self._page = self._page or self._start()
        return self._page

    def _start(self) -> str:
        login = self

        class Page(http.server.BaseHTTPRequestHandler):
            timeout = 10

            def do_GET(self) -> None:
                asked = urllib.parse.urlsplit(self.path)
                said = dict(urllib.parse.parse_qsl(asked.query))
                right = asked.path == "/login" and secrets.compare_digest(said.get("state", "").encode(), login._state.encode())
                words = (_PAGE % login._come_back(said)).encode() if right else b""
                self.send_response(200 if right else 404)
                for name, value in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(words))), ("Cache-Control", "no-store")):
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(words)
                if right:
                    login._done.set()

            def log_message(self, *_) -> None:
                pass  # the code is in the address

        door = _Door(("127.0.0.1", PORT), Page)
        threading.Thread(target=self._wait, args=(door,), name="login", daemon=True).start()
        proof = base64.urlsafe_b64encode(hashlib.sha256(self._secret.encode()).digest()).decode().rstrip("=")
        about = {
            "client_id": CLIENT, "redirect_uri": BACK, "scope": "openid profile", "response_type": "code",
            "code_challenge": proof, "code_challenge_method": "S256", "state": self._state,
        }  # fmt: skip
        return f"{ROBLOX}/authorize?{urllib.parse.urlencode(about, quote_via=urllib.parse.quote)}"

    def stop(self) -> None:
        """It doesn't have to wait any longer."""
        self._answer = self._answer or self.TOO_LATE
        self._done.set()

    def _wait(self, door: _Door) -> None:
        while not self._done.is_set() and time.monotonic() < self._until:
            door.handle_request()
        door.server_close()
        with self._once:  # when you came back just now, that goes first
            if not self._answer:
                self._answer = self.TOO_LATE
                self._tell("not_logged_in", login=self, why="")

    def _come_back(self, said: dict[str, str]) -> str:
        """Roblox sent the browser back. Gives what that page has to say, also when you open it again."""
        with self._once:
            if not self._answer:
                answer = self._finish(said)
                self._answer = self._answer or answer  # it could have been stopped in the meantime
            return self._answer

    def _finish(self, said: dict[str, str]) -> str:
        if "code" not in said:
            log.info("Roblox said: %s", said.get("error_description") or said.get("error"))
            self._tell("not_logged_in", login=self, why="")
            return "You didn't log in. You can close this page."
        try:
            person = _who(said["code"], self._secret)
        except Exception as problem:
            who = "HiveHub's server" if isinstance(problem, cloud.NoAnswer) else "Roblox"
            log.exception("%s didn't say who logged in. %s", who, _why(problem))
            self._tell("not_logged_in", login=self, why=f"{who} didn't answer right. Try again later.")
            return "That didn't work. Go back to HiveHub and try it again."
        log.info("You're logged in")
        self._tell("logged_in", login=self, person=person)
        return "You're logged in.<br>You can close this page."


def look_again(person: Person, tell: Callable[..., None]) -> None:
    """Your character can look different by now. Tells "picture" when it does. The pictures themselves only come then."""

    def look():
        now, places = person, list(person.shown)
        for i, (name, kind) in enumerate((("picture", HEAD), ("avatar", WHOLE))):
            try:
                place = _place_of(person.number, kind)
                if place and (place != places[i] or not getattr(person, name)):
                    now, places[i] = now._replace(**{name: _picture(place)}), place
            except Exception as problem:
                log.info("Couldn't look for your picture: %s", problem)
        now = now._replace(shown=tuple(places))
        if now != person:
            tell("picture", person=now)

    threading.Thread(target=look, name="picture", daemon=True).start()
