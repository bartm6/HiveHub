"""The cards on the right side of the window: a bee, and the beequip that it wears. They look like the panels in the game.

Every size here is measured on a screen with 150% display scaling. fit() makes a card as big as it has to be.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from typing import NamedTuple

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPixmap, QPolygonF, QTransform
from PySide6.QtWidgets import QLineEdit, QScrollBar, QWidget

from .draw import as_list, combo_box, draw_star, draw_tag, lines_of, paper, picture, put_picture, round_pen, write
from .facts import BEEQUIPS, Bonus, changed, kinds_of_bees, known_mutation, part_of
from .theme import BOX, EDGE, FAINT, INK, MENU, OLIVE, OLIVE_OVER, YELLOW, game_font
from .widgets import Button, Glide, wide_of

BEHIND = "#75808C", "#8B98A0"  # what is behind a picture, from the top to the bottom
RED, RED_OVER, DARK_RED = Button.LOOKS["red"][:3]  # the X in the corner, and every other button that takes something away
STOPPED = "#D9DBD0"  # a button for a lower or higher amount, when it can't be any lower or higher


def blend(box: QRectF, *colours: str, down: bool = False) -> QLinearGradient:
    result = QLinearGradient(box.topLeft(), box.bottomLeft() if down else box.topRight())
    for i, colour in enumerate(colours):
        result.setColorAt(i / max(1, len(colours) - 1), QColor(colour))
    return result


def fill_box(p: QPainter, box: QRectF, fill, round_by: float = 0) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(fill if isinstance(fill, QLinearGradient) else QColor(fill))
    p.drawRoundedRect(box, round_by, round_by)


def framed(p: QPainter, box: QRectF, edge: str, fill, width: float = 3) -> None:
    fill_box(p, box, edge)
    fill_box(p, box.adjusted(width, width, -width, -width), fill)


def draw_menu(p: QPainter, wide: float, high: float, title: str, middle: float = 199, room: float = 370) -> None:
    """A gray card that looks like the menus of the game, with its title in a light bar at the top."""
    framed(p, QRectF(0, 0, wide, high), "#86939C", MENU)
    fill_box(p, QRectF(3, 3, wide - 6, 65), BOX)
    write(p, title, middle, 36, 38.6, INK, room=room)


def _hanging(box: QRectF, round_by: float) -> QPainterPath:
    """A box that is only round at the bottom."""
    path = QPainterPath(box.topLeft())
    path.lineTo(box.topRight())
    path.lineTo(box.right(), box.bottom() - round_by)
    path.quadTo(box.bottomRight(), QPointF(box.right() - round_by, box.bottom()))
    path.lineTo(box.left() + round_by, box.bottom())
    path.quadTo(box.bottomLeft(), QPointF(box.left(), box.bottom() - round_by))
    path.closeSubpath()
    return path


def draw_button(p: QPainter, box: QRectF, text: str, size: float = 21, look: str = "green", on: bool = False, works: bool = True, down: bool = False) -> None:
    """One like Inspect hive and Clear, see Button. `on` is whether the mouse is on it, and `down` whether you press it."""
    (front, over, edge, ink, around), low = Button.LOOKS[look], Button.DEEP - 1 if down else 0
    p.save()
    p.setOpacity(1 if works else 0.45)
    fill_box(p, box.adjusted(0, low, 0, 0), edge, 7)
    face = box.adjusted(0, low, 0, low - Button.DEEP)
    fill_box(p, face, over if on and works else front, 7)
    write(p, text, face.center().x(), face.center().y(), size, ink, room=box.width() - min(24, box.width() * 0.12), edge=around, thick=3)
    p.restore()


class Card(QWidget):
    """Draws itself, and tells which part you clicked. The parts are named while drawing, with spot()."""

    clicked = Signal(str)
    typed = Signal(str, str)  # the part and the new text

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.values: dict = {}
        self._k, self._most = 1.0, math.inf  # how big it is, and how high it can be
        self._spots: list[tuple[str, QPolygonF]] = []
        self._mouse: QPointF | None = None
        self._again = QTimer(self)  # a button to change an amount goes on while you hold it
        self._again.timeout.connect(self._click_again)
        self._held = ""
        self.holding = False  # whether it's clicked again because you hold a button down
        self._deep: set[str] = set()  # the parts that are a button like Inspect hive
        self._down = ""  # the one of those that you press
        self._entry: QLineEdit | None = None
        self._asked = ""  # the part that you type a text for
        self.setMouseTracking(True)
        self.hide()

    def put(self, values: dict) -> None:
        self.values = values
        self.update()

    def get(self, name: str) -> str:
        return str(self.values.get(name, ""))

    # ---------------------------------------------------------- for the kinds of cards below

    def room(self, most: float = math.inf) -> tuple[float, float]:
        """Width and height at 150%. A card with a list that can scroll doesn't get higher than `most`, unless it has to."""
        raise NotImplementedError

    def draw(self, p: QPainter) -> None:
        raise NotImplementedError

    def spot(self, p: QPainter, name: str, box: QRectF) -> bool:
        """Make a part clickable. Tells whether the mouse is on it. Without a name you can't click there."""
        shape = p.transform().map(QPolygonF(box))
        self._spots.append((name, shape))
        return bool(name) and self._mouse is not None and self._part_at(self._mouse) == name

    def stepper(self, p: QPainter, box: QRectF, name: str, text: str, typing: bool = True, works: str = "-+") -> None:
        """A value with a button on both sides to make it lower or higher. A click on the value itself also works. A button that isn't in
        `works` doesn't do anything now, so that one is gray."""
        wide = 36
        for sign, x in (("-", box.left()), ("+", box.right() - wide)):
            button = QRectF(x, box.y(), wide, box.height())
            on = self.spot(p, f"{sign}{name}" if sign in works else "", button)
            framed(p, button, EDGE, "#FFF3A8" if on else YELLOW if sign in works else STOPPED)
            write(p, "\u2212" if sign == "-" else "+", button.center().x(), button.center().y(), 32, INK if sign in works else FAINT, "bold")
        middle = box.adjusted(wide - 3, 0, 3 - wide, 0)
        on = self.spot(p, f"{'type:' if typing else ''}{name}", middle)
        framed(p, middle, "#706847", OLIVE_OVER if on else OLIVE)
        write(p, text, box.center().x(), box.center().y(), 29, "white", room=middle.width() - 10, edge="#E03A3620", thick=3.4)

    def cross(self, p: QPainter, x: float, y: float = 10, size: float = 53) -> None:
        """The red X in the corner."""
        box, k = QRectF(x, y, size, size), size / 53
        fill_box(p, box, DARK_RED, 9 * k)
        fill_box(p, box.adjusted(k, 0, -k, -8 * k), RED_OVER if self.spot(p, "close", box) else RED, 8 * k)
        write(p, "X", box.center().x(), y + 23 * k, 42 * k, DARK_RED, "plain")

    def small_button(self, p: QPainter, box: QRectF, name: str, sign: str, colours: tuple[str, str], works: bool = True) -> None:
        """One with only a sign on it. When it doesn't do anything now, it's hard to see."""
        on = self.spot(p, name if works else "", box)
        p.save()
        p.setOpacity(1 if works else 0.35)
        fill_box(p, box, colours[on], 6)
        write(p, sign, box.center().x(), box.center().y(), 25, "white", "bold")
        p.restore()

    def button(self, p: QPainter, box: QRectF, name: str, text: str, colours=(OLIVE, OLIVE_OVER), size: float = 27) -> None:
        on = self.spot(p, name, box)
        framed(p, box, "#706847", colours[1] if on else colours[0])
        write(p, text, box.center().x(), box.center().y(), size, "white", room=box.width() - 16, edge="#D03A3620", thick=3.2)

    def deep_button(self, p: QPainter, box: QRectF, name: str, text: str, size: float = 21, look: str = "green", works: bool = True) -> None:
        """One like Inspect hive and Clear, see Button. It does something when you let go of it."""
        if works:
            self._deep.add(name)
        draw_button(p, box, text, size, look, self.spot(p, name if works else "", box), works, works and self._down == name)

    def ask(self, name: str, text: str, size: float = 27) -> None:
        """Type a new text in the place of a part. Enter keeps it and Esc doesn't."""
        self.stop_asking()
        shape = next((s for n, s in self._spots if n == name), None)
        if shape is None:
            return
        entry = self._entry = QLineEdit(text, self)
        self._asked = name
        entry.setFont(game_font("bold", size * self._k))
        entry.setAlignment(Qt.AlignmentFlag.AlignCenter)
        entry.setStyleSheet("QLineEdit { background: white; color: #1B2A35; border: 2px solid #1B2A35; padding: 0; min-height: 0; }")
        entry.setGeometry(shape.boundingRect().toAlignedRect())
        entry.returnPressed.connect(self.stop_asking)
        entry.installEventFilter(self)
        entry.selectAll()
        entry.show()
        entry.setFocus()

    def stop_asking(self, keep: bool = True) -> None:
        """Take away the text field, and use what is in it."""
        entry, self._entry = self._entry, None
        if entry:
            self.setFocus()  # otherwise a button at the bottom of the window gets it
            entry.hide()
            entry.deleteLater()
            if keep:
                self.typed.emit(self._asked, entry.text().strip())

    def eventFilter(self, entry, event) -> bool:
        if entry is self._entry and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.stop_asking(False)
            return True
        if entry is self._entry and event.type() == QEvent.Type.FocusOut:  # you clicked somewhere else
            self.stop_asking()
        return False

    # ---------------------------------------------------------- size, drawing and the mouse

    def fit(self, k: float, x: float, y: float, most: float = math.inf) -> None:
        self._k, self._most = k, most
        width, height = self.room(most)
        self.setGeometry(round(x), round(y), math.ceil(width * k), math.ceil(height * k))
        self.update()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.scale(self._k, self._k)
        self._spots.clear()
        self._deep.clear()
        self.draw(p)

    def _part_at(self, place: QPointF) -> str:
        return next((name for name, shape in reversed(self._spots) if shape.containsPoint(place, Qt.FillRule.OddEvenFill)), "")

    def mouseMoveEvent(self, event) -> None:
        before = self._part_at(self._mouse) if self._mouse else ""
        self._mouse = event.position()
        part = self._part_at(self._mouse)
        if part != before:
            self.setCursor(Qt.CursorShape.PointingHandCursor if part else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _) -> None:
        self._mouse = None
        self.update()

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        part = self._part_at(event.position())
        if part and event.button() == Qt.MouseButton.LeftButton:
            if part in self._deep:
                self._down = part
                self.update()
                return
            if part[0] in "+-":
                self._held = part
                self._again.start(420)
            self.clicked.emit(part)

    def mouseReleaseEvent(self, event) -> None:
        self._again.stop()
        down, self._down = self._down, ""
        if down:
            self.update()
            if self._part_at(event.position()) == down:
                self.clicked.emit(down)

    def _click_again(self) -> None:
        if self._held in (name for name, _ in self._spots):
            self._again.start(70)
            self.holding = True
            self.clicked.emit(self._held)
            self.holding = False
        else:
            self._again.stop()


# What the list of bees in the game looks like: the letters, and what is behind them.
FRAME, TITLE, BODY, VIEW, CELL = "#A39831", "#FFED4D", "#CCBE3D", "#7A7225", "#E6DF9E"
PALE, STRIP = "#F9F0A4", "#F2E149"  # behind an ability, and between two of those
QUIET, BRIGHT = "#808469", "#F5E264"
KINDS = {
    "Common": (INK, CELL), "Rare": ("#DCDDE4", "#EDE8BB"), "Epic": ("#F5D010", "#F5F2D8"), "Legendary": ("#4BF6E0", "#FDFCF6"),
    "Mythic": ("#BDA4FF", "#FDFCF6"), "Event": ("#9EEA6A", "#FDFCF6"), "Red": ("#FFD2CB", "#FC482F"), "Blue": ("#D5E9FF", "#56A5FF"),
    "Colorless": (QUIET, CELL),
}  # fmt: skip


class Abilities(NamedTuple):
    """What a bee can do, as boxes below each other with a strip above and below each of them."""

    boxes: list[tuple[str, list[str], float]]  # the name, the lines of the text and how high the box is
    high: float


@lru_cache(maxsize=100)
def _abilities(bee: str, wide: float) -> Abilities:
    known, boxes = kinds_of_bees().get(bee), []
    for name, text in known.abilities if known else ():
        lines = [line for part in text.split("\n") for line in lines_of(part, 20, wide - 8, "text")]
        boxes.append((name, lines, 56 + sum(22 if line else 12 for line in lines)))
    if known and not boxes:
        boxes = [("", [], 60)]
    return Abilities(boxes, sum(high for _, _, high in boxes) + 10 * (len(boxes) + 1) if boxes else 0)


@lru_cache(maxsize=4)
def _draw_abilities(bee: str, wide: float, k: float, ratio: float) -> QPixmap:
    """All of them on one picture, because so many letters take too long to draw them again for every step while it scrolls."""
    abilities = _abilities(bee, wide)
    drawn, p = paper(wide * k, abilities.high * k, ratio)
    p.scale(k, k)
    fill_box(p, QRectF(0, 0, wide, abilities.high), STRIP)
    y, middle = 10.0, wide / 2
    for name, lines, high in abilities.boxes:
        fill_box(p, QRectF(0, y, wide, high), PALE)
        if not name:
            write(p, "No Abilities", middle, y + high / 2, 20, QUIET, "text")
        else:
            _draw_ability_name(p, name, middle, y + 28)
        down, bright = y + 50, False
        for line in lines:
            bright = _draw_ability_line(p, line, middle, down, bright)
            down += 22 if line else 12
        y += high + 10
    p.end()
    return drawn


def _draw_ability_name(p: QPainter, name: str, middle: float, y: float) -> None:
    """Between brackets. In front of the ones that only a gifted bee has, there is a star."""
    look = dict(font="text", side="left", edge=INK, thick=4)
    star, name = 22 if name.startswith("Gifted") else 0, f"{name} ]"
    x = middle - (wide_of("[ ", 20, "text") + star + wide_of(name, 20, "text")) / 2
    write(p, "[", x, y, 20, BRIGHT, **look)
    x += wide_of("[ ", 20, "text")
    if star:
        draw_star(p, QPointF(x + 9, y), 10, "#FFAC33")
    write(p, name, x + star, y, 20, BRIGHT, **look)


def _draw_ability_line(p: QPainter, line: str, middle: float, y: float, bright: bool) -> bool:
    """One line of the text. After every * the letters are bright, or normal again. Gives which of those it ends with."""
    x = middle - wide_of(line.replace("*", ""), 20, "text") / 2
    for i, part in enumerate(line.split("*")):
        bright ^= i > 0
        if part:
            write(p, part, x, y, 20, BRIGHT if bright else INK, "text", "left", edge=INK if bright else "", thick=4)
            x += wide_of(part, 20, "text")
    return bright


class BeeCard(Card):
    """A bee like in the list of bees in the game: how rare it is, its gifted hive bonus, its bond and its abilities. Those
    scroll when there is no room for all of them. On the tab Edit is what you can change. The tags hang on its left side."""

    X, WIDE = 236, 465  # where the card itself starts, and how wide it is
    MUTATION = QTransform().translate(125, 140).rotate(-3.5).scale(0.93, 0.93)  # the middle of the top of each tag
    BEEQUIP = QTransform().translate(139, 306).rotate(-4.6).scale(0.93, 0.93)
    LIST, TABS = 361, 45  # where the abilities start, and how high the tabs at the bottom are
    LEAST = 150  # so much of the abilities always shows

    changing = False

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._bar = QScrollBar(Qt.Orientation.Vertical, self)
        self._bar.setStyleSheet(
            f"QScrollBar:vertical {{ background: {FRAME}; border: 0; width: 6px; margin: 0; }}"
            f"QScrollBar::handle:vertical {{ background: {CELL}; border-radius: 3px; min-height: 24px; margin: 0; }}"
        )
        self._bar.valueChanged.connect(lambda _: self.update(self._where))
        self._glide = Glide(self._bar)
        self._where = QRect()  # the abilities, on the screen

    def put(self, values: dict) -> None:
        if values.get("Bee") != self.values.get("Bee"):
            self._glide.stop()
            self._bar.setValue(0)
        super().put(values)

    def _combos(self) -> list[tuple[str, list[str]]]:
        return self.values.get("Combos", [])

    # ---------------------------------------------------------- how big it is

    def _high(self, most: float) -> float:
        """How high the card itself is, without the hive combos below it."""
        whole = _abilities(self.get("Bee"), 443).high
        rest = self.LIST + 10 + self.TABS + 3
        return rest + max(min(whole, self.LEAST), min(whole, most - 1 - rest - self._combos_high()))

    def _combos_high(self) -> float:
        return sum(combo_box(None, 0, 0, *combo)[1] + 10 for combo in self._combos())

    def room(self, most: float = math.inf) -> tuple[float, float]:
        return self.X + self.WIDE + 1, self._high(most) + self._combos_high() + 1

    def fit(self, k: float, x: float, y: float, most: float = math.inf) -> None:
        super().fit(k, x, y, most)
        view, wide = self._list()
        ratio = self._glide.fine = self.devicePixelRatioF()
        on_screen = lambda box: QRectF((self.X + 3 + box.x()) * k, box.y() * k, box.width() * k, box.height() * k)
        self._where = on_screen(QRectF(view.x(), view.y(), wide, view.height())).toAlignedRect()
        more = math.ceil((_abilities(self.get("Bee"), wide).high - view.height()) * k * ratio)  # it goes in pixels of the screen
        self._bar.setVisible(more > 0 and not self.changing)
        self._bar.setRange(0, max(0, more))
        self._bar.setPageStep(round(view.height() * k * ratio))
        self._bar.setSingleStep(round(Glide.NOTCH / 3 * ratio))
        self._bar.setGeometry(on_screen(QRectF(view.right() - 11, view.y(), 11, view.height())).toRect())

    def _list(self) -> tuple[QRectF, float]:
        """Where the abilities show, and how wide they are. When they scroll, there is a bar next to them."""
        whole, high = _abilities(self.get("Bee"), 443).high, self._high(self._most) - self.LIST - 13 - self.TABS
        return QRectF(9, self.LIST, 443, high), 443 if whole <= high else 429

    def wheelEvent(self, event) -> None:
        if not self._bar.isHidden():
            self._glide.turn(event)

    # ---------------------------------------------------------- drawing

    def paintEvent(self, event) -> None:
        if self.changing or not self._where.contains(event.rect()):
            super().paintEvent(event)
            return
        p = QPainter(self)  # it scrolls, so only the abilities are different
        p.fillRect(event.rect(), QColor(BODY))
        p.scale(self._k, self._k)
        p.translate(self.X + 3, 0)
        self._draw_list(p)

    def draw(self, p: QPainter) -> None:
        get, high = self.get, self._high(self._most)
        framed(p, QRectF(self.X, 0, self.WIDE, high), FRAME, BODY)
        p.save()
        p.translate(self.X + 3, 0)
        fill_box(p, QRectF(0, 3, 459, 65), TITLE)
        write(p, f"{get('Bee')} Bee", 200, 36, 39, INK, room=370)
        self.cross(p, 400)
        self._draw_view(p, QRectF(0, 77, 307, 150))
        kind = get("Type").split()  # such as Red Epic, or only Epic
        about = [kind[-1], kind[0] if len(kind) > 1 else "Colorless"] if kind else []
        for i, name in enumerate([*about, f"Level: {get('Level')}"]):
            box = QRectF(317, 77 + (150 + 10) / 3 * i, 135, (150 - 20) / 3)
            colour, behind = KINDS.get(name, (INK, CELL))
            fill_box(p, box, behind)
            write(p, name, box.center().x(), box.center().y(), 23.5, colour, room=121, edge="" if colour in (INK, QUIET) else INK, thick=3)
        for part in (self._draw_changes,) if self.changing else (self._draw_hive_bonus, self._draw_bond, self._draw_list):
            part(p)
        self._draw_tabs(p, high - 3 - self.TABS)
        p.restore()

        if get("Mutation"):
            self._draw_mutation(p, get("Mutation"))
        elif self.changing:
            self._draw_open_tag(p, self.MUTATION, QRectF(-128, -36, 256, 74), "mutation", "+ Mutation")
        if get("Beequip"):
            self._draw_beequip(p, get("Beequip"))
        elif self.changing:
            self._draw_open_tag(p, self.BEEQUIP, QRectF(-108, -24, 216, 74), "beequip", "+ Beequip")
        y = high + 10
        for title, texts in self._combos():
            wide, tall = combo_box(None, 0, 0, title, texts)
            combo_box(p, self.X + (self.WIDE - wide) / 2, y, title, texts)
            y += tall + 10

    def _draw_view(self, p: QPainter, view: QRectF) -> None:
        fill_box(p, view, VIEW)
        p.save()
        p.setClipRect(view, Qt.ClipOperation.IntersectClip)
        model = f"Gifted {self.get('Bee')}" if self.values.get("Gifted") else self.get("Bee")
        put_picture(p, picture("models", model), view.center() + QPointF(-3, -5), 262)
        p.restore()

    def _draw_tabs(self, p: QPainter, y: float) -> None:
        fill_box(p, QRectF(0, y, 459, self.TABS), FRAME)
        for name, words, left, wide, on in (("stats", "Stats", 0, 228, not self.changing), ("change", "Edit", 231, 228, self.changing)):
            box = QRectF(left, y + 3, wide, self.TABS - 3)
            over = self.spot(p, name, box)
            fill_box(p, box, TITLE if on else OLIVE_OVER if over else OLIVE)
            write(p, words, box.center().x(), box.center().y(), 27, INK if on else "white", edge="" if on else "#D03A3620", thick=3)

    def _draw_hive_bonus(self, p: QPainter) -> None:
        """What it gives to the whole hive when it's gifted."""
        known, box = kinds_of_bees().get(self.get("Bee")), QRectF(9, 237, 443, 60)
        fill_box(p, box, CELL)
        lines = lines_of(f"Gifted Hive Bonus: {known.bonus if known else '?'}", 22.5, 404, "title")
        for i, line in enumerate(lines):
            y, star = box.center().y() + 27 * (i - (len(lines) - 1) / 2), 0 if i else 29
            write(p, line, box.center().x() + star / 2, y, 22.5, INK, room=410)
            if star:
                draw_star(p, QPointF(box.center().x() - min(410, wide_of(line, 22.5)) / 2 - 3, y - 1), 12, "#FFAC33")

    def _draw_bond(self, p: QPainter) -> None:
        row = QRectF(9, 307, 443, 44)
        fill_box(p, row, CELL)
        write(p, "Bond:", row.x() + 10, row.center().y(), 23.5, INK, side="left")
        bar = row.adjusted(77, 5, -5, -5)
        framed(p, bar, "#2C4A38", "#674C66", 2)
        fill_box(p, QRectF(bar.x() + 2, bar.y() + 2, (bar.width() - 4) * (self.get("Bond") == "Unlimited" or part_of(self.get("Bond")) or 0), bar.height() - 4), "#EF9BF9")
        text = self.get("Bond") or "\u2013"  # only the macro knows it
        write(p, text, bar.center().x(), bar.center().y(), 26, "white", "bold", room=bar.width() - 16, edge="#E0303540", thick=4)

    def _draw_list(self, p: QPainter) -> None:
        """The abilities, as far as they are scrolled."""
        (view, wide), ratio = self._list(), p.device().devicePixelRatioF()
        if not view.height():
            return
        drawn, corner = _draw_abilities(self.get("Bee"), wide, self._k, ratio), p.transform().map(view.topLeft())
        p.save()
        p.setClipRect(view, Qt.ClipOperation.IntersectClip)
        p.resetTransform()  # it already has the right size, so on whole pixels it stays sharp
        p.drawPixmap(QPointF(round(corner.x() * ratio), round(corner.y() * ratio) - self._bar.value()) / ratio, drawn)
        p.restore()

    def _draw_changes(self, p: QPainter) -> None:
        """The mutation and the beequip are on the tags at the left."""
        level, gifted, is_gifted = QRectF(128, 245, 324, 44), QRectF(128, 297, 324, 44), bool(self.values.get("Gifted"))
        for name, row in (("Level", level), ("Gifted", gifted)):
            write(p, f"{name}:", row.x() - 9, row.center().y(), 26, INK, side="right", room=108)
        self.stepper(p, level, "level", self.get("Level"))
        self.button(p, gifted, "gifted", "Yes" if is_gifted else "No", ("#C58A1D", "#D79B2C") if is_gifted else (OLIVE, OLIVE_OVER), 29)
        self.button(p, QRectF(9, 357, 216, 46), "other", "Another bee")
        self.button(p, QRectF(236, 357, 216, 46), "remove", "Remove bee", (RED, RED_OVER))

    def _draw_open_tag(self, p: QPainter, place: QTransform, box: QRectF, name: str, text: str) -> None:
        """Where a tag can come."""
        p.save()
        p.setTransform(place, True)
        on = self.spot(p, name, box)
        pen = p.pen()
        pen.setColor(QColor("#7C8579" if not on else INK))
        pen.setWidthF(3)
        pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(QColor("#FFF6CC" if on else "#FAF7EA"))
        p.drawRoundedRect(box, 8, 8)
        write(p, text, box.center().x(), box.center().y(), 32, INK if on else "#5E6A60", "code", room=box.width() - 24)
        p.restore()

    def _draw_mutation(self, p: QPainter, mutation: str) -> None:
        p.save()
        p.setTransform(self.MUTATION, True)
        if self.changing:
            self.spot(p, "mutation", QRectF(-131, -38, 262, 148))
        p.fillPath(_hanging(QRectF(-128, 37, 256, 73), 24), QColor("#276339"))
        fill_box(p, QRectF(-131, -38, 262, 76), "#43FF57")
        self._draw_radiation(p, QPointF(-99, 0), 16)
        write(p, "MUTATION", -78, 0, 33, "#101A12", "plain", "left", spacing=5.6)
        lines, words = [""], mutation.split()
        for word in words:  # two lines, like in the game
            if lines[-1] and len(lines[-1]) + len(word) > 13 and len(lines) < 2:
                lines.append("")
            lines[-1] = f"{lines[-1]} {word}".strip()
        for i, text in enumerate(lines):
            y = 73.5 + (i - (len(lines) - 1) / 2) * 36
            write(p, text, 0, y, 36.5, "#43FF57", "code", room=160 if self.changing else 240, edge="#144C1A", thick=3.6)
        if self.changing:
            known = known_mutation(mutation, int(self.values["Level"]))
            for name, sign, x in (("-mutation", "\u2212", -119), ("+mutation", "+", 84)):
                works = changed(mutation, known, 1 if name[0] == "+" else -1) != mutation
                self.small_button(p, QRectF(x, 56, 35, 35), name, sign, ("#3E8A55", "#52A76B"), works)
        p.restore()

    @staticmethod
    def _draw_radiation(p: QPainter, middle: QPointF, r: float) -> None:
        fill_box(p, QRectF(middle.x() - r, middle.y() - r, 2 * r, 2 * r), "#F7931E", r)
        p.setBrush(QColor("white"))
        around = QRectF(middle.x() - r * 0.82, middle.y() - r * 0.82, r * 1.64, r * 1.64)
        for angle in (0, 120, 240):
            p.drawPie(around, angle * 16, 60 * 16)
        p.setBrush(QColor("#F7931E"))
        p.drawEllipse(middle, r * 0.27, r * 0.27)
        p.setBrush(QColor("white"))
        p.drawEllipse(middle, r * 0.15, r * 0.15)

    def _draw_beequip(self, p: QPainter, name: str) -> None:
        p.save()
        p.setTransform(self.BEEQUIP, True)
        self.spot(p, "show", QRectF(-111, -24, 222, 193))
        body = QRectF(-104, 22, 208, 147)
        p.fillPath(_hanging(body, 22), blend(body, "#A07E62", "#50463B", down=True))
        fill_box(p, QRectF(-111, -24, 222, 47), "#DFC185")
        write(p, "Beequip", 0, -1, 41.5, "#1E2A33", "code")
        if not put_picture(p, picture("beequips", name), QPointF(2, 94), 120):
            write(p, name, 0, 94, 26, "white", "bold", room=190)
        p.restore()


def written(bonus: str) -> tuple[str, str, float, float, float]:
    """How the game writes a bonus: its colour, the edge, the size, the middle of the first line and from line to line.

    What helps the bee itself is green, what costs something is red, and a [Hive Bonus] is yellow and a bit smaller.
    """
    for_all = bonus.startswith("[Hive Bonus]")
    if bonus.removeprefix("[Hive Bonus]").strip().startswith(("-", "x0")):
        colours = ("#FFC4BC", "#6E2C26")
    else:
        colours = ("#FFEC89", "#7E7445") if for_all else ("#C5FFCA", "#2D503B")
    return (*colours, 22.0, 18.2, 27.0) if for_all else (*colours, 26.8, 19.5, 33.0)


def draw_caustic(p: QPainter, middle: QPointF, size: float) -> None:
    """For behind something that a beequip only gets with a Caustic Wax."""
    put_picture(p, picture("rewards", "Caustic Wax"), middle, size)


def draw_mark(p: QPainter, middle: QPointF, size: float, worked: bool) -> None:
    """Whether a wax worked: a green check or a red cross."""
    lines = [[(-12, 0), (-2, 12), (12, -12)]] if worked else [[(-9, -8), (9, 12)], [(9, -8), (-9, 12)]]
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(round_pen("#20B60E" if worked else "#E3362A", 7.5 * size / 24))
    for line in lines:
        p.drawPolyline(QPolygonF([middle + QPointF(x, y) * size / 24 for x, y in line]))


def row_about(p: QPainter, box: QRectF, name: str, value: str) -> None:
    """The level, color or limit of a beequip. A color has that color behind it."""
    paint = {"Red": "#FC482F", "Blue": "#3F8EEA"}.get(value) if name == "Color" else None
    fill_box(p, box, paint or "#B4C5D0", 6)
    middle, more = box.center().y(), {"edge": INK, "thick": 3.4} if paint else {}
    write(p, f"{name}:", box.left() + 6, middle, 22.8, INK, side="left")
    write(p, value, box.left() + 82, middle, 23.5 if len(value) < 3 else 20.5, "white" if paint else INK, side="left", room=box.width() - 86, **more)


class Row(NamedTuple):
    """A bonus on the card of a beequip."""

    text: str
    lines: list[str]
    high: float
    known: Bonus | None = None  # what is known about it
    room: float = 0  # for the text
    buttons: str = ""  # to change it: "-", "+" and "x"


class BeequipCard(Card):
    """A beequip. While you change it, there are buttons to change its bonuses and to add the ones that it can have. In the tab
    User it says which bee wears it or where you keep it, instead of the bees that can wear it."""

    WIDTH = 461
    ROW, LETTERS, NEARLY = 39.0, 1.0, 1.0  # how high a bonus is, how big its letters are, and how much smaller those can get to fit on one line
    changing = False

    @property
    def _known(self) -> tuple[Bonus, ...]:
        """Everything that this beequip can have."""
        known = BEEQUIPS.get(self.get("Beequip"))
        return known.bonuses if known else ()

    def _bonuses(self) -> list[Row]:
        known, found = BEEQUIPS.get(self.get("Beequip")), []
        for text in map(str, as_list(self.values.get("Modifiers"))):
            bonus, (_, _, size, _, step), buttons = known and known.bonus(text), written(text), ""
            if self.changing:
                # what every one of this kind has, can't be taken off
                buttons = "x" * (not (bonus and bonus.always)) + "-+" * ("Ability: " not in text or bool(bonus and bonus.one_of))
            room = 370 - 34 * len(buttons)
            lines = lines_of(text, size * self.LETTERS, (room - 34 * bool(bonus and bonus.only_caustic)) / self.NEARLY)
            found.append(Row(text, lines, self.ROW + (step * self.LETTERS if self.changing else 39.0) * (len(lines) - 1), bonus, room, buttons))
        return found

    def _to_add(self) -> list[tuple[int, Row]]:
        """What it can have but doesn't have yet, with the number in the list."""
        if not self.changing:
            return []
        have, found = [row.known for row in self._bonuses()], []
        for i, bonus in enumerate(self._known):
            if bonus not in have:
                room, size = 338 - 30 * bonus.only_caustic, written(bonus.possible)[2] * 0.75
                lines = lines_of(bonus.possible, size, room)
                found.append((i, Row(bonus.possible, lines, 33.0 + 22 * (len(lines) - 1), bonus, room)))
        return found

    def _tops(self) -> dict[str, float]:
        """Where each box starts. A box without anything to show isn't there."""
        tops, y = {}, 92.0
        tops["about"], y = y, y + (240 if self.values.get("BeequipTag") else 192) + 24
        if self.values.get("WornBy") or self.values.get("KeptIn"):
            tops["where"], y = y, y + 64 + 24
        elif self.values.get("OnlyFor"):
            tops["only"], y = y, y + 64 + 48.6 * ((len(self.values["OnlyFor"]) - 1) // 6) + 24
        elif self.values.get("Needs"):
            tops["needs"], y = y, y + 58 + 24
        if self.values.get("Modifiers"):
            tops["bonuses"], y = y, y + 21 + sum(row.high + 6.4 for row in self._bonuses()) + 24
        if to_add := self._to_add():
            tops["add"], y = y, y + 58 + sum(row.high + 4 for _, row in to_add) + 24
        if "Waxes" in self.values:
            tops["waxes"], y = y, y + 145 + 24
        if self.changing:
            tops["buttons"], y = y - 4, y + 46 + 20
        elif self.values.get("Sell"):
            tops["sell"], y = y - 2, y + 60 + 20
        tops["end"] = y
        return tops

    def room(self, most: float = math.inf) -> tuple[float, float]:
        return self.WIDTH, self._tops()["end"]

    def draw(self, p: QPainter) -> None:
        get, tops = self.get, self._tops()
        draw_menu(p, self.WIDTH, tops["end"], get("Beequip"))
        self.cross(p, 400)
        self._draw_about(p, tops["about"])
        if "where" in tops:
            self._draw_where(p, tops["where"])
        if "only" in tops:
            self._draw_only_for(p, tops["only"])
        if "needs" in tops:
            fill_box(p, QRectF(20, tops["needs"], 421, 58), "#8F9DA5", 18)
            write(p, f"\u2022 {get('Needs')}", 35, tops["needs"] + 29, 22.2, INK, side="left", room=390)
        if "bonuses" in tops:
            self._draw_bonuses(p, tops["bonuses"])
        if "add" in tops:
            self._draw_to_add(p, tops["add"])
        if "waxes" in tops:
            self._draw_waxes(p, tops["waxes"])
        if "sell" in tops:
            self.deep_button(p, QRectF(20, tops["sell"], 421, 60), "sell", get("Sell"), 28)
        if "buttons" in tops:
            self.button(p, QRectF(20, tops["buttons"], 206, 46), "beequip", "Another beequip", ("#6F7F8A", "#80919C"))
            self.button(p, QRectF(235, tops["buttons"], 206, 46), "off", "Take it off", (RED, RED_OVER))

    def _draw_about(self, p: QPainter, y: float) -> None:
        get = self.get
        fill_box(p, QRectF(20, y, 421, 240 if get("BeequipTag") else 192), BOX, 18)
        view = QRectF(33, y + 13, 210, 167)
        fill_box(p, view, blend(view, *BEHIND, down=True), 10)
        put_picture(p, picture("beequips", get("Beequip")), view.center(), 146)
        for i, (name, value) in enumerate((("Level", get("BeequipLevel")), ("Color", get("BeequipColor")), ("Limit", get("BeequipLimit")))):
            row_about(p, QRectF(260, y + 15 + 43.4 * i, 166, 34), name, value)
        middle = y + 32 + 43.4 * 3
        fill_box(p, QRectF(260, middle - 17, 166, 34), "#B4C5D0", 6)
        write(p, "Potential:", 266, middle, 20.5, INK, side="left", room=85)
        stars = int((re.match(r"\d", get("Potential")) or ["0"])[0])
        for i in range(5 if get("Potential") else 0):
            box = QRectF(360.5 + 12.9 * i, middle - 17, 12.9, 34)
            over = self.changing and self.spot(p, f"stars:{i + 1}", box)
            draw_star(p, QPointF(367 + 12.9 * i, middle + 2), 7.4 if over else 6.6, INK, i < stars)
        if get("BeequipTag"):
            draw_tag(p, QPointF(32, y + 190), get("BeequipTag"))

    def _draw_where(self, p: QPainter, y: float) -> None:
        bee = self.get("WornBy")
        fill_box(p, QRectF(20, y, 421, 64), "#8F9DA5", 18)
        if not bee:
            write(p, f"In your {self.get('KeptIn')}", 35, y + 32, 22.2, INK, side="left", room=391)
            return
        write(p, "Worn by:", 35, y + 32, 22.2, INK, side="left")
        put_picture(p, picture("faces", bee), QPointF(159.5, y + 32), 39)
        write(p, f"{bee} Bee", 190, y + 32, 22.2, INK, side="left", room=236)

    def _draw_only_for(self, p: QPainter, y: float) -> None:
        bees = self.values["OnlyFor"]
        fill_box(p, QRectF(20, y, 421, 64 + 48.6 * ((len(bees) - 1) // 6)), "#8F9DA5", 18)
        write(p, "Only For:", 35, y + 32, 22.2, INK, side="left")
        for i, bee in enumerate(bees):
            x, down = 140 + 48.6 * (i % 6), y + 12.5 + 48.6 * (i // 6)
            if not put_picture(p, picture("faces", bee), QPointF(x + 19.5, down + 19.5), 39):
                fill_box(p, QRectF(x, down, 39, 39), "#B4C5D0", 3)
                write(p, bee, x + 19.5, down + 19.5, 18, INK, room=36)

    def _draw_bonuses(self, p: QPainter, y: float) -> None:
        rows = self._bonuses()
        fill_box(p, QRectF(20, y, 421, 21 + sum(row.high + 6.4 for row in rows)), BOX, 18)
        top = y + 14
        for i, row in enumerate(rows):
            stripe = QRectF(35, top, 391, row.high)
            if i:
                fill_box(p, QRectF(42, top - 8, 377, 10), "#96A5AD")
            on = self.changing and "Ability: " not in row.text and self.spot(p, f"type:bonus:{i}", stripe)
            fill_box(p, stripe, "#A5B4BC" if on else "#96A5AD", 7)
            colour, edge, size, first, step = written(row.text)
            size, first, step = size * self.LETTERS, first * self.ROW / 39, step * self.LETTERS
            for j, text in enumerate(row.lines):
                write(p, text, 47, top + first + step * j, size, colour, "bold", "left", room=row.room, edge=edge, thick=3.2)
            if row.known and row.known.only_caustic:
                middle = QPointF(47 + min(row.room, wide_of(row.lines[-1], size, "bold")) + 20, top + first + step * (len(row.lines) - 1))
                draw_caustic(p, middle, 27)
            for button, x in zip(reversed(row.buttons), (390, 356, 322)):
                box = QRectF(x, stripe.center().y() - 15, 31, 30)
                if button == "x":
                    self.small_button(p, box, f"drop:{i}", "\u00d7", (RED, RED_OVER))
                else:
                    works = changed(row.text, row.known, 1 if button == "+" else -1) != row.text
                    self.small_button(p, box, f"{button}bonus:{i}", button.replace("-", "\u2212"), ("#6F7F8A", "#80919C"), works)
            top += row.high + 6.4

    def _draw_to_add(self, p: QPainter, y: float) -> None:
        """In the same way as in Collectables > Beequips."""
        rows = self._to_add()
        fill_box(p, QRectF(20, y, 421, 58 + sum(row.high + 4 for _, row in rows)), BOX, 18)
        write(p, "Click a bonus to add it:", 42, y + 26, 21, INK, side="left")
        top = y + 48
        for i, row in rows:
            stripe = QRectF(35, top, 391, row.high)
            on, (colour, edge, size, _, _), middle = self.spot(p, f"add:{i}", stripe), written(row.text), stripe.center().y()
            fill_box(p, stripe, "#A5B4BC" if on else "#96A5AD", 7)
            for j, text in enumerate(row.lines):
                write(p, text, 47, middle + 22 * (j - (len(row.lines) - 1) / 2), size * 0.75, colour, "bold", "left", room=row.room, edge=edge, thick=3)
            if row.known.only_caustic:
                draw_caustic(p, QPointF(375, middle), 25)
            write(p, "+", 405.5, middle, 25, "white" if on else "#E4EBEF", "bold")
            top += row.high + 4

    def _draw_waxes(self, p: QPainter, y: float) -> None:
        fill_box(p, QRectF(20, y, 421, 145), BOX, 18)
        write(p, f"Waxes Used: {self.get('Waxes')}", 42, y + 26, 22.2, INK, side="left", room=380)
        waxes = [str(wax).split(", ") for wax in as_list(self.values.get("WaxKinds"), "\n")]
        for i, x in enumerate((36, 117, 198, 276, 354)):
            slot = QRectF(x, y + 57, 69, 73)
            fill_box(p, slot, blend(slot, *BEHIND, down=True), 12)
            if i < len(waxes):
                put_picture(p, picture("rewards", waxes[i][0]), QPointF(x + 32, y + 57 + 35.5), 60)
                draw_mark(p, slot.topLeft() + QPointF(55, 51), 24, len(waxes[i]) == 1)
