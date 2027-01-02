"""The tab Honey: how much honey you have, and a graph of that over time."""
from __future__ import annotations

import math
import re
import time
from bisect import bisect_left, bisect_right
from typing import NamedTuple

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import theme
from .draw import round_pen, write
from .widgets import LINE, Choices, Counters, Panel, frame, wide_of

PERIODS = "Last hour", "24 hours", "7 days", "Everything"
APART = 600  # with more seconds between two readings you weren't playing
ABOVE = 0.15  # at least so much of a step is above the highest point
AHEAD = 1 / 6  # so much time that still has to come is at the right: 10 minutes behind the last hour, and as wide in the others
_NAMES = ("", "K", "M", "B", "T", "Qa", "Qi", "Sx")


# ---------------------------------------------------------- how numbers and times are written


def full(n: int) -> str:
    return f"{n:,}"


def short(n: int) -> str:
    """Three digits, like the game does it: 1.90T, 28.7M and 120M. Below 10,000 it's the whole number."""
    if n < 10_000:
        return full(n)
    n = round(float(f"{n:.2e}"))  # so that 999,900 is 1.00M, and not 1000K
    power = min((len(str(n)) - 1) // 3, len(_NAMES) - 1)
    part = n / 1000**power
    return f"{part:,.{max(0, 3 - len(str(int(part))))}f}{_NAMES[power]}"


def on_side(steps: list[float]) -> list[str]:
    """How to write round numbers, all in the same way: 156.8B, 157.0B and 157.2B."""
    power = min(int(math.log10(steps[-1]) // 3), len(_NAMES) - 1) if steps[-1] >= 10_000 else 0
    apart = (steps[1] - steps[0]) / 1000**power
    decimals = next((n for n in range(6) if abs(apart * 10**n - round(apart * 10**n)) < 1e-6), 6) if power else 0
    return [f"{step / 1000**power:,.{decimals}f}{_NAMES[power]}" if step else "0" for step in steps]


def _steps(high: float, about: int = 7) -> list[float]:
    """Round numbers for the side of the graph, from 0 to a bit above `high`, so that the line never touches the top."""
    high = max(100, high)
    size = 10 ** math.floor(math.log10(high / about))
    step = next(m * size for m in (1, 2, 2.5, 5, 10) if m * size >= high / about * 0.999)
    return [i * step for i in range(math.ceil(high / step + ABOVE - 1e-9) + 1)]


def _moments(start: float, end: float, about: int) -> list[tuple[float, str]]:
    """Round times for the bottom of the graph, with how to write them."""
    step = next(step for step in (60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 86400) if (end - start) / step <= about or step == 86400)
    zone = time.localtime(start).tm_gmtoff
    first = math.ceil((start + zone) / step) * step - zone
    return [(at, time.strftime("%H:%M", time.localtime(at))) for at in range(int(first), int(end) + 1, step)]


def moment(at: float) -> str:
    return time.strftime("%d %b, %H:%M", time.localtime(at)).lstrip("0")


def day(at: float, further: int = 0) -> float:
    """When that day started, or another one some days further."""
    return time.mktime((*time.localtime(at)[:2], time.localtime(at)[2] + further, 0, 0, 0, 0, 0, -1))


class Span(NamedTuple):
    """A day or a month at the bottom of the graph."""

    start: float
    end: float
    words: str


def spans(start: float, end: float, wide: float) -> list[Span]:
    """All days from `start` to `end`. When there are too many of them for the width of the graph, only one in so many days,
    and with even more of them the months. The last one always is today."""
    days = [day(start)]
    while (after := day(days[-1], 1)) <= end:
        days.append(after)
    each = wide / ((end - start) / 86400)
    every = next((n for n in (1, 2, 3, 7, 14) if n * each >= 60), 0)
    if every:
        how = "%a %d %b" if each >= 120 else "%d %b"
        name = lambda at: re.sub(r"\b0", "", time.strftime(how, time.localtime(at)))
        return [Span(max(at, start), min(day(at, 1), end), name(at)) for at in days[::-every]][::-1]
    firsts = [days[0], *(at for at in days[1:] if time.localtime(at).tm_mday == 1), end]
    every = math.ceil(70 / (each * 30))
    return [Span(max(a, start), b, time.strftime("%b %Y", time.localtime(a))) for a, b in list(zip(firsts, firsts[1:]))[::-every]][::-1]


def runs_of(readings: list[tuple[float, int]]) -> list[list[tuple[float, int]]]:
    """The readings, cut where you weren't playing."""
    runs = []
    for one in readings:
        if not runs or one[0] - runs[-1][-1][0] > APART:
            runs.append([])
        runs[-1].append(one)
    return runs


def _thin(run: list[tuple[float, int]], every: float) -> list[tuple[float, int]]:
    """A week has thousands of readings, so of every few seconds only the first, the last, the lowest and the highest."""
    if len(run) < 5 or every <= 0:
        return run
    parts = {}
    for one in run:
        parts.setdefault(int((one[0] - run[0][0]) / every), []).append(one)
    honey = lambda one: one[1]
    return [one for part in parts.values() for one in sorted({part[0], part[-1], min(part, key=honey), max(part, key=honey)})]


# ---------------------------------------------------------- what every graph has

THIN = "#241B2A35"  # the lines behind it


def draw_days(p: QPainter, plot: QRectF, start: float, end: float, right: float) -> None:
    """A column for every day, with its name below it. Those can go on until `right`."""
    x = lambda at: plot.left() + (at - start) / max(1, end - start) * plot.width()
    names = []
    for one in spans(start, end, plot.width()):
        left, half = x(one.start), wide_of(one.words, 15) / 2 + 4
        names.append((min((left + x(one.end)) / 2, right - half), half, one.words))
        if one.start > start:
            p.setPen(QPen(QColor(THIN), 1.5))
            p.drawLine(QPointF(round(left) + 0.5, plot.top()), QPointF(round(left) + 0.5, plot.bottom()))
    close = lambda a, b: b[0] - a[0] < a[1] + b[1]
    if len(names) > 1 and close(*names[:2]):  # the first and the last day can be too short for their names
        del names[0]
    if len(names) > 1 and close(*names[-2:]):
        del names[-1]
    for middle, _, words in names:
        write(p, words, middle, plot.bottom() + 20, 15, theme.SOFT)


def draw_dot(p: QPainter, where: QPointF, r: float = 6) -> None:
    p.setPen(QPen(QColor(theme.INK), r / 3))
    p.setBrush(QColor(theme.GOLD))
    p.drawEllipse(where, r, r)
    p.setBrush(Qt.BrushStyle.NoBrush)


def draw_about(p: QPainter, whole: QRectF, plot: QRectF, spot: QPointF, title: str, words: str) -> None:
    """An upright line at this spot, and what it says about that in a box next to it."""
    p.setPen(QPen(QColor(theme.SOFT), 1))
    p.drawLine(QPointF(spot.x(), plot.top()), QPointF(spot.x(), plot.bottom()))
    draw_dot(p, spot)
    wide = max(wide_of(title, 18), wide_of(words, 15)) + 28
    left = spot.x() + 14 if spot.x() + 14 + wide < whole.width() else spot.x() - 14 - wide
    top = min(max(4, spot.y() - 36), whole.height() - 70)
    frame(p, QRectF(left, top, wide, 32), theme.YELLOW)
    write(p, title, left + wide / 2, top + 16.5, 18, theme.INK)
    frame(p, QRectF(left, top + 32 - LINE, wide, 32), "white")
    write(p, words, left + wide / 2, top + 47, 15, theme.INK)


def fill_below(p: QPainter, plot: QRectF, line: list[QPointF]) -> None:
    """Yellow, from this line to the bottom."""
    below = QLinearGradient(plot.topLeft(), plot.bottomLeft())
    below.setColorAt(0, QColor("#FFD84A"))
    below.setColorAt(1, QColor("#FFF0BC"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(below)
    p.drawPolygon(QPolygonF([QPointF(line[0].x(), plot.bottom()), *line, QPointF(line[-1].x(), plot.bottom())]))
    p.setBrush(Qt.BrushStyle.NoBrush)


# ---------------------------------------------------------- the graph


class Graph(QWidget):
    TOP, RIGHT, BOTTOM = 26, 34, 44

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(180)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("Your total honey over time")
        self.points: list[tuple[float, int]] = []  # time and honey
        self.start, self.now, self.end = 0.0, 1.0, 1.1  # the times at both sides, and where the line ends
        self._in_days = False
        self._runs: list[list[tuple[float, float]]] = []  # what to draw: the readings, with how they come in and go out
        self._lines: list[list[QPointF]] = []  # the same as places on the graph
        self.steps: list[float] = [0, 1]
        self._names: list[str] = ["0", "1"]
        self._left = 60.0  # the room for those
        self._at: int | None = None  # the reading under the mouse

    def put(self, readings: list[tuple[float, int]], start: float, now: float, in_days: bool) -> None:
        """Show your readings since `start`. When you weren't playing then or now, the line goes on there. It ends at the time that
        it is now, with some empty time behind it."""
        now = max(now, start + 1)  # when the first reading is only just there
        looked = None if self._at is None else self.points[self._at]
        first, last = bisect_left(readings, (start, 0)), bisect_right(readings, (now, math.inf))
        self.points, self.start, self.now, self.end, self._in_days = readings[first:last], start, now, now + AHEAD * (now - start), in_days
        shown: list[tuple[float, float]] = list(self.points)
        if first:
            (before, had), (after, have) = readings[first - 1], shown[0] if shown else (now, readings[first - 1][1])
            shown.insert(0, (start, had + (have - had) * (start - before) / max(1, after - before)))
        if shown:
            shown.append((now, shown[-1][1]))
            self.steps = _steps(max(honey for _, honey in shown))
            self._names = on_side(self.steps)
            self._left = max(wide_of(name, 15) for name in self._names) + 30
        self._runs = runs_of(shown)
        if looked:
            i = bisect_left(self.points, looked)
            self._at = i if looked in self.points[i : i + 1] else None
        self._lines = []
        self.update()

    def resizeEvent(self, _) -> None:
        self._lines = []

    def _plot(self) -> QRectF:
        return QRectF(self.rect()).adjusted(self._left, self.TOP, -self.RIGHT, -self.BOTTOM)

    def _x(self, at: float) -> float:
        plot = self._plot()
        return plot.left() + (at - self.start) / max(1, self.end - self.start) * plot.width()

    def place(self, at: float, honey: float) -> QPointF:
        plot = self._plot()
        return QPointF(self._x(at), plot.bottom() - honey / self.steps[-1] * plot.height())

    def mouseMoveEvent(self, event) -> None:
        if self.points:
            plot = self._plot()
            wanted = self.start + (event.position().x() - plot.left()) / max(1, plot.width()) * (self.end - self.start)
            i = min(bisect_left(self.points, (wanted, 0)), len(self.points) - 1)
            self._look(i - 1 if i and wanted - self.points[i - 1][0] < self.points[i][0] - wanted else i)

    def leaveEvent(self, _) -> None:
        self._look(None)

    def focusOutEvent(self, event) -> None:
        self._look(None)
        super().focusOutEvent(event)

    def keyPressEvent(self, event) -> None:
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step and self.points:
            last = len(self.points) - 1
            self._look(last if self._at is None else min(last, max(0, self._at + step)))
        else:
            super().keyPressEvent(event)

    def _look(self, i: int | None) -> None:
        if i != self._at:
            self._at = i
            self.update()

    def paintEvent(self, _) -> None:
        p, plot = QPainter(self), self._plot()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.INK), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.CARD))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 12, 12)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if not self._runs:
            p.setPen(QColor(theme.SOFT))
            p.setFont(theme.font(18))
            words = "Nothing yet. Play with Roblox in front, and your honey shows up here."
            p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, words)
            return
        self._lines = self._lines or [[self.place(*one) for one in _thin(run, (self.end - self.start) / max(1, plot.width()))] for run in self._runs]
        lines = self._lines
        fill_below(p, plot, [spot for line in lines for spot in line])
        for step, name in zip(self.steps, self._names):
            y = round(self.place(self.start, step).y()) + 0.5
            p.setPen(QPen(QColor(theme.INK if step == 0 else THIN), 2 if step == 0 else 1.5))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            write(p, name, self._left - 12, y, 15, theme.SOFT, side="right")
        self._draw_times(p, plot)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(theme.SOFT), 2, Qt.PenStyle.DotLine, Qt.PenCapStyle.RoundCap))  # when you weren't playing
        for before, after in zip(lines, lines[1:]):
            p.drawLine(before[-1], after[0])
        p.setPen(round_pen(theme.GOLD_DEEP, 3.5))
        for line in lines:
            p.drawPolyline(QPolygonF(line))
        if self._at is not None:
            at, honey = self.points[self._at]
            draw_about(p, QRectF(self.rect()), plot, self.place(at, honey), full(honey), moment(at))

    def _draw_times(self, p: QPainter, plot: QRectF) -> None:
        """Hours below the place where they are, or a column for every day."""
        if self._in_days:
            draw_days(p, plot, self.start, self.end, plot.right())
            return
        for at, words in _moments(self.start, self.end, max(2, int(plot.width() // 110))):
            write(p, words, self._x(at), plot.bottom() + 20, 15, theme.SOFT)


# ---------------------------------------------------------- the page


class HoneyTab(QWidget):
    AGAIN = 3000  # milliseconds

    def __init__(self, readings: list[tuple[float, int]], fill: str) -> None:
        """`readings` is the list that keeps growing, with (time, honey)."""
        super().__init__()
        self._readings = readings
        self.head = Counters("Total honey")
        self.periods = Choices(list(PERIODS), 16, 34, 116)
        self.periods.now = 1
        self.periods.changed.connect(lambda _: self.refresh())
        self.graph = Graph()
        inside = QWidget()
        rows = QVBoxLayout(inside)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(14)
        rows.addWidget(self.periods, 0, Qt.AlignmentFlag.AlignRight)
        rows.addWidget(self.graph, 1)
        self.panel = Panel(inside, 18, fill, theme.INSIDE)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.panel)
        self._clock = QTimer(self, interval=self.AGAIN, timeout=self._go_on)
        self.refresh()

    def showEvent(self, _) -> None:
        self._clock.start()

    def hideEvent(self, _) -> None:
        self._clock.stop()

    def prepare(self) -> None:
        """Before you open it. It draws the graph when you do."""

    def _go_on(self) -> None:
        """The time goes on, also when there is no new reading. It's only drawn again when you can see that."""
        if time.time() - self.graph.now > (self.graph.end - self.graph.start) / max(1, self.graph.width()):
            self.refresh()

    def refresh(self) -> None:
        now = time.time()
        if self._readings:
            self.head.put("Total honey", full(self._readings[-1][1]))
        starts = now - 3600, now - 86400, day(now, -6), self._readings[0][0] if self._readings else now
        self.graph.put(self._readings, starts[self.periods.now], now, in_days=self.periods.now > 1)
