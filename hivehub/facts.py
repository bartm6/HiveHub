"""What the program knows about the game: its bees, mutations, beequips, hive combos, stickers, and what you can wear.

What a bee gives and does comes from the game itself, and the other lists from the Bee Swarm Simulator wiki (December
2026). What the macro reads in your own game always goes first.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from difflib import get_close_matches
from functools import lru_cache
from pathlib import Path
from typing import Iterable, NamedTuple

# How rare a bee is, with the colour that it gives a cell of the hive.
RARITIES = {
    "Common": "#D9974A", "Rare": "#FFFFFF", "Epic": "#FFE93B", "Legendary": "#7DF3F3", "Mythic": "#CDB4FF", "Event": "#A9EB70",
}  # fmt: skip
_KINDS = {
    "Common": "Basic",
    "Rare": "Bomber Brave Hasty Looker Stubborn",
    "Blue Rare": "Bumble Cool",
    "Red Rare": "Rad Rascal",
    "Epic": "Commander Demo Exhausted Honey Shocked",
    "Blue Epic": "Bubble Bucko Frosty",
    "Red Epic": "Fire Rage Riley",
    "Legendary": "Baby Carpenter Lion Music",
    "Blue Legendary": "Diamond Ninja",
    "Red Legendary": "Demon Shy",
    "Mythic": "Fuzzy Vector",
    "Blue Mythic": "Buoyant Tadpole",
    "Red Mythic": "Precise Spicy",
    "Event": "Bear Digital Gummy Photon Puppy Tabby Windy",
    "Blue Event": "Cobalt Vicious",
    "Red Event": "Crimson Festive",
}
BEES = {name: kind for kind, names in _KINDS.items() for name in names.split()}  # "Spicy": "Red Mythic"


def rarity(bee: str) -> str:
    return BEES.get(bee, "").split(" ")[-1]


def by_rarity() -> list[str]:
    """All bees, from common to event."""
    return sorted(BEES, key=lambda bee: (list(RARITIES).index(rarity(bee)), bee))


@dataclass(frozen=True)
class KindOfBee:
    """What the game says about a bee. All of them are in bees.json."""

    bonus: str  # what a gifted one gives to the whole hive
    abilities: tuple[tuple[str, str], ...]  # their names, such as "Passive: Sniper", and what they do


@lru_cache(maxsize=1)
def kinds_of_bees() -> dict[str, KindOfBee]:
    known = json.loads(Path(__file__).with_name("bees.json").read_text(encoding="utf-8"))
    does = lambda name: known["abilities"][name.split(": ")[-1]]  # some have the same one, but only when they're gifted
    return {bee: KindOfBee(one["bonus"], tuple((name, does(name)) for name in one["abilities"])) for bee, one in known["bees"].items()}


def between(low: float, high: float) -> str:
    """"15–20", or "1" when it's always the same."""
    return f"{low:,g}" if low == high else f"{low:,g}\u2013{high:,g}"


@dataclass(frozen=True)
class Bonus:
    """Something a bee or a beequip can have, such as "+13% Convert Amount"."""

    before: str  # "+", "-", "[Hive Bonus] +" or "+Ability: "
    after: str  # "% Convert Amount"
    low: float = 0  # what it can roll. These are 0 when it has no number, or when it only comes from wax
    high: float = 0
    chance: tuple[float, float] = (0, 0)  # of having it without any wax, in percents
    wax: tuple[float, float] = (0, 0)  # what one wax point adds to it, or takes off when these are below 0
    times: int = 0  # how many wax points can go to it
    odds: float = 0  # the chance that a wax point goes to it, in percents
    caustic: bool = False  # only the points of a Caustic Wax can
    one_of: tuple[str, ...] = ()  # the abilities that it can be, when there is more than one

    @property
    def for_all(self) -> bool:
        return self.before.startswith("[Hive Bonus]")

    @property
    def sign(self) -> str:
        return self.before[-1:].strip()

    @property
    def what(self) -> str:
        """What it is, without an amount: "Convert Amount" or "Ability: Haste"."""
        if not self.has_amount:
            return (self.before + self.after).lstrip("+")
        return self.after.removeprefix("%").strip()

    @property
    def has_amount(self) -> bool:
        return not self.before.endswith("Ability: ")

    @property
    def percent(self) -> str:
        return "%" * self.after.startswith("%")

    @property
    def rolls(self) -> str:
        """What it can be without any wax: "+15–20%". Empty when it only comes from wax."""
        if self.sign == "-" and self.low < self.high:
            return f"-{self.low:,g} to -{self.high:,g}{self.percent}"
        return f"{self.sign}{between(self.low, self.high)}{self.percent}" if self.high else ""

    @property
    def adds(self) -> str:
        """What one wax point does: "+1–3%". When it's an x that it didn't have yet, that starts at 1."""
        if not self.times or not self.has_amount:
            return ""
        if self.sign == "x" and not self.high:
            return f"x{1 + self.wax[0]:,g}"
        return f"{'-' if self.wax[0] < 0 else '+'}{between(*sorted(map(abs, self.wax)))}{self.percent}"

    @property
    def possible(self) -> str:
        """The bonus with all that it can be: "+15–20% Energy". What only comes from wax starts at one wax point."""
        return f"{'[Hive Bonus] ' * self.for_all}{self.rolls or self.adds} {self.what}" if self.has_amount else self.before + self.after

    @property
    def always(self) -> bool:
        """Whether every beequip of this kind has it."""
        return self.chance[0] == 100

    @property
    def only_caustic(self) -> bool:
        """Whether you only get it with a Caustic Wax."""
        return self.caustic and not self.chance[1]

    @property
    def better(self) -> int:
        """1 when more of it is better, and -1 when less of it is. Wax never makes it worse."""
        return -1 if self.wax[0] < 0 else 1

    @property
    def least(self) -> str:
        """The worst that it can be, for who only wants to have it at all. When every one has one out of a few abilities, that is
        any of those."""
        if self.has_amount:
            return self.text(self.limits[self.better < 0])
        return self.before + self.after if self.always else self.texts[0]

    @property
    def limits(self) -> tuple[float, float]:
        """The lowest and the highest amount that it can have, also with all the wax that can go to it. Below 0 with a minus."""
        points = [points * one for points in (1, self.times) for one in self.wax]
        if self.high:
            low, high = (-self.high, -self.low) if self.sign == "-" else (self.low, self.high)
            return round(low + min(0, *points), 2), round(high + max(0, *points), 2)
        start = self.sign == "x"  # it isn't there without wax, and an x starts at 1
        return round(start + min(points), 2), round(start + max(points), 2)

    @property
    def step(self) -> float:
        """How much more or less it gets with one click."""
        if self.sign == "x":
            return 0.01
        if any(amount % 1 for amount in (self.low, self.high, *self.wax)):
            return 0.5
        most = max(map(abs, self.limits))
        return 1000 if most >= 20_000 else 500 if most >= 5000 else 1

    @property
    def typical(self) -> float:
        """An amount to start with: in the middle of what it can roll, or what the first wax point does."""
        if not self.high:
            return (self.sign == "x") + self.wax[0]
        middle = round((self.low + self.high) / 2 / self.step) * self.step
        return round(-middle if self.sign == "-" else middle, 2)

    def text(self, amount: float | None = None) -> str:
        """How the game writes it. An amount below 0 gets a minus."""
        if not self.has_amount:
            return self.before + self.after
        amount = self.typical if amount is None else amount
        sign = self.sign if self.sign == "x" else "-" if amount < 0 else "+"
        return f"{self.before[:-1]}{sign}{abs(amount):,g}{self.after}"

    @property
    def texts(self) -> tuple[str, ...]:
        """All the ways to write it, apart from other amounts. With enough wax a minus can become a plus."""
        if self.one_of:
            return tuple(self.before + one for one in self.one_of)
        return (self.text(), self.text(self.limits[1])) if self.high and self.limits[0] < 0 < self.limits[1] else (self.text(),)


_AMOUNT = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _amount_in(text: str) -> float | None:
    """The number in a bonus. Below 0 when there is a minus in front of it."""
    found = _AMOUNT.search(text)
    if not found:
        return None
    amount = float(found[0].replace(",", ""))
    return -amount if text[: found.start()].endswith("-") else amount


def _closest(text: str, bonus: Bonus) -> str:
    """Which of its abilities this is. A letter of it can be misread."""
    return get_close_matches(text, bonus.texts, 1, 0)[0]


def stars_in(about: dict) -> int:
    """How much potential a beequip has, or needs to have: "4/5" is 4."""
    found = re.match(r"[0-5]", str(about.get("Potential") or ""))
    return int(found[0]) if found else 0


def changed(text: str, known: Bonus | None, steps: int = 0, typed: str = "") -> str:
    """The same bonus with another amount: some steps higher or lower, or what you typed. It never gets an amount that isn't
    possible. Without steps it only makes sure of that. An ability can become another one."""
    if known and known.one_of:
        return known.texts[(known.texts.index(_closest(text, known)) + steps) % len(known.texts)]
    now, new = _amount_in(text), _amount_in(typed)
    if now is None or typed and new is None or known and not known.has_amount:
        return text
    if known is None:  # a new one, or one that was misread. So nobody knows what is possible
        step = 1000 if abs(now) >= 5000 else 0.01 if "x" in text[: _AMOUNT.search(text).start()][-1:] else 1
        new = max(0, abs(now) + steps * step if new is None else abs(new))
        return _AMOUNT.sub(f"{min(new, 999_999):,g}", text, count=1)
    if new is None:
        new = now + steps * known.step
    elif now < 0 and typed[:1] not in "+-":
        new = -new  # you only typed the number of something with a minus
    low, high = known.limits
    return known.text(min(high, max(low, round(new, 2))))


def without_amount(text: str) -> str:
    """The same for every amount, to compare two bonuses. With wax on it the game writes "+29% Convert Amount (28+1)", and
    for one bee it writes "+5% Attack" and "+13% Convert At Hive"."""
    letters = _AMOUNT.sub("", re.sub(r"\([^a-z]*\)$", "", text)).replace(" ", "").lower()
    return letters.replace("beeattack", "attack").replace("convertathive", "convertrateathive")


# The level of a bee gets the colour of its mutation.
MUTATIONS = [
    Bonus("+", "% Attack", 5, 20),
    Bonus("+", " Attack", 1, 2),
    Bonus("+", "% Convert Amount", 10, 30),
    Bonus("+", " Convert Amount", 20, 80),
    Bonus("+", "% Gather Amount", 10, 30),
    Bonus("+", " Gather Amount", 2, 10),
    Bonus("+", "% Energy", 10, 40),
    Bonus("+", " Movespeed", 2, 6),
    Bonus("+", "% Instant Conversion", 8, 20),
    Bonus("+", "% Ability Rate", 1, 4),
    Bonus("+", "% Critical Chance", 1, 3),
]
_MUTATION_COLOURS = {
    "Gather": "#D2FF7C", "Convert": "#FFCD43", "Attack": "#F03E3E", "Energy": "#B99655", "Movespeed": "#64C3F7",
    "Ability": "#CDB9F7", "Instant": "#EBFF46", "Critical": "#3CD25A",
}  # fmt: skip


def known_mutation(text: str, level: int) -> Bonus | None:
    """What is known about a mutation. A bee above level 20 can get a higher amount than the ones in the list, and nobody
    wrote down how high. So for those there is nothing to keep to."""
    if level > 20:
        return None
    return next((one for one in MUTATIONS if without_amount(one.text()) == without_amount(text)), None)


def mutation_colour(mutation: str) -> str:
    return next((colour for word, colour in _MUTATION_COLOURS.items() if word in mutation), "#FFFFFF")


@dataclass(frozen=True)
class Beequip:
    """Something that a bee can wear. All of them are in beequips.json."""

    name: str
    level: int
    color: str
    limit: int
    bees: tuple[str, ...]  # the only ones that can wear it, or nobody in particular
    needs: str  # anything else that the bee needs
    beesmas: bool  # you can only get it during Beesmas
    bonuses: tuple[Bonus, ...]  # everything that it can have

    def fits(self, bee: dict) -> bool:
        """Whether a bee can wear it, as far as the program can tell."""
        name, kind = bee.get("Bee", ""), BEES.get(bee.get("Bee", ""), "")
        if self.bees and name not in self.bees or int(bee.get("Level") or 0) < self.level:
            return False
        if self.color != "Any" and not kind.startswith(self.color):
            return False
        rarities = [r for r in RARITIES if r in self.needs]
        if rarities and rarity(name) not in rarities:
            return False
        if "Gifted" in self.needs and not bee.get("Gifted"):
            return False
        mutation = str(bee.get("Mutation", ""))
        return "Mutation" not in self.needs or bool(mutation) and ("Convert" in mutation or "Convert" not in self.needs)

    def bonus(self, text: str) -> Bonus | None:
        """Which one of its bonuses "+5% Energy" is. A letter of it can be misread."""
        return _find_bonus(self.name, without_amount(text))

    def in_order(self, texts: list[str]) -> list[str]:
        """These bonuses in the order of the list."""
        order = {bonus: i for i, bonus in enumerate(self.bonuses)}
        return sorted(texts, key=lambda text: order.get(self.bonus(text), len(order)))

    def changed(self, texts: list[str], part: str, typed: str = "", least: bool = False) -> list[str]:
        """These bonuses after a click on that part of the card of a beequip, such as "+bonus:2", or after you typed an amount.
        With `least` a new one starts with the lowest amount that it can have, and otherwise with one that is common."""
        name, _, rest = part.partition(":")
        texts, number = list(texts), int(rest.rpartition(":")[2])
        if name == "add":
            return self.in_order([*texts, self.bonuses[number].least if least else self.bonuses[number].texts[0]])
        if number >= len(texts):
            return texts
        known, steps = self.bonus(texts[number]), {"+": 1, "-": -1}.get(name[0], 0)
        if name == "drop":
            del texts[number]
        elif least and known and known.always and known.one_of:  # any of its abilities, or one of them
            every = known.least, *known.texts
            texts[number] = every[(every.index(texts[number]) + steps) % len(every)]
        else:
            texts[number] = changed(texts[number], known, steps, typed)
        return texts

    def at_least(self, needs: Iterable[str]) -> list[str]:
        """What one has when it needs to have these: those, and what every one has."""
        every = {bonus: bonus.least for bonus in self.bonuses if bonus.always}
        return self.in_order(list((every | {self.bonus(text) or text: text for text in needs}).values()))

    def extra(self, texts: Iterable[str]) -> list[str]:
        """The other way around: only what not every one has."""
        every = {bonus.least for bonus in self.bonuses if bonus.always}
        return [text for text in texts if text not in every]

    def meets(self, wish: dict, about: dict) -> bool:
        """Whether one with this on it is what somebody wants: at least so many stars, and all of those bonuses with at least so
        much. The Market on Cloudflare looks at that in the same way, see meets() in worker/market.js."""
        have = {self.bonus(text): text for text in about.get("Modifiers", ())}

        def enough(text: str) -> bool:
            bonus = self.bonus(text)
            own = have.get(bonus) if bonus else None
            if not bonus or not bonus.has_amount:
                return own is not None and (not bonus.one_of or _closest(own, bonus) == _closest(text, bonus))
            has = float(bonus.sign == "x") if own is None else _amount_in(own)
            return has * bonus.better >= _amount_in(text) * bonus.better

        return stars_in(about) >= stars_in(wish) and all(map(enough, wish.get("Modifiers", ())))

    def complete(self, texts: list[str]) -> list[str]:
        """These bonuses with amounts that are possible, together with the ones that it always has."""
        have = {bonus: changed(text, bonus) for text in texts if (bonus := self.bonus(text))}
        always = {bonus: bonus.texts[0] for bonus in self.bonuses if bonus.always}
        return self.in_order(list((always | have).values()))


def _bonus(text: str, roll=(0, 0), chance=(0, 0), wax=(0, 0), times=0, odds=0.0, caustic=False, one_of=()) -> Bonus:
    before, amount, after = text.partition("{}")
    if not amount:
        before, after = "+Ability: ", text.removeprefix("+Ability: ")
    return Bonus(before, after, *roll, tuple(chance), tuple(wax), times, odds, caustic, tuple(one_of))


def _beequips() -> dict[str, Beequip]:
    known = json.loads(Path(__file__).with_name("beequips.json").read_text(encoding="utf-8"))
    known = [Beequip(**one | {"bees": tuple(one["bees"]), "bonuses": tuple(_bonus(**bonus) for bonus in one["bonuses"])}) for one in known]
    return {one.name: one for one in sorted(known, key=lambda one: one.name)}


BEEQUIPS = _beequips()


@lru_cache(maxsize=2000)
def _find_bonus(beequip: str, text: str) -> Bonus | None:
    known = {without_amount(one): bonus for bonus in BEEQUIPS[beequip].bonuses for one in (*bonus.texts, bonus.least)}
    close = get_close_matches(text, known, 1, 0.9)
    return known[close[0]] if close else None


def only_real(values: dict) -> dict:
    """The same bee, but without its beequip when that doesn't exist in the game."""
    return values | {"Beequip": ""} if values.get("Beequip") and values["Beequip"] not in BEEQUIPS else values


def as_possible(values: dict) -> dict:
    """The same bee, but when you filled in its beequip yourself, that has everything that it always has, and no amount that
    isn't possible. One that the macro read stays like it is in the game."""
    known, bonuses = BEEQUIPS.get(values.get("Beequip")), values.get("Modifiers")
    if not known or "Waxes" in values or not isinstance(bonuses, list):
        return values
    return values | {"Modifiers": known.complete([str(bonus) for bonus in bonuses])}


def without_gaps(values: dict, before: dict) -> dict:
    """The same, but when the macro didn't know one of the faces ("?"), the bees that can wear a beequip come from the list."""
    bees = values.get("OnlyFor")
    if not isinstance(bees, list) or all(isinstance(bee, str) and bee != "?" for bee in bees):
        return values
    known = BEEQUIPS.get((before | values).get("Beequip"))
    return values | {"OnlyFor": list(known.bees) if known else [bee for bee in bees if isinstance(bee, str) and bee != "?"]}


# How much bond a bee needs from level 1 to 2, from 2 to 3, and so on. From https://bee-swarm-simulator.fandom.com/wiki/Bond.
BOND = (
    10, 40, 200, 750, 4_000, 15_000, 60_000, 270_000, 450_000, 1_200_000, 2_000_000, 4_000_000, 7_000_000, 15_000_000, 120_000_000, 450_000_000,
    1_900_000_000, 7_500_000_000, 15_000_000_000, 475_000_000_000, 4_500_000_000_000, 95_000_000_000_000, 900_000_000_000_000,
    9_000_000_000_000_000,
)  # fmt: skip
HIGHEST = len(BOND) + 1  # level of a bee
_HAVE_AND_NEED = re.compile(r"(\d[\d.,]*) ?([KMBTQ]?)(?: ?/ ?| )(\d[\d.,]*) ?([KMBTQ]?)(?![A-Za-z])")


def _how_much(number: str, size: str) -> int:
    """"1.49" with an "M" is 1490000."""
    return round(float(number.replace(",", "")) * 1000 ** " KMBTQ".index(size or " "))


def have_and_need(text: str) -> tuple[int, int] | None:
    """What a bar says: "39.8M / 120M" gives 39800000 and 120000000. None when it doesn't say that."""
    found = _HAVE_AND_NEED.search(text)
    try:
        return _how_much(*found.groups()[:2]), _how_much(*found.groups()[2:])
    except (AttributeError, ValueError):
        return None


def part_of(text: str) -> float | None:
    """How full a bar is: "39.8M / 120M" gives 0.33. None when it doesn't say that."""
    found = have_and_need(text)
    return min(1.0, found[0] / found[1]) if found and found[1] else None


# ---------------------------------------------------------- hive combos


@dataclass(frozen=True)
class HiveCombo:
    """Bees that do something extra when they sit together in the right shape. All of them are in combos.json."""

    name: str
    bees: tuple[str, ...]  # "Gifted Riley"
    does: tuple[str, ...]
    at: tuple[tuple[int, int], ...] = ()  # where they are, counted from the first one: columns to the right and half rows down
    mutation: str = ""  # that all of them need
    reward: str = ""  # for discovering it
    amount: int = 0

    def places(self, bee: str, column: int, row: int) -> list[dict[tuple[int, int], str]]:
        """Which bee is in which slot when this one is here. There is more than one way when it has two of them."""
        found = []
        for name, (right, down) in zip(self.bees, self.at):
            left, top = column - right, 2 * row - column % 2 - down  # of the first bee
            cells = {(left + x, (top + y + (left + x) % 2) // 2): one for one, (x, y) in zip(self.bees, self.at)}
            if name.split()[-1] == bee and all(0 <= c < 5 and 0 <= r < 10 for c, r in cells):
                found.append(cells)
        return found


@lru_cache(maxsize=1)
def hive_combos() -> tuple[HiveCombo, ...]:
    known = json.loads(Path(__file__).with_name("combos.json").read_text(encoding="utf-8"))
    known = [HiveCombo(**{k: tuple(map(tuple, v)) if k == "at" else tuple(v) if isinstance(v, list) else v for k, v in one.items()}) for one in known]
    return tuple(sorted(known, key=lambda combo: combo.name.lower()))


@dataclass(frozen=True)
class Sticker:
    """Something for in the Sticker Book: a sticker, a skin for your hive or your cub, or a voucher. All of them are in stickers.json,
    in the order of the Index."""

    name: str
    kind: str  # "Sticker", "Hive Skin", "Cub Skin" or "Voucher"
    boost: str  # what it gives in the Sticker Stack
    reward: str  # what you get for putting it there
    ways: tuple[str, ...]  # where it's from
    event: str = ""  # "Beesmas", or "Limited" when you can't get it anymore


@lru_cache(maxsize=1)
def stickers() -> tuple[Sticker, ...]:
    known = json.loads(Path(__file__).with_name("stickers.json").read_text(encoding="utf-8"))
    return tuple(Sticker(one["name"], one["kind"], one["boost"], one["reward"], tuple(one["from"]), one.get("event", "")) for one in known)


@lru_cache(maxsize=1)
def stickers_by_name() -> dict[str, Sticker]:
    return {one.name: one for one in stickers()}


def combo_named(title: str) -> HiveCombo | None:
    """The combo with this name. A letter of it can be misread."""
    letters = lambda name: re.sub("[^a-z0-9]", "", name.lower())
    names = {letters(combo.name): combo for combo in hive_combos()}
    close = get_close_matches(letters(title), names, 1, 0.8)
    return names[close[0]] if close else None


def combos_in(bees: dict[tuple[int, int], str]) -> list[tuple[HiveCombo, dict[tuple[int, int], str]]]:
    """The combos that these bees make, with where their bees are. No two combos have the same bees in the same shape."""
    found = []
    for combo in hive_combos():
        for (column, row), bee in bees.items():
            for cells in combo.places(bee, column, row) if combo.bees[0].split()[-1] == bee else ():
                if all(bees.get(cell) == name.split()[-1] for cell, name in cells.items()) and (combo, cells) not in found:
                    found.append((combo, cells))
    return found


# ---------------------------------------------------------- what you wear, your badges and your stats


class BadgeInfo(NamedTuple):
    """What a badge gives to everybody. Both lists go from Cadet to Grandmaster."""

    gives: str  # "Convert Rate"
    amounts: tuple[str, ...]  # how much of that: "x1.3"
    needs: tuple[str, ...]  # what you need for it, like the game writes that: "1M Honey"


@dataclass(frozen=True)
class GearNames:
    """The names of all that is in the tab Equipment. All of them are in gear.json."""

    buffs: dict[str, str]  # the ones that stay, in the order of the game, and what each of them makes better
    worn: tuple[str, ...]
    amulets: tuple[str, ...]  # in the game there is a tier in front of it, such as "Silver Cog Amulet"
    tiers: tuple[str, ...]
    badges: dict[str, BadgeInfo]
    others: tuple[str, ...]  # what an item can give, but isn't one of the stats
    stats: dict[str, tuple[str, ...]]  # the Character Stats, with the names above them


@lru_cache(maxsize=1)
def gear_names() -> GearNames:
    known = json.loads(Path(__file__).with_name("gear.json").read_text(encoding="utf-8"))
    known["stats"] = {name: tuple(ones) for name, ones in known["stats"].items()}
    for name, one in known["badges"].items():
        known["badges"][name] = BadgeInfo(one["gives"], tuple(one["amounts"]), tuple(f"{need} {one['of']}".strip() for need in one["needs"]))
    return GearNames(**{name: tuple(one) if isinstance(one, list) else one for name, one in known.items()})


def _plain(text: str) -> str:
    """Without accents. Those are easily seen on a letter that has none."""
    return "".join(one for one in unicodedata.normalize("NFKD", text) if not unicodedata.combining(one))


def _shapes(text: str) -> str:
    """Only the letters and numbers, with the ones that look the same made equal."""
    return re.sub(r"[^a-z0-9]", "", re.sub(r"[l1|!]", "i", _plain(text).lower()).replace("0", "o"))


_GIVES = re.compile(r"([-+x]? ?\d[\d,.]*%?(?= |[A-Z][a-z]|$) *|[-+] *)?(.*)")  # "+5% " and "Pollen"


@lru_cache(maxsize=1)
def _spellings() -> tuple[dict[str, str], dict[str, str]]:
    """How the game writes its names and what something gives, and all the words in that."""
    known = gear_names()
    names = [*known.buffs, *known.worn, *known.badges, *known.others, *(name for ones in known.stats.values() for name in ones)]
    names += [*(f"{tier} {amulet}" for tier in known.tiers for amulet in known.amulets), *(one.name for one in stickers())]
    gives = [*(one.bonus for one in kinds_of_bees().values()), *(text for one in hive_combos() for text in one.does), *(one.boost for one in stickers())]
    gives += [bonus.what for one in BEEQUIPS.values() for bonus in one.bonuses if bonus.for_all]
    names = [_GIVES.fullmatch(text)[2] for text in (*gives, *names)]
    words = sorted({word for text in names for word in re.findall(r"[A-Za-z]{4,}", text)}, reverse=True)  # the one with a capital counts
    return {_shapes(one): one for one in names}, {_shapes(one): one for one in words}


def _name(text: str) -> str | None:
    """The name that this is. In a long one a whole letter can be wrong, or not there."""
    names, shapes = _spellings()[0], _shapes(text)
    if shapes not in names and len(shapes) > 7:
        shapes = next(iter(get_close_matches(shapes, names, 1, 0.93)), shapes)
    return names[shapes] + "+" * (text.endswith("+") and not names[shapes].endswith("+")) if shapes in names else None


def _word(found: re.Match) -> str:
    known = _spellings()[1].get(_shapes(found[0]), found[0])
    return found[0] if known.lower() == found[0].lower() else known


def spelled(text: str) -> str:
    """The text like the game writes it, for when a letter was misread or a space got lost: "+5%Poilen" is "+5% Pollen", and "+45.500"
    is "+45,500"."""
    text = re.sub(r"(?<![\dx.])\d{1,3}(?:[.,]\d{3})+(?![\d.,])", lambda amount: amount[0].replace(".", ","), " ".join(_plain(text).split()))
    amount, what = _GIVES.fullmatch(text).groups("")
    amount, what = amount.replace(" ", ""), _name(what) or re.sub(r"[A-Za-z|!1]{4,}", _word, what)
    return f"{amount} {what}".strip() if amount[-1:].isdigit() or amount.endswith("%") else amount + what
