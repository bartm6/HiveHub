"""The parts that the window is made of. They look like the ones in the game: frames, buttons, tabs, counters and messages."""
from __future__ import annotations

import time

from PySide6.QtCore import (
    QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QRect, QRectF, QSequentialAnimationGroup, QSize, Qt, QTimer,
    QVariantAnimation, Signal,
)  # fmt: skip
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QScrollBar, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from . import icons, theme
from .draw import lines_of, write

LINE = 2  # how thick the lines around things are


def wide_of(text: str, size: float, kind: str = "title") -> float:
    return QFontMetricsF(theme.game_font(kind, 100)).horizontalAdvance(text) * size / 100


def frame(p: QPainter, box: QRectF, fill: str, edge: str = theme.EDGE) -> None:
    """A box with a line around it, like the panel of a bee."""
    p.fillRect(box, QColor(edge))
    p.fillRect(box.adjusted(LINE, LINE, -LINE, -LINE), QColor(fill))


class Glide(QObject):
    """Makes a scroll bar go smoothly to a place, instead of in steps. It moves once for every picture that the screen shows,
    so on a fast screen it's also smoother."""

    NOTCH, SECONDS = 130, 0.16  # so far it goes for one notch of the mouse wheel, and how long that takes

    def __init__(self, bar: QScrollBar) -> None:
        super().__init__(bar)
        self.fine = 1.0  # how many steps of the bar are one pixel
        self._bar, self._from, self._to, self._since = bar, 0.0, 0.0, 0.0
        self._timer = QTimer(self, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._step)
        bar.sliderPressed.connect(self.stop)
        bar.installEventFilter(self)

    @property
    def moving(self) -> bool:
        return self._timer.isActive()

    def stop(self) -> None:
        self._timer.stop()

    def eventFilter(self, _, event) -> bool:
        """The mouse wheel also works on the bar itself."""
        if event.type() == QEvent.Type.Wheel:
            self.turn(event)
            return True
        return False

    def turn(self, event) -> None:
        """The mouse wheel turned."""
        moved = event.pixelDelta().y()
        event.accept()
        if moved:  # a touchpad already goes smoothly
            self.stop()
            self._bar.setValue(self._bar.value() - round(moved * self.fine))
            return
        goal = (self._to if self.moving else self._bar.value()) - event.angleDelta().y() / 120 * self.NOTCH * self.fine
        one_picture = 1 / max(30.0, self._bar.screen().refreshRate())
        self._from, self._to = self._bar.value(), min(self._bar.maximum(), max(0, goal))
        self._since = time.perf_counter() - one_picture  # so that it starts right away
        self._timer.start(max(1, int(1000 * one_picture)))
        self._step()

    def _step(self) -> None:
        part = min(1.0, (time.perf_counter() - self._since) / self.SECONDS)
        self._bar.setValue(round(self._from + (self._to - self._from) * (1 - (1 - part) ** 3)))
        if part == 1:
            self.stop()


class Panel(QWidget):
    """A framed part of the window, in the colour of its tab. Where that is, there is no line at the top. With another colour as
    `back` there is a box of that in it, around what is inside. All tabs inside of a tab have the same one."""

    AROUND = 10  # so much of the colour of the tab is around that box

    def __init__(self, inside: QWidget | None = None, room: int = 16, fill: str = theme.MENU, back: str = "") -> None:
        super().__init__()
        self._room, self._inside, self.fill, self._back = room, inside, fill, back
        self._gap: QRectF | None = None
        if inside:
            inside.setParent(self)

    def open_below(self, tab: QRectF) -> None:
        self._gap = QRectF(tab.left() + LINE, 0, tab.width() - 2 * LINE, LINE)
        self.update()

    def resizeEvent(self, _) -> None:
        if self._inside:
            room = self._room + bool(self._back) * self.AROUND
            self._inside.setGeometry(self.rect().adjusted(room, room, -room, -room))

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        frame(p, QRectF(self.rect()), self.fill)
        if self._back:
            frame(p, QRectF(self.rect()).adjusted(self.AROUND, self.AROUND, -self.AROUND, -self.AROUND), self._back)
        if self._gap:
            p.fillRect(self._gap, QColor(self.fill))


class Button(QPushButton):
    """A button with a dark edge at the bottom, like Beequip Case and Sticker Book. It goes down when you press it."""

    LOOKS = {  # the front, with the mouse on it, the edge, the letters and the line around those
        "green": ("#7BE3B3", "#93EFC4", "#59A580", theme.INK, ""),
        "yellow": ("#DFD245", "#EDE15A", "#9A9130", theme.INK, ""),
        "red": ("#FC4B3C", "#FF6355", "#810E0E", "#FFFFFF", "#810E0E"),
        "light": ("#EEF5F5", "#FFFFFF", "#A9B9BF", theme.INK, ""),
    }
    DEEP = 4

    def __init__(self, text: str, look: str, picture: str, **more) -> None:
        super().__init__(text, **more)
        self._look, self._picture = look, picture
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # a click shouldn't leave a line around it
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def change(self, text: str, look: str, picture: str) -> None:
        self._look, self._picture = look, picture
        self.setText(text)
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(round(wide_of(self.text(), 20)) + 62, 44)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        front, over, edge, _, _ = self.LOOKS[self._look]
        if not self.isEnabled():
            p.setOpacity(0.45)
        down = self.isDown() and self.isEnabled()
        whole = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        face = whole.adjusted(0, self.DEEP - 1 if down else 0, 0, -1 if down else -self.DEEP)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(edge))
        p.drawRoundedRect(whole.adjusted(0, self.DEEP - 1 if down else 0, 0, 0), 7, 7)
        p.setBrush(QColor(over if self.underMouse() and self.isEnabled() else front))
        p.drawRoundedRect(face, 7, 7)
        self._draw_front(p, face)
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.INK), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(whole, 7, 7)

    def _draw_front(self, p: QPainter, face: QRectF) -> None:
        """The icon and the text."""
        _, _, _, ink, around = self.LOOKS[self._look]
        y = face.center().y()
        self._draw_icon(p, QRectF(face.left() + 14, y - 10, 20, 20), ink, around)
        write(p, self.text(), face.left() + 43, y + 0.5, 20, ink, side="left", edge=around, thick=3)

    def _draw_icon(self, p: QPainter, spot: QRectF, ink: str, around: str) -> None:
        if around:
            icons.paint(p, self._picture, spot, around, 5)
        icons.paint(p, self._picture, spot, ink, 2.4)


class Notice(QWidget):
    """A red or blue block with white letters, like the messages of the game. It drops down from the top of the window, and
    fades away after 3 seconds. The mouse goes straight through it."""

    DROP, STAY, FADE = 260, 3000, 450  # milliseconds
    HIGH, ROOM = 46, 5  # of the block, and what is above and below it

    def __init__(self) -> None:
        super().__init__()
        self.lines: tuple[str, ...] = ()
        self.colour = theme.RED
        self._new = False  # nobody has seen it yet
        self._down, self._clear = 1.0, 1.0  # how far it has dropped, and how much of it is still there
        drop = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=self.DROP, easingCurve=QEasingCurve.Type.OutCubic)
        fade = QVariantAnimation(self, startValue=1.0, endValue=0.0, duration=self.FADE)
        drop.valueChanged.connect(lambda down: self._move(down, 1.0))
        fade.valueChanged.connect(lambda clear: self._move(1.0, clear))
        self._life = QSequentialAnimationGroup(self)
        self._life.addAnimation(drop)
        self._life.addPause(self.STAY)
        self._life.addAnimation(fade)
        self._life.finished.connect(self.hide)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(120)
        self.hide()

    def say(self, *lines: str, colour: str = theme.RED) -> None:
        """Red is for when something went wrong."""
        self.lines, self.colour = tuple(line for line in lines if line), colour
        self.setAccessibleName(" ".join(self.lines))
        self._life.stop()
        self._new = True
        self._move(0.0, 1.0)
        self.updateGeometry()
        self.show()

    def _move(self, down: float, clear: float) -> None:
        self._down, self._clear = down, clear
        self.update()

    def _sizes(self) -> list[tuple[str, float]]:
        """The first line is a bit bigger when there are two."""
        return list(zip(self.lines, (17, 15) if len(self.lines) > 1 else (19,)))

    def sizeHint(self) -> QSize:
        wide = max((wide_of(text, size) for text, size in self._sizes()), default=0)
        return QSize(round(wide) + 36, self.HIGH + 2 * self.ROOM)

    def paintEvent(self, _) -> None:
        if self._new:  # the time only starts when you can see it, so not when the window is minimised
            self._new = False
            self._life.start()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._clear)
        block = QRectF(0, self.ROOM - (self.ROOM + self.HIGH) * (1 - self._down), self.width(), self.HIGH)
        p.fillRect(block, QColor(self.colour))
        middle = block.center()
        for (text, size), y in zip(self._sizes(), (-9.5, 11) if len(self.lines) > 1 else (1,)):
            write(p, text, middle.x(), middle.y() + y, size, "white", room=self.width() - 20)


class Choices(QWidget):
    """Names next to each other, like Stats and Use Item: the chosen one is yellow."""

    changed = Signal(int)

    def __init__(self, names: list[str], size: float, high: int, wide: int = 0) -> None:
        """Without `wide` they share the whole width."""
        super().__init__()
        self.names, self._size = names, size
        self.now = 0
        self._over = -1
        self._ring = False  # shows which tab the arrow keys start from
        self.setFixedHeight(high)
        if wide:
            self.setFixedWidth(wide * len(names) + LINE)
        self.setSizePolicy(QSizePolicy.Policy.Fixed if wide else QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(", ".join(names))

    def go(self, number: int) -> None:
        if number != self.now and 0 <= number < len(self.names):
            self.now = number
            self.update()
            self.changed.emit(number)

    def rename(self, names: list[str]) -> None:
        """Other names for the same ones."""
        if names != self.names:
            self.names = names
            self.setAccessibleName(", ".join(names))
            self.update()

    def place(self, number: int) -> QRectF:
        """Where a tab is, with the lines around it."""
        each = (self.width() - LINE) / len(self.names)
        left, right = round(number * each), round((number + 1) * each)
        return QRectF(left, 0, right - left + LINE, self.height())

    def _at(self, x: float) -> int:
        return next((i for i in range(len(self.names)) if self.place(i).left() <= x < self.place(i).right() - LINE), -1)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i, name in enumerate(self.names):
            box, on = self.place(i), i == self.now
            frame(p, box, theme.YELLOW if on else theme.OLIVE_OVER if i == self._over else theme.OLIVE)
            write(
                p, name, box.center().x(), box.center().y() + 1, self._size, theme.INK if on else "white", room=box.width() - 20,
                edge="" if on else theme.OLIVE_EDGE, thick=3,
            )  # fmt: skip
            if on and self._ring:
                self._draw_ring(p, box)

    @staticmethod
    def _draw_ring(p: QPainter, box: QRectF) -> None:
        p.setPen(QPen(QColor(theme.INK), 2, Qt.PenStyle.DotLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(box.adjusted(6, 6, -6, -6))

    def mouseMoveEvent(self, event) -> None:
        over = self._at(event.position().x())
        if over != self._over:
            self._over = over
            self.setCursor(Qt.CursorShape.PointingHandCursor if over >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _) -> None:
        self._over = -1
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.go(self._at(event.position().x()))

    def focusInEvent(self, event) -> None:
        self._ring = event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        self.update()

    def focusOutEvent(self, _) -> None:
        self._ring = False
        self.update()

    def keyPressEvent(self, event) -> None:
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step:
            self.go(self.now + step)
        else:
            super().keyPressEvent(event)


class Tabs(Choices):
    """The tabs of a binder: each has its own colour, and the open one goes on into the page below it, which has the same colour."""

    LOWER, SLANT, ROUND = 5, 9, 8  # a closed tab is a bit lower, and what the sides of a tab look like

    def __init__(self, names: list[str], colours: list[str], size: float, high: int, wide: int = 0, behind: str = "") -> None:
        """With something `behind` them they are as wide as the window, and draw the line above the page themselves."""
        super().__init__(names, size, high, wide)
        self.colours, self._behind = colours, behind

    @property
    def colour(self) -> str:
        """Of the open one, and so also of its page."""
        return self.colours[self.now]

    def place(self, number: int) -> QRectF:
        """Where a tab is. The slanted sides of two of them are on top of each other."""
        each = (self.width() - self.SLANT) / len(self.names)
        left, right = round(number * each), round((number + 1) * each) + self.SLANT
        return QRectF(left, 0, right - left, self.height())

    def _at(self, x: float) -> int:
        return next((i for i in range(len(self.names)) if 0 <= x - self.place(i).left() - self.SLANT / 2 < self.place(i).width() - self.SLANT), -1)

    def _edge(self, box: QRectF) -> QPainterPath:
        """The line around a tab: up on the left side, and down on the right side. The bottom is open."""
        slant, r = self.SLANT, self.ROUND
        path = QPainterPath(box.bottomLeft())
        path.lineTo(box.left() + slant - 2, box.top() + r)
        path.quadTo(box.left() + slant, box.top(), box.left() + slant + r, box.top())
        path.lineTo(box.right() - slant - r, box.top())
        path.quadTo(box.right() - slant, box.top(), box.right() - slant + 2, box.top() + r)
        path.lineTo(box.bottomRight())
        return path

    def paintEvent(self, _) -> None:
        p, whole = QPainter(self), QRectF(self.rect())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._behind:
            p.fillRect(whole, QColor(self._behind))
        for i in sorted(range(len(self.names)), key=lambda i: (i == self.now, -abs(i - self.now))):  # the open one is on top
            on, box = i == self.now, self.place(i).adjusted(LINE / 2, LINE / 2, -LINE / 2, 1)  # and a bit into the page
            if not on:
                box.setTop(box.top() + self.LOWER)
            elif self._behind:
                p.fillRect(QRectF(0, whole.bottom() - LINE, whole.width(), LINE), QColor(theme.EDGE))  # below all the others
            colour = QColor(self.colours[i])
            edge = self._edge(box)
            p.fillPath(edge, colour if on else colour.darker(108 if i == self._over else 122))
            p.strokePath(edge, QPen(QColor(theme.EDGE), LINE, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin))
            write(p, self.names[i], box.center().x(), box.center().y() + 1, self._size, theme.INK, room=box.width() - 36)
            if on and self._ring:
                self._draw_ring(p, box.adjusted(self.SLANT, 0, -self.SLANT, 0))


class Prompt(QWidget):
    """A block that slides into the open page from the right, at 30% of the height of the window. It says that there is a new
    version. It comes from behind the line around the page, and it stays inside of that."""

    wanted = Signal()  # you clicked on the button

    WIDE, TITLE, LINE_HIGH, HOW_HIGH, ROOM = 306, 38, 21, 0.3, 14

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.lines: list[str] = []
        self.part: float | None = None  # how much of the download is there
        self._bad = False
        self._edge = 0  # where the line at the right side of the page starts
        self.button = Button("Update", "green", "down", parent=self, clicked=lambda: self.wanted.emit())
        self._slide = QPropertyAnimation(self, b"pos", self, duration=420, easingCurve=QEasingCurve.Type.OutCubic)
        self._slide.finished.connect(lambda: self.setVisible(self.open))
        self.open = False
        self.setMouseTracking(True)
        self.hide()

    def say(self, words: str, bad: bool = False, part: float | None = None) -> None:
        """With `part` there is a bar instead of the button."""
        self.lines, self._bad, self.part = lines_of(words, 16, self.WIDE - 36, "title"), bad, part
        self.setFixedSize(self.WIDE, self.TITLE + 74 + self.LINE_HIGH * len(self.lines))
        self.button.resize(self.button.sizeHint())
        self.button.move((self.WIDE - self.button.width()) // 2, self.height() - self.button.height() - 10)
        self.button.setVisible(part is None)
        self.setAccessibleName(f"New version. {words}")
        self.update()

    def _place(self, open_: bool) -> QPoint:
        return QPoint(self._edge - (self.WIDE + self.ROOM if open_ else 0), round(self.parentWidget().height() * self.HOW_HIGH))

    def moveEvent(self, _) -> None:
        """What is still behind that line doesn't show."""
        self.setMask(QRect(0, 0, max(1, self._edge - self.x()), self.height()))

    resizeEvent = moveEvent  # with more lines it gets higher

    def follow(self, edge: int) -> None:
        """The window got another size."""
        self._edge = edge
        self._slide.stop()
        self.move(self._place(self.open))
        self.setVisible(self.open)

    def slide(self, open_: bool) -> None:
        if open_ == self.open:
            return
        self.open = open_
        self._slide.stop()
        if open_:
            if self.isHidden():
                self.move(self._place(False))
            self.show()
            self.raise_()
        self._slide.setStartValue(self.pos())
        self._slide.setEndValue(self._place(open_))
        self._slide.start()

    def _cross(self) -> QRectF:
        return QRectF(self.WIDE - 36, 6, 26, 26)

    def mouseMoveEvent(self, event) -> None:
        on = self.part is None and self._cross().contains(event.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if on else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event) -> None:
        """Closes it with the X. It comes back when the program starts again."""
        if event.button() == Qt.MouseButton.LeftButton and self.part is None and self._cross().contains(event.position()):
            self.slide(False)

    def paintEvent(self, _) -> None:
        p, whole = QPainter(self), QRectF(self.rect())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        frame(p, whole, theme.MENU)
        p.fillRect(QRectF(LINE, LINE, whole.width() - 2 * LINE, self.TITLE - LINE), QColor(theme.BOX))
        write(p, "New version", 16, self.TITLE / 2 + 1, 20, theme.INK, side="left")
        if self.part is None:
            icons.paint(p, "cross", self._cross().adjusted(6, 6, -6, -6), theme.INK, 2.6)
        for i, line in enumerate(self.lines):
            write(p, line, self.WIDE / 2, self.TITLE + 10 + self.LINE_HIGH * (i + 0.5), 16, theme.RED if self._bad else theme.INK)
        if self.part is not None:
            bar = QRectF(18, self.height() - 46, self.WIDE - 36, 24)
            frame(p, bar, "#6F6D61")
            p.fillRect(QRectF(bar.left() + LINE, bar.top() + LINE, (bar.width() - 2 * LINE) * self.part, bar.height() - 2 * LINE), QColor("#7BE3B3"))
            write(p, f"{self.part:.0%}", bar.center().x(), bar.center().y() + 0.5, 15, "white", edge=theme.INK, thick=2.8)


class Counter(QWidget):
    """A name and a number, like Honey and Pollen at the top of the game."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self._name, self.value = name, "\u2013"
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def put(self, value: str) -> None:
        self.value = value or "\u2013"
        self.setAccessibleName(f"{self._name}: {self.value}")
        self.updateGeometry()
        self.update()

    def _field(self) -> float:
        return max(70.0, wide_of(self.value, 20, "bold") + 26)

    def sizeHint(self) -> QSize:
        return QSize(round(wide_of(self._name, 17) + self._field()) + 28, 36)

    def paintEvent(self, _) -> None:
        p, box = QPainter(self), QRectF(self.rect())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.EDGE), 1.5))
        p.setBrush(QColor("#EEF5F5"))
        p.drawRoundedRect(box.adjusted(1, 1, -1, -1), 6, 6)
        field = QRectF(box.right() - self._field() - 7, 5, self._field(), box.height() - 10)
        p.fillRect(field, QColor("#6F6D61"))
        write(p, self._name, 10, box.center().y() + 0.5, 17, theme.INK, side="left")
        write(p, self.value, field.left() + 8, field.center().y(), 20, "#FFE280", "bold", "left", edge="#2B2A22", thick=2.6)


class Counters(QWidget):
    """A few of those next to each other."""

    def __init__(self, *names: str) -> None:
        super().__init__()
        self.all = {name: Counter(name) for name in names}
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for one in self.all.values():
            row.addWidget(one)

    def put(self, name: str, value: str) -> None:
        self.all[name].put(value)


class Search(QWidget):
    """A field to search in. Escape empties it, and then you can go on typing. Escape in an empty one leaves it."""

    changed = Signal(str)

    def __init__(self, hint: str) -> None:
        super().__init__()
        self.setFixedSize(300, 38)
        self.entry = QLineEdit(self)
        self.entry.setPlaceholderText(hint)
        self.entry.setFont(theme.font(17))
        self.entry.setFrame(False)
        self.entry.setStyleSheet(f"QLineEdit {{ background: transparent; color: {theme.INK}; border: 0; }}")
        self.entry.textChanged.connect(self.changed)
        self.entry.textChanged.connect(lambda _: self.update())
        self.entry.setAccessibleName(hint)
        self.entry.installEventFilter(self)
        self.setFocusProxy(self.entry)

    def eventFilter(self, _, event) -> bool:
        if event.type() in (event.Type.FocusIn, event.Type.FocusOut):
            self.update()
        elif event.type() == event.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            if self.entry.text():
                self.entry.clear()
            else:
                self.window().setFocus()  # otherwise a button can get it later
            return True
        return False

    def _cross(self) -> QRectF:
        return QRectF(self.width() - 32, self.height() / 2 - 11, 22, 22)

    def resizeEvent(self, _) -> None:
        self.entry.setGeometry(38, 3, self.width() - 74, self.height() - 4)

    def mousePressEvent(self, event) -> None:
        if self.entry.text() and self._cross().adjusted(-8, -8, 8, 8).contains(event.position()):
            self.entry.clear()
        self.entry.setFocus()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.INK if self.entry.hasFocus() else theme.EDGE), 2))
        p.setBrush(QColor("white" if self.entry.hasFocus() else "#EEF5F5"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 6, 6)
        icons.paint(p, "search", QRectF(11, self.height() / 2 - 10, 20, 20), theme.INK, 2.4)
        if self.entry.text():
            icons.paint(p, "cross", self._cross().adjusted(4, 4, -4, -4), theme.INK, 3)


class Section(QWidget):
    """A tab that has tabs of its own. Next to those is what belongs to the open one, such as a field to search in.

    Every page is a Panel or has one as `panel`, in the colour of its tab.
    """

    HIGH = 47  # the row with the tabs. What is next to them is not against the page

    def __init__(self, *parts: tuple[str, QWidget, QWidget | None]) -> None:
        super().__init__()
        self._panels = [page if isinstance(page, Panel) else page.panel for _, page, _ in parts]
        self.tabs = Tabs([name for name, _, _ in parts], [panel.fill for panel in self._panels], 19, 41, 158)
        self.pages = QStackedWidget()
        self._beside = [beside for _, _, beside in parts]
        row = QWidget()
        row.setFixedHeight(self.HIGH)
        above = QHBoxLayout(row)
        above.setContentsMargins(0, 0, 0, 0)
        above.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignBottom)
        above.addStretch(1)
        for number, (_, page, beside) in enumerate(parts):
            self.pages.addWidget(page)
            self._panels[number].open_below(self.tabs.place(number))
            if beside:
                above.addWidget(beside, 0, Qt.AlignmentFlag.AlignTop)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(row)
        box.addWidget(self.pages, 1)
        self.tabs.changed.connect(self._show)
        self._show(0)

    def lay_out(self, size: QSize) -> list[QWidget]:
        """Give all pages their places, also when nobody has opened them yet. Gives those pages."""
        pages = [self.pages.widget(i) for i in range(self.pages.count())]
        for one in (self, *pages):
            if not one.isVisible():
                one.resize(size if one is self else self.pages.size())
                one.grab(QRect(0, 0, 1, 1))  # that is how Qt does it for something that doesn't show
        return pages

    def _show(self, number: int) -> None:
        self.pages.setCurrentIndex(number)
        for i, one in enumerate(self._beside):
            if one:
                one.setVisible(i == number)
