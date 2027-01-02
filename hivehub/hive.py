"""Shows the hive like it is in the game: 5 columns of 10 cells, where the 2nd and 4th column sit half a cell higher."""
from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from typing import NamedTuple

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from .comb import next_to
from .draw import as_list, combo_box, label, picture, put_picture, round_pen, write
from .facts import RARITIES, as_possible, mutation_colour, only_real, rarity, without_gaps
from .theme import GOLD

log = logging.getLogger(__name__)
COLUMNS, ROWS = 5, 10

# Sizes of a cell, measured on a real hive. Everything is a part of the height of a cell.
PITCH = 1.037  # from one column to the next
POINT = 0.376  # how far the left and right point stick out
EDGE = 0.068  # thickness of the wooden edge
BACK = 0.92  # how big the back of a cell looks, because it is further away
BACK_SHIFT = 0.048  # you look from the middle, so in the outer cells the back shifts towards the middle
FACE, FACE_SHIFT = 0.79, 0.0227  # how big the face is, and how far it shifts up or down
SHAPE = (PITCH * COLUMNS + POINT) / (ROWS + 0.5)  # width of the whole hive, for a height of 1

# The sides of a cell, from the top edge clockwise. They light up when the bee is gifted.
WOOD = ("#8A5C0C", "#A87010", "#D79A14", "#E9AE1C", "#D79A14", "#A87010")
LIGHT = ("#FFE600", "#FFF000", "#FFF94A", "#FFFF66", "#FFF94A", "#FFF000")
EMPTY = "#6E4A12"  # the back of a cell without a bee

# The line around a hive combo: dark, light and dark again. It lies inside the cells.
LINE_AT = 0.047
BANDS = ((0, 0.04), (0.04, 0.11), (0.11, 0.15))
COMBO_COLOUR = "#FFFA62"


@dataclass(frozen=True)
class Combo:
    """Bees that belong together, because of a hive combo."""

    title: str
    texts: tuple[str, ...]  # what it does
    colour: str
    cells: frozenset[tuple[int, int]]


class Contents(NamedTuple):
    """Everything that is in a hive."""

    cells: dict[tuple[int, int], dict]  # the bees
    locked: set[tuple[int, int]]  # the slots that you don't have in the game yet

    def bees(self) -> list[dict]:
        """All of it in one list, to save it."""
        bees = [bee | {"Column": c + 1, "Row": r + 1} for (c, r), bee in self.cells.items()]
        return bees + [{"Column": c + 1, "Row": r + 1, "Locked": "yes"} for c, r in sorted(self.locked)]

    def text(self) -> str:
        return json.dumps(self.bees(), ensure_ascii=False)

    @classmethod
    def read(cls, text: str | None) -> Contents:
        try:
            return cls.of(json.loads(text or "[]"))
        except ValueError:
            log.exception("A saved hive couldn't be read")
            return NOTHING

    @classmethod
    def of(cls, bees: list[dict]) -> Contents:
        cells, locked = {}, set()
        try:
            for bee in bees:
                if Hive.takes(bee) and bee.get("Locked"):
                    locked.add((bee["Column"] - 1, bee["Row"] - 1))
                elif Hive.takes(bee):
                    cells[bee["Column"] - 1, bee["Row"] - 1] = as_possible(without_gaps(only_real(bee), {}))
        except (ValueError, TypeError, KeyError, AttributeError):
            log.exception("A saved hive couldn't be read")
        return cls(cells, locked)


NOTHING = Contents({}, set())


class Hive(QWidget):
    """Every cell has a dictionary with everything about its bee. Cells without a bee are not in `cells`."""

    picked = Signal(object)  # the cell that you clicked, as (column, row). A click next to the hive does nothing, so what is open stays open
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.cells: dict[tuple[int, int], dict] = {}
        self.locked: set[tuple[int, int]] = set()  # the slots that you don't have in the game yet
        self.combos: list[Combo] = []
        self.selected: tuple[int, int] | None = None
        self._pointed: tuple[int, int] | None = None  # the cell under the mouse
        self._layer: QPixmap | None = None  # all cells, because painting them again and again takes too long
        self._old: set[tuple[int, int]] = set()  # the cells that changed since then
        self._lines: dict[Combo, list[tuple[QPolygonF, QColor]]] = {}
        self.fillable = True  # whether you can put bees in the empty cells. Not while the macro does that
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMinimumSize(120, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    # ---------------------------------------------------------- what is in it

    @staticmethod
    def takes(values: dict) -> bool:
        """Whether this row of data is a cell of the hive."""
        column, row = values.get("Column"), values.get("Row")
        return isinstance(column, int) and isinstance(row, int) and 0 < column <= COLUMNS and 0 < row <= ROWS

    @property
    def contents(self) -> Contents:
        return Contents(self.cells, self.locked)

    def show_all(self, contents: Contents) -> None:
        self.fill(contents.cells, locked=contents.locked)

    def put(self, values: dict) -> None:
        """Add a bee that the macro read, or more about a bee that is already there."""
        cell = values["Column"] - 1, values["Row"] - 1
        if values.get("Locked"):
            self.fill({k: v for k, v in self.cells.items() if k != cell}, {cell}, self.locked | {cell})
            return
        self.change(cell, **without_gaps(only_real(values), self.cells.get(cell, {})))

    def change(self, cell: tuple[int, int], **values) -> None:
        self.fill({**self.cells, cell: self.cells.get(cell, {}) | values}, {cell})

    def remove(self, cell: tuple[int, int]) -> None:
        self.fill({k: v for k, v in self.without_combos(cell).items() if k != cell}, {cell})

    def fill(self, cells: dict[tuple[int, int], dict], different: set | None = None, locked: set | None = None) -> None:
        """Show other bees. `different` are the cells that changed, or None for all of them."""
        if locked is None:
            locked = self.locked if different is not None else set()
        locked = locked - cells.keys()
        for cell in locked ^ self.locked:  # their edges are also the edges of the cells next to them
            self._old |= {(c, r) for c, r in (cell, *next_to(*cell)) if 0 <= c < COLUMNS and 0 <= r < ROWS}
        self.cells, self.locked = cells, locked
        self._old |= {(c, r) for c in range(COLUMNS) for r in range(ROWS)} if different is None else different
        self.combos = self._find_combos()
        self._lines.clear()
        self.changed.emit()
        self.update()

    def without_combos(self, cell: tuple[int, int]) -> dict[tuple[int, int], dict]:
        """All bees, without the combos that this one is a part of. Another bee in its place ends those."""
        cells = dict(self.cells)
        for combo in self.combos:
            for one in combo.cells if cell in combo.cells else ():
                cells[one] = cells[one] | {"Combo": [title for title in as_list(cells[one].get("Combo")) if title != combo.title]}
        return cells

    def select(self, cell: tuple[int, int] | None) -> None:
        self.selected = cell
        self.update()

    def _find_combos(self) -> list[Combo]:
        """The bees with the same combo that touch each other."""
        found = []
        with_combo = {(cell, title) for cell, values in self.cells.items() for title in as_list(values.get("Combo"))}
        while with_combo:
            start, title = min(with_combo)
            group, check = {start}, [start]
            while check:
                for cell in next_to(*check.pop()):
                    if (cell, title) in with_combo and cell not in group:
                        group.add(cell)
                        check.append(cell)
            with_combo -= {(cell, title) for cell in group}
            known = [self.cells[cell] for cell in sorted(group)]
            texts = next((as_list(v["ComboText"], "\n") for v in known if v.get("ComboText")), [])
            seen = [c for c in (QColor(str(v.get("ComboColor", ""))) for v in known) if c.isValid()]
            colour = max(seen, key=lambda c: c.red() + c.green() + c.blue()).name() if seen else COMBO_COLOUR
            found.append(Combo(title, tuple(texts), colour, frozenset(group)))
        return found

    # ---------------------------------------------------------- places

    def _height(self) -> float:
        """The height of one cell. Everything else follows from it."""
        return min((self.height() - 4) / (ROWS + 0.5), (self.width() - 4) / (PITCH * COLUMNS + POINT))

    def middle(self) -> QPointF:
        return QPointF(self.width() / 2, self.height() / 2)

    def _centre(self, column: int, row: int) -> QPointF:
        h = self._height()
        half = (ROWS + 0.5) / 2
        return self.middle() + QPointF((column - 2) * PITCH * h, (row + (0.5 if column % 2 else 1) - half) * h)

    def _corners(self, column: int, row: int, inset: float = 0) -> list[QPointF]:
        """The corners from the top left one, clockwise. `inset` is a part of the height."""
        h, c = self._height(), self._centre(column, row)
        wide, tall = (PITCH + POINT) / 2, 0.5
        a, b, t = (wide - inset * 1.25) * h, (wide - POINT - inset * 0.63) * h, (tall - inset) * h
        return [c + QPointF(x, y) for x, y in ((-b, -t), (b, -t), (a, 0), (b, t), (-b, t), (-a, 0))]

    def cell_at(self, place: QPointF) -> tuple[int, int] | None:
        for column in range(COLUMNS):
            for row in range(ROWS):
                if QPolygonF(self._corners(column, row)).containsPoint(place, Qt.FillRule.OddEvenFill):
                    return column, row
        return None

    # ---------------------------------------------------------- drawing

    def paintEvent(self, _) -> None:
        self._paint_layer()
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(0, 0, self._layer)
        h = self._height()
        for combo in self.combos:
            for shape, colour in self._line(combo):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(colour)
                p.drawPolygon(shape)
        if self.selected:
            for colour, width in (("#2C2412", 0.085), ("white", 0.05)):
                p.setPen(round_pen(colour, h * width))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPolygon(self._corners(*self.selected, 0.02))
        for (column, row), values in self.cells.items():
            self._draw_front(p, column, row, values)
        if self.fillable:  # you can put a bee in every empty cell
            for cell in {(c, r) for c in range(COLUMNS) for r in range(ROWS)} - self.cells.keys():
                place, on = self._centre(*cell), cell == self._pointed
                if cell in self.locked and not on:
                    continue
                write(p, "+", place.x(), place.y() - h * 0.02, h * (0.6 if on else 0.4), "#FFF3C4" if on else "#A98141", "bold")
        self._draw_combo_texts(p)

    def _paint_layer(self) -> None:
        size = self.size() * self.devicePixelRatioF()
        if self._layer is None or self._layer.size() != size:
            self._layer = QPixmap(size)
            self._layer.setDevicePixelRatio(self.devicePixelRatioF())
            self._layer.fill(Qt.GlobalColor.transparent)
            self._old = {(c, r) for c in range(COLUMNS) for r in range(ROWS)}
            self._lines.clear()
        if self._old:
            p = QPainter(self._layer)
            p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            for cell in sorted(self._old, key=lambda cell: (cell not in self.locked, cell)):  # the locked ones first
                self._draw_cell(p, *cell, self.cells.get(cell, {}))
            p.end()
            self._old = set()

    def _draw_cell(self, p: QPainter, column: int, row: int, values: dict) -> None:
        h, name, gifted = self._height(), str(values.get("Bee", "")), bool(values.get("Gifted"))
        if (column, row) in self.locked:  # in the game there is only the board there
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("black"))
            p.drawPolygon(self._corners(column, row, -0.015))
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setPen(QPen(QColor("#83B8BC"), max(1, h * 0.02), Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolygon(self._corners(column, row, 0.05))
            return
        p.setPen(QPen(QColor("#C9800A"), max(1, h * 0.012)))
        p.setBrush(QColor(GOLD))
        p.drawPolygon(self._corners(column, row))

        opening = self._corners(column, row, EDGE)
        centre = self._centre(column, row)
        deep = centre + (self.middle() - QPointF(0, h * 0.55) - centre) * BACK_SHIFT
        back = [deep + (c - centre) * BACK for c in opening]
        inside = QPainterPath()
        inside.addPolygon(QPolygonF([*opening, opening[0]]))
        p.save()
        p.setClipPath(inside)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(6):
            p.setBrush(QColor((LIGHT if gifted else WOOD)[i]))
            p.drawPolygon([opening[i], opening[(i + 1) % 6], back[(i + 1) % 6], back[i]])
        colour = QColor(RARITIES.get(rarity(name), "#EFE3C8") if name else EMPTY)
        if gifted:  # the light of a gifted bee also shines on the back
            colour = QColor(*(round(v + (255 - v) * 0.22) for v in (colour.red(), colour.green(), colour.blue())))
        p.setBrush(colour)
        p.drawPolygon(back)
        if gifted:
            for width, strength in ((0.22, 40), (0.14, 60), (0.07, 110)):
                p.setPen(round_pen(QColor(255, 246, 0, strength), h * width))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPolygon(back)
        place = centre + QPointF(0, (self.middle().y() - centre.y() - h * 1.34) * FACE_SHIFT)
        if name and not put_picture(p, picture("bees", name), place, h * FACE):
            write(p, name, place.x(), place.y(), h * 0.2, "white", "bold", room=h, edge="#D22C2412", thick=h * 0.03)
        p.restore()

    def _draw_front(self, p: QPainter, column: int, row: int, values: dict) -> None:
        """The level and the beequip, which hang in front of the cell."""
        h, centre = self._height(), self._centre(column, row)
        wearing = str(values.get("Beequip", ""))
        if wearing:
            place = centre + QPointF(h * 0.33, h * 0.24)
            if not put_picture(p, picture("beequips", wearing), place, h * 0.52):
                write(p, wearing, place.x(), place.y(), h * 0.17, "white", "bold", room=h, edge="#D22C2412", thick=h * 0.03)
        if values.get("Level"):
            colour = mutation_colour(str(values.get("Mutation", "")))
            drawn = label(str(values["Level"]), round(h * 0.36, 1), colour, self.devicePixelRatioF())
            half = drawn.deviceIndependentSize() / 2
            p.drawPixmap(centre + QPointF(-h * 0.45 - half.width(), h * 0.01 - half.height()), drawn)

    # ---------------------------------------------------------- hive combos

    def _around(self, cells: frozenset[tuple[int, int]]) -> list[list[QPointF]]:
        """The corners of the shape that some cells make together, clockwise. A ring of cells also has an inner side.

        Every cell gives the edges where no other one is next to it. Where there is one, a straight passage goes to it, and
        that is a bit wider than the edge. So the line leaves the edge before it, and goes on at the edge after it.
        """

        def passage(cell: tuple[int, int], edge: int, side: int) -> tuple[QPointF, QPointF]:
            """The left (-1) or right (1) side of the passage to the next bee: a point on it, and where it goes."""
            a, b = self._centre(*cell), self._centre(*next_to(*cell)[edge])
            along = (b - a) / math.hypot(b.x() - a.x(), b.y() - a.y())
            return a + QPointF(-along.y(), along.x()) * side * self._height() * (0.3375 if edge in (0, 3) else 0.325), along

        joined = {(cell, edge) for cell in cells for edge, other in enumerate(next_to(*cell)) if other in cells}
        left, loops = {(cell, edge) for cell in cells for edge in range(6)} - joined, []
        while left:
            (cell, edge), points = min(left), []
            while (cell, edge) in left:
                left.remove((cell, edge))
                corners = self._corners(*cell, LINE_AT)
                start, end, after = corners[edge], corners[(edge + 1) % 6], (edge + 1) % 6
                before = (cell, (edge - 1) % 6) in joined
                points.append(_crossing(start, end - start, *passage(cell, (edge - 1) % 6, 1)) if before else start)
                if (cell, after) in joined:
                    points.append(_crossing(start, end - start, *passage(cell, after, -1)))
                    cell, edge = next_to(*cell)[after], (edge + 5) % 6
                else:
                    edge = after
            loops.append(points)
        return loops

    def _line(self, combo: Combo) -> list[tuple[QPolygonF, QColor]]:
        """The line around the bees of a combo, in pieces. It catches the light, so every side has its own colour."""
        if combo in self._lines:
            return self._lines[combo]
        h = self._height()
        light = QColor(combo.colour)
        dim = _tinted(light, 0.92, 0.75, 0.84)
        dark = _tinted(light, 0.34, 0.31, 0.42)
        pieces = []
        for points in self._around(combo.cells):
            inwards = [QPointF(-(b - a).y(), (b - a).x()) / math.hypot((b - a).x(), (b - a).y()) for a, b in zip(points, points[1:] + points[:1])]
            # every corner moves inwards along the line in the middle of its two sides
            turn = [(m + n) / (1 + QPointF.dotProduct(m, n)) for m, n in zip(inwards[-1:] + inwards[:-1], inwards)]
            for number, (start, end) in enumerate(BANDS):
                outer = [q + t * start * h for q, t in zip(points, turn)]
                inner = [q + t * end * h for q, t in zip(points, turn)]
                for i in range(len(points)):
                    j = (i + 1) % len(points)
                    lit = (0.55 * inwards[i].x() - 0.83 * inwards[i].y() + 1) / 2  # 1 at the bottom left, 0 at the top right
                    colour = dark if number != 1 else _between(dim, light, lit)
                    pieces.append((QPolygonF([outer[i], outer[j], inner[j], inner[i]]), colour))
        self._lines[combo] = pieces
        return pieces

    def _draw_combo_texts(self, p: QPainter) -> None:
        """What the combos of the bee under the mouse do, below the group or above it."""
        combos = [c for c in self.combos if self._pointed in c.cells]
        if not combos:
            return
        k = min(1 / 1.5, (self.width() - 12) / 460)
        boxes = [combo_box(None, 0, 0, c.title, c.texts) for c in combos]
        high = sum(tall + 8 for _, tall in boxes) * k
        corners = [corner for c in combos for cell in c.cells for corner in self._corners(*cell)]
        top, bottom = min(c.y() for c in corners), max(c.y() for c in corners)
        y = bottom + 4 if bottom + 4 + high < self.height() else max(4, top - high)
        middle = sum(c.x() for c in corners) / len(corners)
        for combo, (wide, tall) in zip(combos, boxes):
            x = min(max(6, middle - wide * k / 2), self.width() - wide * k - 6)
            p.save()
            p.translate(x, y)
            p.scale(k, k)
            combo_box(p, 0, 0, combo.title, combo.texts)
            p.restore()
            y += (tall + 8) * k

    # ---------------------------------------------------------- the mouse

    def mouseMoveEvent(self, event) -> None:
        self._point_at(self.cell_at(event.position()))

    def leaveEvent(self, _) -> None:
        self._point_at(None)

    def _point_at(self, cell: tuple[int, int] | None) -> None:
        if cell != self._pointed:
            self._pointed = cell
            self.setCursor(Qt.CursorShape.PointingHandCursor if cell in self.cells or cell and self.fillable else Qt.CursorShape.ArrowCursor)
            self.update()

    def mousePressEvent(self, event) -> None:
        cell = self.cell_at(event.position())
        if event.button() == Qt.MouseButton.LeftButton and cell and (self.fillable or cell in self.cells):
            self.picked.emit(cell)


def _tinted(colour: QColor, red: float, green: float, blue: float) -> QColor:
    return QColor(*(min(255, round(v * k)) for v, k in zip(colour.getRgb(), (red, green, blue))))


def _between(a: QColor, b: QColor, part: float) -> QColor:
    return QColor(*(round(x + (y - x) * part) for x, y in zip(a.getRgb(), b.getRgb())))


def _crossing(a: QPointF, along: QPointF, b: QPointF, other: QPointF) -> QPointF:
    """Where two lines meet. Of both there is a point, and the way that they go."""
    return a + along * (((b - a).x() * other.y() - (b - a).y() * other.x()) / (along.x() * other.y() - along.y() * other.x()))
