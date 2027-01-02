"""The window: the tabs Hive, Collectables, Character, Market and User, with Inspect hive and the messages above them."""
from __future__ import annotations

import logging
import time

import numpy as np
from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QPainter
from PySide6.QtWidgets import QApplication, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from . import NAME, cloud, files, roblox, theme, update
from .account import Account
from .beequips import Beequips
from .combos import Combos
from .draw import write
from .equipment import Equipment
from .game import STOP_KEY, colour_title
from .hive import NOTHING, SHAPE, Contents, Hive
from .honey import Diary, Watch
from .honey_tab import HoneyTab
from .level import HiveLevel, levels_of
from .macro import Macro
from .mine import Mine
from .overlay import Overlay
from .profile import Profile
from .runner import Runner
from .shop import Shop
from .side import Side
from .stickers import Stickers
from .tools import Tools
from .user import YourBeequips, YourStickers
from .widgets import LINE, Button, Notice, Panel, Prompt, Search, Section, Tabs, wide_of

log = logging.getLogger(__name__)
HIVE, COLLECTABLES, CHARACTER, MARKET, USER = range(5)
EDGE, GAP, ABOVE = 14, 12, 120  # the room around everything, between two parts, and what is above the hive
STEPS = 20  # so many things in the hive can be undone
FRESH = 60  # seconds. After that, Load hive asks your account again whether there is something newer
SOON, LATER = 5_000, 5 * 60_000  # milliseconds to wait for your line, and when your account can't be reached now
WAIT = 1.0  # seconds between the overlay that goes to the side and the start of the macro


class _Post(QObject):
    """Carries events from the background threads to the window."""

    event = Signal(str, object)


class _Board(Panel):
    """The hive hangs on a light blue board, as wide as it has to be for its height. The cards are next to it. Above those are the buttons
    that belong to the hive, and below them is its level."""

    ROOM, BETWEEN = 16, 8

    def __init__(self, hive: Hive, side: Side, level: HiveLevel, *buttons: Button) -> None:
        super().__init__(None, self.ROOM, theme.INSIDE)
        self._hive, self._side, self._level, self._buttons = hive, side, level, buttons
        for one in (hive, side, level, *buttons):
            one.setParent(self)

    @classmethod
    def hive_width(cls, height: float) -> int:
        return round((height - 2 * cls.ROOM) * SHAPE) + 6

    def resizeEvent(self, _) -> None:
        room, high = self.ROOM, self.height() - 2 * self.ROOM
        wide = round(min(self.hive_width(self.height()), self.width() * 0.56))
        self._hive.setGeometry(room, room, wide, high)
        self.place_buttons()
        self._side.above = self._buttons[0].height()
        self._side.setGeometry(wide + 2 * room + GAP, room, self.width() - wide - 3 * room - GAP, high)
        self._level.setGeometry(self._side.x(), room + high - self._level.HIGH, self._side.width(), self._level.HIGH)

    def place_buttons(self) -> None:
        right = self.width() - self.ROOM
        for one in reversed(self._buttons):
            one.resize(one.sizeHint().expandedTo(one.minimumSize()))
            one.move(right - one.width(), self.ROOM)
            right -= one.width() + self.BETWEEN


class _Bar(QWidget):
    """The yellow bar at the top, with the messages and the buttons in it."""

    HIGH = 58

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(self.HIGH)

    def paintEvent(self, _) -> None:
        QPainter(self).fillRect(self.rect(), theme.QColor(theme.YELLOW))


class _Page(QWidget):
    """What is below the tabs. It has the colour of the open one."""

    def __init__(self, tabs: Tabs) -> None:
        super().__init__()
        self._tabs = tabs
        tabs.changed.connect(lambda _: self.update())

    def paintEvent(self, _) -> None:
        QPainter(self).fillRect(self.rect(), theme.QColor(self._tabs.colour))


class _Corner(QWidget):
    """The date and the number of this version, in the bottom right corner. Only for who looks for it."""

    SIZE = 10

    def __init__(self, page: QWidget, tabs: Tabs, version: str, made: str) -> None:
        super().__init__(page)
        self._tabs = tabs
        try:
            day = time.strptime(made[:10], "%Y-%m-%d")
            when = f"{day.tm_mday} {time.strftime('%b %Y', day)}  "
        except ValueError:
            when = ""
        self.text = f"{when}v{version}"
        self.setFixedSize(round(wide_of(self.text, self.SIZE)) + 6, EDGE - 1)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        write(p, self.text, self.width() - 2, self.height() / 2, self.SIZE, theme.QColor(self._tabs.colour).darker(112), side="right")


class Window(QWidget):
    def __init__(self, game, camera) -> None:
        super().__init__()
        self.setWindowTitle(NAME)
        self._game, self._camera = game, camera
        self._post = _Post()
        self._post.event.connect(lambda name, details: getattr(self, f"_on_{name}")(**details))
        tell = lambda name, **details: self._post.event.emit(name, details)
        self._runner = Runner(game, camera, tell)
        self._macro = Macro(files.built_in(), Tools.names())
        self._diary = Diary(files.HONEY)
        self._watch = Watch(game, camera, self._runner.reader, self._diary, tell)
        self._playing = False
        self._free = False  # whether you can already use the mouse again
        self._pressed_f11 = False
        self._new = False  # whether the next bee is the first one of a new hive
        self.mine = Mine()  # what you collected the last time, without what you changed in the hive after that
        self._steps: list[Contents] = []  # what was in the hive before each of the last things that you did to it
        self._now = NOTHING  # what is in it now
        self._asked = float("-inf")  # when it looked in your account the last time
        version, made = files.version()
        self.updates = update.Updates(version, tell)
        self._tell = tell
        self._login: roblox.Login | None = None  # as long as the page of Roblox is open in your browser

        self.notice = Notice()
        self.go = Button("Inspect hive", "green", "play", clicked=self._go)
        self.clear, self.undo = Button("Clear", "red", "trash", clicked=self._clear), Button("Undo", "yellow", "undo", clicked=self._undo)
        self.load = Button("Load hive", "green", "down", clicked=self._load)
        self.account = Account()
        self.account.wanted.connect(self._log_in)
        self.account.left.connect(self._on_left)

        self.hive = Hive()
        self.side, self.level = Side(self.hive), HiveLevel()
        one, two, three = theme.IN_COLLECTABLES
        self.combos, self.stickers, self.beequips = Combos(one), Stickers(self.mine.album, two), Beequips(three)
        one, two = theme.IN_CHARACTER
        self.honey, self.equipment = HoneyTab(self._diary.readings, one), Equipment(two)
        self.overlay = Overlay(game)
        self.collectables = Section(
            ("Hive combos", self.combos, self.combos.search),
            ("Stickers", self.stickers, self.stickers.search),
            ("Beequips", self.beequips, self.beequips.search),
        )
        self.character = Section(
            ("Honey", self.honey, self.honey.head),
            ("Equipment", self.equipment, self.equipment.search),
        )
        self.shop = Shop(self.account, self.mine, game, tell, self._sync)
        self.shop.says.connect(lambda title, detail, good: self.notice.say(title, detail, colour=theme.BLUE if good else theme.RED))
        self.shop.opened.connect(lambda: self.tabs.go(MARKET))
        self._on_market, self._on_no_market, self._on_changed = self.shop.on_market, self.shop.on_no_market, self.shop.on_changed
        self._on_offered, self._on_not_offered = self.shop.on_offered, self.shop.on_not_offered
        self._on_prices = self._on_no_prices = self.shop.on_prices
        self._on_trades, trades = self.shop.on_trades, self.shop.trades
        self._on_answered, self._on_said, self._on_not_said = trades.on_answered, trades.on_said, trades.on_not_said
        self._on_meet, self._on_arrived = trades.on_meet, trades.on_arrived
        one, two, three = theme.IN_USER
        self.your_beequips, self.your_stickers = YourBeequips(one, self.shop.stall), YourStickers(self.mine.album, two, self.shop.stall)
        self.shop.follow(self.your_beequips, self.your_stickers)
        self.profile = Profile(three, tell)
        self.account.changed.connect(self.profile.put)
        self._on_account, self._on_no_account = self.profile.on_account, self.profile.on_no_account
        self.user = Section(
            ("Beequips", self.your_beequips, self.your_beequips.search),
            ("Stickers", self.your_stickers, self.your_stickers.search),
            ("Account", self.profile, None),
        )
        self._board = _Board(self.hive, self.side, self.level, self.clear, self.undo, self.load)
        self.pages = QStackedWidget()
        for page in (self._board, self.collectables, self.character, self.shop.section, self.user):
            self.pages.addWidget(page)
        self.tabs = Tabs(["Hive", "Collectables", "Character", "Market", "User"], list(theme.TABS), 23, 48, behind=theme.YELLOW)

        self._soon = QTimer(self, interval=round(WAIT * 1000), singleShot=True, timerType=Qt.TimerType.PreciseTimer)
        self._soon.timeout.connect(self._start)
        self.overlay.leaves.connect(self._look_for_overlay)
        self.overlay.moved.connect(self._soon.start)
        self._keys = QTimer(self, interval=50)  # looks at F3 until the macro does that itself
        self._keys.timeout.connect(lambda: self._game.stop_key_pressed() and self._stop())
        self._saver = QTimer(self, interval=600, singleShot=True)
        self._saver.timeout.connect(self._save_hive)
        self._ahead = QTimer(self, interval=300, singleShot=True)
        self._ahead.timeout.connect(self._prepare)
        self._later = QTimer(self, singleShot=True)  # until it asks your account whether there is something newer
        self._later.timeout.connect(self._sync)
        self.hive.changed.connect(self._on_hive)
        self.tabs.changed.connect(self._show_tab)

        bar = _Bar()
        buttons = QHBoxLayout(bar)
        buttons.setContentsMargins(0, 0, EDGE, LINE)
        buttons.setSpacing(8)
        buttons.addStretch(1)
        for one in (self.notice, self.go, self.account):
            buttons.addWidget(one)
        page = _Page(self.tabs)
        inside = QVBoxLayout(page)
        inside.setContentsMargins(EDGE, EDGE, EDGE, EDGE)
        inside.addWidget(self.pages)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(bar)
        box.addWidget(self.tabs)
        box.addWidget(page, 1)

        self._corner = _Corner(page, self.tabs, version, made)
        self.prompt = Prompt(self)
        self.prompt.wanted.connect(self._update)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._size_for_the_screen()
        self._load_hive()
        self.account.load(files.saved("user"))
        self.shop.on_account()
        if self.account.person:
            roblox.look_again(self.account.person, tell)
            self._catch_up()
        self._show_tab(HIVE)
        self._runner.warm_up()
        self._watch.start()
        self.updates.start()

    def _size_for_the_screen(self) -> None:
        """As big as the hive and the cards want to be, when the screen has room for that. You can give it any other size."""
        screen = QGuiApplication.primaryScreen().availableGeometry()
        high = min(1040, round(screen.height() * 0.9))
        wide = _Board.hive_width(high - ABOVE - EDGE) + 3 * _Board.ROOM + GAP + 800 + 2 * EDGE
        wide = min(wide, round(screen.width() * 0.96))
        self.setMinimumSize(min(940, wide), min(600, high))
        self.resize(wide, high)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.layout().activate()
        page = self._corner.parentWidget()
        self._corner.move(page.width() - self._corner.width() - EDGE + 2, page.height() - self._corner.height())
        self._corner.raise_()
        self.prompt.follow(page.width() - EDGE - LINE)
        self._ahead.start()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        colour_title(int(self.winId()), theme.YELLOW, theme.INK)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.ActivationChange, QEvent.Type.WindowStateChange) and self.isActiveWindow():
            self.updates.look_now()
            self.shop.look_soon()

    # ---------------------------------------------------------- the tabs

    def _show_tab(self, number: int) -> None:
        if not self.tabs.hasFocus():
            self.setFocus()  # otherwise it goes to some button on the new page
        self.pages.setCurrentIndex(number)
        self._show_buttons()
        if number == CHARACTER:
            self.honey.refresh()
        elif number == MARKET:
            self.shop.look_soon()
        elif number == USER:
            self.shop.look_at_yours()

    def _prepare(self) -> None:
        """Draws the first cards of the tabs that you haven't opened, so that they are there right away when you do."""
        if not self._playing:
            for section in (self.collectables, self.character, self.user, self.shop.section):
                for page in section.lay_out(self.pages.size()):
                    page.prepare()

    def _show_buttons(self) -> None:
        """The ones in the corner of the hive, and its level. The buttons are gray when there is nothing to do for them."""
        for one, works in ((self.clear, self.hive.cells or self.hive.locked), (self.undo, self._steps), (self.load, self.mine.hive.cells)):
            one.setEnabled(not self._playing and bool(works))
        self.side.source = "Load hive" if self.mine.hive.cells else "Inspect hive"
        self.side.update()
        self.level.put(None if self._playing else levels_of(self.hive.cells, self.mine))  # with only a part of the bees it's wrong

    # ---------------------------------------------------------- playing the macro

    def _go(self) -> None:
        if self._playing:
            self._stop()
            return
        if not self._game.find():
            self.notice.say("Roblox isn't open", "Start Bee Swarm Simulator first.")
            return
        if waits := self.shop.trades.waits:
            self.notice.say(waits, "After that you can inspect your hive.")
            return
        self.notice.hide()
        self.side.edit(False)
        self.tabs.go(HIVE)
        self._new = True  # the bees that are there now stay until there are new ones
        self._free = False
        self._watch.busy = True
        self._set_playing(True)
        self._runner.prepare()
        self._game.bring_to_front()  # before the overlay shows, so that nothing of this window stays in front
        self._pressed_f11 = False
        self._fills_screen()
        self.overlay.begin(self._fills_screen)  # and a second after that one went to the side, the macro starts
        self._keys.start()

    def _fills_screen(self) -> bool:
        """Whether Roblox is full screen. When it isn't, this presses F11 for that. But only once, because the next time it would
        go back."""
        if not self._game.find() or self._game.is_full_screen():
            return True
        if not self._pressed_f11 and self._game.in_front():
            self._pressed_f11 = True
            self._game.press("f11")
            log.info("Pressed F11 to make Roblox full screen")
        return False

    def _start(self) -> None:
        self._keys.stop()
        self._runner.start(self._macro)

    def _stop(self) -> None:
        if self._keys.isActive():  # the macro hasn't started yet
            self._on_finished("stopped", "Stopped.", "")
        else:
            self._runner.stop()

    def _look_for_overlay(self) -> None:
        """When it shows up on the pictures of the macro, it has to stay away from where the macro looks."""
        if self._overlay_is_on_pictures():
            self.overlay.seen_by_macro = True

    def _overlay_is_on_pictures(self) -> bool:
        try:
            camera = self._camera()
            _, _, width, height = self._game.area()
            pixels = camera.picture(width // 2 - 100, height // 2 - 40, 200, 80).astype(np.int16)
            camera.close()
        except Exception:
            log.exception("Couldn't check the overlay")
            return True
        yellow = (np.abs(pixels - (93, 232, 255)).max(axis=2) < 14).mean()
        return bool(yellow > 0.25 or (pixels.max(axis=2) < 6).mean() > 0.95)

    def _set_playing(self, playing: bool) -> None:
        self._playing = playing
        self.prompt.button.setEnabled(not playing)
        self.account.setEnabled(not playing)
        self.shop.trades.pause(playing)
        self.side.setEnabled(not playing)  # so that nothing of what you change gets into the hive that is collected
        self.hive.fillable = not playing
        self.hive.update()
        self.go.change(f"Stop ({STOP_KEY})" if playing else "Inspect hive", "red" if playing else "green", "stop" if playing else "play")
        self._show_buttons()

    # ---------------------------------------------------------- what the macro reports

    def _on_step(self, title: str, detail: str, part: float | None) -> None:
        self.overlay.step(title, detail, part)

    def _on_paused(self) -> None:
        self.notice.say("Paused", "Click on Roblox to go on.", colour=theme.BLUE)
        self.overlay.pause()

    def _on_resumed(self) -> None:
        self.notice.hide()
        self.overlay.resume()

    def _on_free(self) -> None:
        """The macro has seen everything, and only has to read it now."""
        self._free = True
        self.overlay.free()
        self._come_forward()

    def _on_row(self, values: dict) -> None:
        if Hive.takes(values):
            if self._new:
                self._new = False
                if self._steps:  # so that what you made yourself can still come back
                    self._steps = [*self._steps, self.hive.contents][-STEPS:]
                self.side.open(None)
                self.hive.fill({})
            self.hive.put(values)
        elif self.mine.album.put(values) or self.mine.keep(values):
            self._on_mine()
        elif isinstance(values.get("Honey"), int) and self._diary.add(values["Honey"]):
            self._on_honey()

    def _on_honey(self) -> None:
        """There is a new reading in the diary."""
        if self.tabs.now == CHARACTER:
            self.honey.refresh()

    def _on_finished(self, how: str, title: str, detail: str) -> None:
        self._keys.stop()
        self._soon.stop()
        self._watch.busy = False
        self.overlay.end()
        self._set_playing(False)
        self._ahead.start()
        if how == "done":  # when it stops halfway, the last one is still there with Load hive
            self.mine.hive = self.hive.contents
            self._on_mine()
        self._sync()
        self.notice.hide()
        if how != "stopped":
            self.notice.say(title.rstrip("."), detail, colour=theme.BLUE if how == "done" else theme.RED)
        if not self._free and how != "stopped":  # otherwise it already is in front, or the game should stay there
            self._come_forward()

    def _come_forward(self) -> None:
        QApplication.alert(self)  # flashes in the taskbar when Windows keeps the game in front
        self._game.put_on_top(int(self.winId()))
        self.raise_()
        self.activateWindow()

    # ---------------------------------------------------------- the hive

    def _on_hive(self) -> None:
        """Something in the hive is different. When you did that, you can undo it. What happens while you hold a button down is one
        thing."""
        before, self._now = self._now, self.hive.contents
        if before != self._now and not (self._playing or self.side.bee.holding or self.side.beequip.holding):
            self._steps = [*self._steps, before][-STEPS:]
        self._show_buttons()
        self._saver.start()
        self._ahead.start()

    def _replace(self, contents: Contents) -> None:
        """Show another hive, without counting that as something that you did."""
        self.side.open(None)
        self._now = contents
        self.hive.show_all(contents)

    def _clear(self) -> None:
        self.side.open(None)
        self.hive.show_all(NOTHING)

    def _undo(self) -> None:
        """One thing back, and the next time the one before that."""
        if self._steps and not self._playing:
            *self._steps, self._now = self._steps
            self.hive.show_all(self._now)
            if not self.side.values:
                self.side.open(None)  # the bee that was open isn't there anymore

    def _load(self) -> None:
        """Your own hive. This computer always has the newest one that it knows of, so it's there at once. Another computer can have
        something newer, and then that comes in its place."""
        self.side.open(None)
        self.hive.show_all(self.mine.hive)
        if time.monotonic() - self._asked > FRESH:
            self._sync()

    def _save_hive(self) -> None:
        """The hive is still there the next time."""
        self._save("hive", self.hive.contents.text())

    def _save(self, name: str, text: str) -> None:
        try:
            files.save(name, text)
        except OSError:
            log.exception("The %s couldn't be saved", name)

    def _load_hive(self) -> None:
        self.mine.load()
        self._show_mine()
        self._replace(Contents.read(files.saved("hive")))
        self._saver.stop()  # when it couldn't be read, it shouldn't be saved as an empty one

    # ---------------------------------------------------------- what is really yours

    def _on_mine(self) -> None:
        """Inspect hive found something of it."""
        self.mine.found(self.account.person.number if self.account.person else "")
        self._save("mine", self.mine.text())
        self._show_mine()

    def _show_mine(self) -> None:
        self.your_beequips.put(self.mine.hive.cells, self.mine.kept)
        self.equipment.put(self.mine.gear)
        self.stickers.renew()
        self.shop.renew()  # what you can sell and buy with all of that, and your own stickers
        self._show_buttons()

    def _sync(self) -> None:
        """What is on this computer and what is in your account become the same: the newest of those two."""
        if self.account.person and not self._playing:
            self._later.stop()
            self._asked = time.monotonic()
            cloud.sync(self.account.person, self.mine, self._tell)

    def _catch_up(self) -> None:
        """Brings what your account doesn't have yet. Whether it has something newer comes over your line, and without one it asks that."""
        if self.mine.is_new_for(self.account.person.number):
            self._sync()
        else:
            self._later.start(SOON)

    def _on_line(self, person: roblox.Person, there: bool, follows: bool = False) -> None:
        if self._is_you(person):
            self.shop.on_line(there, follows)
            self.updates.told = there

    def _on_opened(self, person: roblox.Person, done: int, collected: int) -> None:
        """What your line says first: how many trades you did, and when the newest of what you collected is from."""
        if not self._is_you(person):
            return
        self.profile.on_opened(done)
        self._later.stop()
        self._asked = time.monotonic()
        if self.mine.is_new_for(person.number) or collected != (self.mine.saved if self.mine.is_of(person.number) else -1):
            self._sync()

    def _on_past(self, person: roblox.Person, trades: list[dict]) -> None:
        """You did these trades just now."""
        if self._is_you(person):
            self.profile.on_past(trades)
            self.shop.on_past({str(one.get("item")) for one in trades})

    def _on_synced(self, person: roblox.Person, when: float, collected: int, things: dict | None) -> None:
        if not self._is_you(person) or self._playing or when != self.mine.when:
            return  # by now something else is going on, and that asks it again
        same = self.hive.contents == self.mine.hive  # so you didn't change anything in it
        if self.mine.take(person.number, collected, things):
            if same:
                self._replace(self.mine.hive)
            self._show_mine()
        self._save("mine", self.mine.text())
        self.shop.on_collected()
        if self.mine.is_new_for(person.number):  # your account doesn't have it anymore, because you weren't here for a year
            self._sync()

    def _on_not_synced(self) -> None:
        self._later.start(LATER)

    def _on_key_ended(self, person: roblox.Person) -> None:
        if self._is_you(person):
            self.account.put(None)
            self._save_account()

    # ---------------------------------------------------------- who you are

    def _log_in(self) -> None:
        """Opens the page of Roblox in your browser."""
        if not self._login or self._login.over:
            self._login = roblox.Login(self._tell)
        try:
            page = self._login.open()
        except OSError:
            log.exception("There is no place to come back to")
            self._login = None
            self.notice.say("Logging in doesn't work now", "Close other windows of HiveHub, or restart your computer.")
            return
        if not QDesktopServices.openUrl(QUrl(page)):
            self.notice.say("You're not logged in", "Your browser didn't open.")

    def _on_logged_in(self, login: roblox.Login, person: roblox.Person) -> None:
        if login is not self._login:
            return
        self._login = None
        self.account.put(person)
        self._save_account()
        roblox.look_again(person, self._tell)  # for the rest of your avatar
        self._catch_up()
        if not self._playing:
            self.notice.say(f"Hi {person.name}!", colour=theme.BLUE)
            self._come_forward()

    def _on_not_logged_in(self, login: roblox.Login, why: str) -> None:
        if login is not self._login:
            return
        self._login = None
        if why and not self._playing:
            self.notice.say("You're not logged in", why)

    def _on_picture(self, person: roblox.Person) -> None:
        if self._is_you(person):
            self.account.put(person)
            self._save_account()

    def _is_you(self, person: roblox.Person) -> bool:
        """Whether that is who is logged in now, since the same time."""
        return self.account.person is not None and self.account.person.key == person.key

    def _on_left(self, person: roblox.Person) -> None:
        self._save_account()
        cloud.log_out(person)

    def _save_account(self) -> None:
        self._save("user", self.account.saved())
        if self.shop.on_account():
            self.updates.told = False  # until the new one is there

    # ---------------------------------------------------------- a newer version

    def _on_newest(self, said: dict) -> None:
        self.updates.heard(said)

    def _on_newer(self, version: str) -> None:
        self.prompt.say(f"Version {version} is ready.")
        self.prompt.slide(True)

    def _update(self) -> None:
        self.go.setEnabled(False)  # the program starts again in a moment
        self._on_updating(0)
        self.updates.install()

    def _on_updating(self, part: float) -> None:
        self.prompt.say(f"Getting version {self.updates.found['version']}\u2026", part=part)

    def _on_updated(self) -> None:
        """The new version is in place, so make room for it."""
        self.close()
        update.start_again()
        QApplication.quit()

    def _on_not_updated(self, why: str) -> None:
        self.go.setEnabled(True)
        self.prompt.say(why, bad=True)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self.tabs.now == HIVE:
            self.side.close_one()
        elif event.matches(QKeySequence.StandardKey.Undo) and self.tabs.now == HIVE:
            self._undo()
        elif event.matches(QKeySequence.StandardKey.Find):  # to the field of the tab that is open, when it has one
            for field in self.findChildren(Search):
                if field.isVisible():
                    field.entry.setFocus(Qt.FocusReason.ShortcutFocusReason)
                    field.entry.selectAll()  # so that what you type comes in its place
        elif event.key() == Qt.Key.Key_Escape:
            for page in (self.stickers, self.beequips, self.equipment, *self.shop.pages, self.your_beequips, self.your_stickers):
                if page.isVisible():
                    page.close_one()

    def closeEvent(self, event) -> None:
        self._keys.stop()
        self._soon.stop()
        self._watch.stop()
        self.updates.stop()
        self.shop.close()
        if self._login:
            self._login.stop()
        self._runner.stop()
        self._runner.wait_until_done(8)
        self.overlay.end()
        self.overlay.close()
        if self._saver.isActive():
            self._save_hive()
        event.accept()
