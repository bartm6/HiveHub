"""What the tests share: a folder of their own, so that they never touch your hive, and a pretend game."""
import gc
import os
import sys
import tempfile
from pathlib import Path

if sys.platform != "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="hivehub-")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pytest
import shiboken6
from PySide6.QtWidgets import QApplication

from hivehub import cloud, files, line, theme
from hivehub import window as window_file

cloud.ADDRESS = "http://127.0.0.1:1"  # nothing is there. The tests of the account have their own, see test_cloud.py


@pytest.fixture(scope="session")
def app():
    app = QApplication.instance() or QApplication([])
    theme.dress(app)
    return app


class Game:
    """Roblox, but without a game in it."""

    open = full = front = True
    stop_key = False

    def __init__(self):
        self.pressed = []

    def find(self):
        return self.open

    def area(self):
        return 0, 0, 1920, 1080

    def scale(self):
        return 1.0

    def bring_to_front(self):
        return self.front

    def in_front(self):
        return self.front

    def is_full_screen(self):
        return self.full

    def press(self, key):
        self.pressed.append(key)

    def let_go(self):
        pass

    def put_on_top(self, window):
        pass

    def stop_key_pressed(self):
        return self.stop_key

    def minimised(self):
        return False

    def cover(self, window, *place, hidden=True):
        return hidden


class Camera:
    def picture(self, x, y, wide, high):
        return np.full((high, wide, 3), 90, np.uint8)

    def close(self):
        pass


@pytest.fixture
def make_window(app, monkeypatch):
    """Opens the window, without really playing a macro, reading your honey, or asking Roblox or your account something."""
    for name in ("start", "warm_up"):
        monkeypatch.setattr(window_file.Runner, name, lambda self, *_: None)
    monkeypatch.setattr(window_file.Watch, "start", lambda self: None)
    monkeypatch.setattr(window_file, "colour_title", lambda *_: None)
    monkeypatch.setattr(window_file.roblox, "look_again", lambda *_: None)
    for name in ("sync", "log_out", "account", "look", "sell", "take_out", "list_again", "prices", "trade"):
        monkeypatch.setattr(window_file.cloud, name, lambda *_: None)
    monkeypatch.setattr(line.Line, "follow", lambda *_: None)
    for name in ("hive.json", "mine.json", "honey.txt", "user.json", "market.json", "trades.json"):
        (files.FOLDER / name).unlink(missing_ok=True)
    opened = []

    def make():
        window = window_file.Window(Game(), Camera)
        opened.append(window)
        window.show()
        app.processEvents()
        return window

    yield make
    for window in opened:
        window.close()
        shiboken6.delete(window)  # now, because later Python could do it from another thread and that crashes
    opened.clear()
    gc.collect()


@pytest.fixture
def window(make_window):
    return make_window()
