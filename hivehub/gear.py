"""What you wear, your vouchers, the buffs that stay, your badges and your stats: what Inspect hive found about your character the last
time. The tab Equipment shows it (equipment.py).

It's saved, and kept in your account, in the same way as the macro gives it: lists with only texts and numbers in them.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from .facts import BadgeInfo, gear_names, spelled

RANKS = "Junior", "Cadet", "Hotshot", "Ace", "Master", "Grandmaster"  # of a badge
MOST = 250  # so many there are at most of anything, for when it comes from somewhere else


class Item(NamedTuple):
    """Something that you wear, or a voucher."""

    name: str
    gives: tuple[str, ...]  # every line that the game says about it


class Badge(NamedTuple):
    """Only what is different for everybody comes from your game. The rest is in gear.json."""

    name: str
    rank: int  # 0 when you don't have it yet, and 5 is the highest
    part: float  # how far you are with the next one, from 0 to 1
    have: str = ""  # the same as a number: "1,267", or nothing when that couldn't be read. See _have()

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
        """What it says on its bar: "1,267 / 5,000 Quests", and without that number "25% of 5,000 Quests"."""
        if self.done:
            return f"Complete! (Total: {self.have})" if self.have else "Complete!"
        need = self._known.needs[self.rank]
        if not self.have:
            return f"{self.part:.0%} of {need}".removesuffix(" of ")
        return self.have if "/" in self.have else f"{self.have} / {need}"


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


# "1,267 / 5,000 Quests", and only a number in "Complete! (Total: 14,689,536)"
_ON_THE_BAR = re.compile(r"(\d[\d.,:]*[A-Z]?)(?: ?/ ?(\d[\d.,:]*(?:[A-Z](?![a-z]))?) ?(.*))?")


def _have(name: str, rank: int, text: str) -> str:
    """Only what you have, from the text on the bar of a badge, because gear.json says what you need. When the game says something else about
    that, it's all of the text. So that is also for a time, such as "27:21:44 / 30:00:00", and for a badge that isn't known yet."""
    found = _ON_THE_BAR.search(text)
    if not found:
        return ""
    have, need, thing = (spelled(one or "") for one in found.groups())
    known, done = gear_names().badges.get(name), rank == len(RANKS) - 1
    if done or not need or known and known.needs[rank].split()[0] == need:
        return have
    return f"{have} / {need} {thing}".strip()


def _badges(all_: list) -> tuple[Badge, ...]:
    """A name, your rank, how much of its bar is green, and what that bar says. Before version 0.44 there was more in between."""
    found = []
    for row in all_:
        if not isinstance(row, (list, tuple)) or not _texts(row[:1], 1) or len(row) < 3 or not isinstance(row[1], int):
            continue
        name, rank = row[0][:200], min(max(0, row[1]), len(RANKS) - 1)
        part = next((one for one in row[2:] if isinstance(one, (int, float))), None)
        text = next((one for one in reversed(row[2:]) if isinstance(one, str)), "")
        if part is not None:
            found.append(Badge(name, rank, round(min(1, max(0, part)), 4), _have(name, rank, text[:200])))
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
