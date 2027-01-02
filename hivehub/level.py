"""The level of the hive, and how much honey a higher one costs. That is at the bottom right of the tab Hive.

The level of a hive is the average of all its bees. A bee goes a level up when it has enough bond, it gets bond from treats, and those cost
honey. How much of all that comes from https://bee-swarm-simulator.fandom.com/wiki/Bond.
"""
from __future__ import annotations

import math
import re
from typing import TYPE_CHECKING, Iterable, NamedTuple

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainter

from . import theme
from .cards import Card
from .draw import as_list, write
from .facts import BOND, HIGHEST, have_and_need, kinds_of_bees
from .honey_tab import short
from .widgets import LINE, frame, wide_of

if TYPE_CHECKING:
    from .mine import Mine

COSTS, GIVES = 10_000, 10  # the honey for one treat, and the bond that a bee gets from it


class Levels(NamedTuple):
    """What a hive is now, and what it takes to get it higher."""

    now: float  # with two decimals
    percent: float  # how much of its bond a bee gets from a treat: Bond From Treats, in the Character Stats
    treats: dict[int, int]  # for every whole level above it, until the highest one that there is


# ---------------------------------------------------------- how much bond a treat gives


def _adds(texts: Iterable[object]) -> float:
    """What these lines add to Bond From Treats, in percents."""
    return sum(float(found[1]) for text in texts if (found := re.search(r"\+(\d+(?:\.\d+)?)% Bond From Treats", str(text))))


def _from_bees(cells: dict[tuple[int, int], dict]) -> float:
    """Of a gifted bee with that as its hive bonus, which only counts once, and of what the bees wear."""
    known, gifted = kinds_of_bees(), {bee.get("Bee") for bee in cells.values() if bee.get("Gifted")}
    return _adds([known[name].bonus for name in gifted if name in known] + [text for bee in cells.values() for text in as_list(bee.get("Modifiers"))])


def bond_from_treats(cells: dict[tuple[int, int], dict], mine: Mine) -> float:
    """For these bees, together with what you wear. Your Character Stats say what it was with your own bees. When that is more than what is known
    here, there is something else that adds to it, and that counts too."""
    worn = _adds(text for item in mine.gear.items or () for text in item.gives)
    said = _adds(f"+{stat.value} {stat.name}" for stat in mine.gear.stats or ())  # 0 when it never saw that
    return 100 + _from_bees(cells) + max(worn, said - 100 - _from_bees(mine.hive.cells))


# ---------------------------------------------------------- what a higher level costs


def _needs(bee: dict) -> list[int]:
    """How much bond this bee needs for its next level, for the one after that, and so on. What it has for the next one counts, but not when that
    is from another level, because you changed it."""
    needs, found = list(BOND[int(bee["Level"]) - 1 :]), have_and_need(str(bee.get("Bond", "")))
    if needs and found and found[1] == needs[0]:
        needs[0] = max(0, needs[0] - found[0])
    return needs


def levels_of(cells: dict[tuple[int, int], dict], mine: Mine) -> Levels | None:
    """What every higher level of this hive takes, or None without any bees. The next level of a bee always needs more bond than the one before
    it. So the cheapest way is to give every treat to the bee that needs the least."""
    bees = [bee for bee in cells.values() if bee.get("Level")]
    if not bees:
        return None
    total, percent = sum(int(bee["Level"]) for bee in bees), bond_from_treats(cells, mine)
    steps = sorted((need, i) for i, bee in enumerate(bees) for need in _needs(bee))
    bond, done, treats = [0] * len(bees), 0, {}
    for goal in range(total // len(bees) + 1, HIGHEST + 1):
        for need, i in steps[done : goal * len(bees) - total]:
            bond[i] += need
        done = goal * len(bees) - total
        treats[goal] = sum(math.ceil(one * 100 / (GIVES * percent)) for one in bond)  # a bee can't get half a treat
    return Levels(round(total / len(bees), 2), percent, treats)


# ---------------------------------------------------------- how it looks


class HiveLevel(Card):
    """Shows that against the right side of its place, as high as the buttons at the top. It starts with the next level of the hive, and with
    the + you see what a higher one costs."""

    HIGH = 44
    TITLE, BIG, SMALL = 15, 18, 14  # the letters
    WIDEST = "88.8Qa treats with 100% bond"  # it has room for this, so that nothing moves when you choose another level

    def __init__(self) -> None:
        super().__init__(None)
        self.levels: Levels | None = None
        self._chosen = 0  # the level that you chose
        self.clicked.connect(self._on_click)
        self.typed.connect(lambda _, text: text.isdigit() and self._choose(int(text)))

    def put(self, levels: Levels | None) -> None:
        """Without any bees there is nothing to see, and after that it starts with the next level again."""
        if not levels:
            self.stop_asking(False)
            self._chosen = 0
        self.levels = levels
        self.setVisible(levels is not None)
        self._tell()

    @property
    def goal(self) -> int:
        """The level that it shows the price of: the one that you chose when the hive is lower than that, or else the next one. It's 0 when there
        isn't any."""
        goals = self.levels.treats
        return self._chosen if self._chosen in goals else min(goals, default=0)

    def _choose(self, goal: int) -> None:
        self._chosen = min(goal, HIGHEST)
        self._tell()

    def _on_click(self, part: str) -> None:
        if part.startswith("type:"):
            self.ask(part, str(self.goal), 18)
        else:
            self._choose(self.goal + (1 if part[0] == "+" else -1))

    def _words(self) -> tuple[str, ...]:
        """The lines next to the level of the hive."""
        goal = self.goal
        if not goal:
            return ("The highest level there is",)
        treats = self.levels.treats[goal]
        return f"{short(treats * COSTS)} honey to level", f"{short(treats)} treat{'s' * (treats != 1)} with {self.levels.percent:g}% bond"

    def _tell(self) -> None:
        if self.levels:
            big, *small = self._words()
            self.setAccessibleName(", ".join((f"Hive level {self.levels.now:g}", f"{big} {self.goal or ''}".strip(), *small)))
        self.update()

    def draw(self, p: QPainter) -> None:
        goal, (big, *small), title = self.goal, self._words(), round(wide_of("Hive level", self.TITLE)) + 32
        words = round(wide_of(self.WIDEST, self.SMALL)) + 116 if goal else round(wide_of(big, self.BIG)) + 16
        middle, right = self.HIGH / 2, self.width()
        left = right - words - 48
        frame(p, QRectF(left - title, 0, title + LINE, self.HIGH), theme.YELLOW)
        write(p, "Hive level", left - title / 2, 13.5, self.TITLE, theme.INK)
        write(p, f"{self.levels.now:g}", left - title / 2, 30, self.BIG, theme.INK)
        frame(p, QRectF(left, 0, right - left, self.HIGH), theme.CARD)
        theme.draw_logo(p, QPointF(left + 25, middle), 28)
        write(p, big, left + 48, 14 if small else middle + 1, self.BIG, theme.INK, side="left")
        for text in small:
            write(p, text, left + 48, 31, self.SMALL, theme.SOFT, side="left")
        if goal:
            goals = self.levels.treats
            p.scale(1 / 1.5, 1 / 1.5)  # as big as on the cards
            box = QRectF((right - 100) * 1.5, (middle - 15) * 1.5, 92 * 1.5, 30 * 1.5)
            self.stepper(p, box, "goal", str(goal), works="-" * (goal > min(goals)) + "+" * (goal < max(goals)))
