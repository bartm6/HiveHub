"""What you wear, your vouchers, the buffs that stay, your badges and your stats: what Inspect hive found about your character the last
time. The tab Equipment shows it (equipment.py).

It's saved, and kept in your account, in the same way as the macro gives it: lists with only texts and numbers in them.
"""
from __future__ import annotations

from typing import NamedTuple

from .facts import BadgeInfo, gear_names

RANKS = "Junior", "Cadet", "Hotshot", "Ace", "Master", "Grandmaster"  # of a badge
MOST = 250  # so many there are at most of anything, for when it comes from somewhere else


class Item(NamedTuple):
    """Something that you wear, or a voucher."""

    name: str
    gives: tuple[str, ...]  # every line that the game says about it


class Badge(NamedTuple):
    """Only the name and your rank come from your game. The rest is the same for everybody, and that is in gear.json."""

    name: str
    rank: int  # 0 when you don't have it yet, and 5 is the highest
    part: float  # how far you are with the next one, from 0 to 1

    @property
    def done(self) -> bool:
        return self.rank == len(RANKS) - 1

    @property
    def _known(self) -> BadgeInfo:
        return gear_names().badges.get(self.name, BadgeInfo("", ("",) * 5, ("",) * 5))

    @property
    def gives(self) -> str:
        return self._known.gives

    @property
    def amount(self) -> str:
        """How much of that you get now."""
        return self._known.amounts[self.rank - 1] if self.rank else ""

    @property
    def goal(self) -> str:
        """What it says on its bar: "25% of 5,000 Quests"."""
        return "Complete!" if self.done else f"{self.part:.0%} of {self._known.needs[self.rank]}".removesuffix(" of ")


class Stat(NamedTuple):
    name: str
    value: str


def _texts(one: object, least: int) -> list[str]:
    """A row with only texts, or nothing when it isn't that."""
    right = isinstance(one, (list, tuple)) and len(one) >= least and all(isinstance(text, str) for text in one) and one[0]
    return [text[:200] for text in one[:40]] if right else []


def _items(all_: list) -> tuple[Item, ...]:
    return tuple(Item(one[0], tuple(one[1:])) for row in all_ if (one := _texts(row, 1)))


def _stats(all_: list) -> tuple[Stat, ...]:
    return tuple(Stat(*one[:2]) for row in all_ if (one := _texts(row, 2)))


def _badges(all_: list) -> tuple[Badge, ...]:
    """Before version 0.44 there was more in between: what the game says about it."""
    found = []
    for row in all_:
        name = _texts(row[:1], 1) if isinstance(row, (list, tuple)) and len(row) > 2 else []
        if name and isinstance(row[1], int) and isinstance(row[-1], (int, float)):
            found.append(Badge(name[0], min(max(0, row[1]), len(RANKS) - 1), round(min(1, max(0, row[-1])), 4)))
    return tuple(found)


class Gear(NamedTuple):
    """Everything about your character. None for what it never found."""

    buffs: dict[str, int] | None = None  # {"Science Enhancement": 31}
    items: tuple[Item, ...] | None = None
    vouchers: tuple[Item, ...] | None = None
    badges: tuple[Badge, ...] | None = None
    stats: tuple[Stat, ...] | None = None

    def with_(self, things: dict) -> Gear:
        """The same with what is in there. What isn't, stays like it was."""
        found = {name: read(things[name][:MOST]) for name, read in _LISTS.items() if isinstance(things.get(name), list)}
        if isinstance(things.get("buffs"), dict):
            found["buffs"] = {name: things["buffs"][name] for name in gear_names().buffs if isinstance(things["buffs"].get(name), int)}
        return self._replace(**found)

    def things(self) -> dict:
        """To save it, and for your account."""
        return {name: [_row(one) for one in all_] if isinstance(all_, tuple) else all_ for name, all_ in self._asdict().items()}


_LISTS = {"items": _items, "vouchers": _items, "badges": _badges, "stats": _stats}


def _row(one: Item | Badge | Stat) -> list:
    return [one.name, *one.gives] if isinstance(one, Item) else list(one)


def sections(stats: tuple[Stat, ...]) -> dict[str, list[Stat]]:
    """These stats below the names that the game has above them. One that isn't known yet stays with the one before it."""
    above = {name: section for section, names in gear_names().stats.items() for name in names}
    found: dict[str, list[Stat]] = {}
    now = next(iter(gear_names().stats))
    for one in stats:
        now = above.get(one.name, now)
        found.setdefault(now, []).append(one)
    return found
