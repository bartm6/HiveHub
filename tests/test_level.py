"""The level of the hive, and how much honey a higher one costs."""
import re

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from hivehub import cards, level
from hivehub.facts import BOND, HIGHEST, have_and_need
from hivehub.gear import Gear
from hivehub.hive import Contents
from hivehub.honey_tab import short
from hivehub.level import bond_from_treats, levels_of
from hivehub.mine import Mine

PUPPY, AMULET = {"Bee": "Puppy", "Level": 15, "Gifted": "yes"}, ["Moon Amulet", "+250,000 Capacity", "+9% Bond From Treats", "+6% Honey Per Pollen"]
ANTLERS = {"Bee": "Bear", "Level": 15, "Beequip": "Reindeer Antlers", "Modifiers": ["+20% Energy", "[Hive Bonus] +3% Bond From Treats"]}


def hive(*bees):
    """These bees from the top left. Only a number is a bee of that level."""
    bees = [one if isinstance(one, dict) else {"Bee": "Basic", "Level": one} for one in bees]
    return {(i % 5, i // 5): bee for i, bee in enumerate(bees)}


def yours(*bees, items=(), bond=""):
    """Your own hive, what you wear, and Bond From Treats in your Character Stats."""
    mine = Mine()
    mine.hive = Contents(hive(*bees), set())
    mine.gear = Gear().with_({"items": [*items], "stats": [["Bond From Battle", "150%"], ["Bond From Treats", bond]] if bond else None})
    return mine


def costs(*bees, mine=None):
    """How many treats every higher level takes."""
    return levels_of(hive(*bees), mine or yours()).treats


# ---------------------------------------------------------- what it costs


def test_what_every_level_needs():
    """The numbers of the wiki: 25 billion bond together until level 20, and 10 quadrillion until level 25."""
    assert HIGHEST == 25 and len(BOND) == 24 and list(BOND) == sorted(set(BOND))
    assert sum(BOND[:19]) == 25_000_000_000 and sum(BOND) == 10**16


@pytest.mark.parametrize("bees, mine, percent", [
    ((15,), yours(), 100),
    ((PUPPY,), yours(), 120), ((PUPPY, PUPPY, 3), yours(), 120), ((PUPPY | {"Gifted": ""},), yours(), 100),  # a second gifted one doesn't add anything
    ((ANTLERS,), yours(), 103), ((15,), yours(items=[AMULET]), 109), ((PUPPY, ANTLERS), yours(items=[["Demon Mask", "+25% Pollen"], AMULET]), 132),
    ((PUPPY,), yours(PUPPY, items=[AMULET], bond="129%"), 129),  # the same as what is known here
    ((PUPPY,), yours(PUPPY, bond="129%"), 129), ((PUPPY,), yours(PUPPY, items=[AMULET], bond="134.5%"), 134.5),  # something else adds to it
    ((15,), yours(PUPPY, items=[AMULET], bond="134%"), 114), ((PUPPY, ANTLERS), yours(15, bond="105%"), 128),  # with other bees than your own
    ((PUPPY,), yours(PUPPY, items=[AMULET], bond="100%"), 129), ((15,), yours(items=[AMULET], bond="1.2.9%"), 109), ((15,), yours(bond="\u2013"), 100),
])  # fmt: skip
def test_how_much_bond_a_treat_gives(bees, mine, percent):
    assert bond_from_treats(hive(*bees), mine) == pytest.approx(percent)
    found = levels_of(hive(*bees), mine)
    assert found.percent == pytest.approx(percent) and min(found.treats.values()) > 0


def test_every_bee_has_its_own_bond():
    """A hive of 15.5. To 16 only the first bee needs something, and to 17 that one goes up twice and the other one once."""
    bees = {"Bee": "Spicy", "Level": 15, "Bond": "28.0M / 120M"}, {"Bee": "Vicious", "Level": 16, "Bond": "329,400 / 450M"}
    found = levels_of(hive(*bees), yours())
    assert (found.now, found.percent, list(found.treats)) == (15.5, 100, list(range(16, 26)))
    assert found.treats[16] == 9_200_000 and found.treats[17] == (92_000_000 + 450_000_000) // 10 + (450_000_000 - 329_400) // 10
    more = levels_of(hive(*bees), yours(items=[AMULET])).treats
    assert more[16] == 8_440_367 and found.treats[25] / more[25] == pytest.approx(1.09)  # 92 million bond, and 10.9 from every treat


@pytest.mark.parametrize("bond", ["1.4M / 450M", "Unlimited", "", None, "\u2013", "28.0M", "1.4M of 120M"])
def test_bond_that_does_not_count(bond):
    """It was from another level, or it couldn't be read. Then the bee is at the beginning of its level."""
    assert costs({"Bee": "Spicy", "Level": 15, "Bond": bond}) == costs(15) and costs(15)[16] == 12_000_000


@pytest.mark.parametrize("text, found", [
    ("329,400 / 450M", (329_400, 450_000_000)), ("2.01M / 120M", (2_010_000, 120_000_000)), ("28.0M/120M", (28_000_000, 120_000_000)), ("7 / 10", (7, 10)),
    ("1.1B / 1.9B", (1_100_000_000, 1_900_000_000)), ("300B / 4.5T", (300 * 10**9, 4_500 * 10**9)), ("1.2.3M / 5M", None), ("Unlimited", None),
])  # fmt: skip
def test_what_a_bar_says(text, found):
    assert have_and_need(text) == found


def test_a_full_bar():
    assert costs({"Bee": "Spicy", "Level": 15, "Bond": "120M / 120M"})[16] == 0 == costs({"Bee": "Spicy", "Level": 15, "Bond": "121M / 120M"})[16]


def test_the_cheapest_way():
    """The bee that needs the least always goes first, also when that is the same one twice."""
    assert costs(1, 3) == {3: 5, **{goal: sum(sum(BOND[low - 1 : goal - 1]) for low in (1, 3)) // 10 for goal in range(4, 26)}}
    assert costs(24, 1)[13] == 1  # 12.5 is only one level away from 13


def test_half_a_treat_does_not_exist():
    """Both bees need 40 bond, and a treat gives 12. So that is 4 for each of them, and not 7 together."""
    assert costs(PUPPY | {"Level": 2}, 2)[3] == 8


def test_the_level_that_it_is():
    now = lambda *bees: levels_of(hive(*bees), yours()).now
    assert (now(16), now(15, 16), now(1, 2, 2), now(*[16] * 27, *[15] * 23), now(*[17] * 49, 16)) == (16, 15.5, 1.67, 15.54, 16.98)
    assert levels_of({}, yours()) is None and levels_of({(0, 0): {"Bee": "Basic"}}, yours()) is None
    top = levels_of(hive(25, 25), yours())
    assert (top.now, top.treats) == (25, {}) and list(costs(25, 24)) == [25] and list(costs(16)) == list(range(17, 26))
    assert costs({"Bee": "Basic", "Level": 25, "Bond": "1 / 2"}, 24) == costs(25, 24)  # that says "Unlimited" in the game


@pytest.mark.parametrize("n, text", [
    (0, "0"), (1, "1"), (950, "950"), (9_999, "9,999"), (10_000, "10.0K"), (12_345, "12.3K"), (999_499, "999K"), (999_900, "1.00M"), (1_904_829_570_000, "1.90T"),
    (28_700_000, "28.7M"), (120_000_000, "120M"), (999_999_999, "1.00B"), (19_400 * 10**12, "19.4Qa"), (388 * 10**18, "388Qi"), (5 * 10**24, "5,000Sx"),
])  # fmt: skip
def test_a_big_number(n, text):
    assert short(n) == text


# ---------------------------------------------------------- what you see of it


def places_on(shown):
    """The texts on it, with how far each of them is from the left."""
    words = []
    with pytest.MonkeyPatch.context() as patch:
        for place in (level, cards):
            patch.setattr(place, "write", lambda p, text, x, *_, **__: words.append((text, x)))
        shown.grab()
    return words


def words_on(shown):
    return [text for text, _ in places_on(shown)]


def spot(shown, part):
    shown.grab()
    return next((place.boundingRect().center().toPoint() for name, place in shown._spots if name == part), None)


def click(shown, part):
    QTest.mouseClick(shown, Qt.MouseButton.LeftButton, pos=spot(shown, part))
    QApplication.processEvents()


def fill(window, *bees):
    window.hive.show_all(Contents(hive(*bees), set()))
    QApplication.processEvents()
    return window.level


def test_it_starts_with_the_next_level(window):
    shown = window.level
    assert not shown.isVisible()  # without any bees
    fill(window, PUPPY | {"Bond": "91.3M / 120M"}, 16)
    assert shown.isVisible() and words_on(shown) == ["Hive level", "15.5", "23.9B honey to level", "2.39M treats with 120% bond", "\u2212", "+", "16"]


def test_a_higher_level(window):
    """With the + and the minus, which only work as far as they can. Nothing on it moves when you do that."""
    shown = fill(window, 15, 16)
    places, seen, lefts = {part: spot(shown, part) for part in ("+goal", "type:goal")}, [], set()
    assert spot(shown, "-goal") is None and 0 < shown.width() - places["+goal"].x() < 30
    for goal in range(16, 26):
        assert shown.goal == goal and (spot(shown, "-goal") is None) == (goal == 16) and (spot(shown, "+goal") is None) == (goal == 25)
        assert all(spot(shown, part) in (at, None) for part, at in places.items()) and words_on(shown)[-1] == str(goal)
        seen.append(words_on(shown)[2])
        lefts.add(tuple(x for _, x in places_on(shown)[:4]))
        if goal < 25:
            click(shown, "+goal")
    assert len(lefts) == 1 and len(set(seen)) == 10 and seen[0] == "120B honey to level" and seen[-1] == "20.0Qi honey to level"
    for goal in range(24, 15, -1):
        click(shown, "-goal")
        assert shown.goal == goal
    minus = places["+goal"] - QPoint(68, 0)
    QTest.mouseClick(shown, Qt.MouseButton.LeftButton, pos=minus)
    assert shown.goal == 16 and words_on(shown)[2] == seen[0]

    def colours():
        """Next to the minus and the +, without the mouse on them."""
        shown._mouse = None
        picture = shown.grab().toImage()
        ratio = picture.devicePixelRatio()
        return [picture.pixelColor(round((at.x() - 8) * ratio), round((at.y() - 9) * ratio)).name() for at in (minus, places["+goal"])]

    gray, yellow = cards.STOPPED.lower(), cards.YELLOW.lower()
    assert colours() == [gray, yellow]
    click(shown, "+goal")
    assert colours() == [yellow, yellow]


def test_type_a_level(window):
    shown = fill(window, 15, 16)
    for typed, goal in (("20", 20), ("3", 16), ("99", 25), ("", 25), ("abc", 25), ("17", 17)):
        click(shown, "type:goal")
        shown._entry.setText(typed)
        QTest.keyClick(shown._entry, Qt.Key.Key_Return)
        assert shown.goal == goal and shown._entry is None
    click(shown, "type:goal")
    shown._entry.setText("19")
    window._clear()  # in the middle of that
    assert not shown.isVisible() and shown._entry is None


def test_the_level_that_you_chose_stays(window):
    """As long as the hive is lower. A hive of somebody else, or a new one of your own, starts with its own next level."""
    shown = fill(window, 15, 16)
    click(shown, "+goal")
    click(shown, "+goal")
    window.side.open((0, 0))
    window.side._on_bee("+level")
    assert shown.levels.now == 16 and shown.goal == 18
    window.side._on_level("", "21")
    assert shown.levels.now == 18.5 and shown.goal == 19 and spot(shown, "-goal") is None
    window._undo()
    assert shown.goal == 18
    window._clear()
    window._undo()
    assert shown.goal == 17


def test_the_highest_level(window):
    shown = fill(window, 25, 25)
    assert words_on(shown) == ["Hive level", "25", "The highest level there is"] and shown.goal == 0 and not any(name for name, _ in shown._spots)
    assert shown.accessibleName() == "Hive level 25, The highest level there is"
    window.side.open((0, 0))
    window.side._on_bee("-level")
    assert words_on(shown)[1:3] == ["24.5", "9.00Qi honey to level"] and shown.goal == 25
    assert spot(shown, "-goal") is None is spot(shown, "+goal")  # there is only one


def test_it_follows_what_you_collected(window):
    """Not while Inspect hive plays, because then it only knows a part of the bees."""
    shown = fill(window, 15)
    window._set_playing(True)
    assert not shown.isVisible()
    window._new = True
    for at, bee in hive(PUPPY | {"Bond": "60M / 120M"}, 16).items():
        window._on_row(bee | {"Column": at[0] + 1, "Row": at[1] + 1})
    window._on_row({"Items": [AMULET]})
    window._on_row({"Stats": [["Bond From Treats", "129%"]]})
    assert not shown.isVisible()
    window._on_finished("done", "", "")
    assert shown.isVisible() and shown.levels == (15.5, 129, shown.levels.treats) and shown.levels.treats[16] == 4_651_163
    assert words_on(shown)[:4] == ["Hive level", "15.5", "46.5B honey to level", "4.65M treats with 129% bond"]
    window.side.open((0, 0))
    window.side._on_bee("gifted")  # without that bonus
    assert shown.levels.percent == 109


def test_no_bee_is_higher_than_that(window):
    fill(window, 15, 16)
    window.side.open((0, 0))
    for typed, right in (("99", 25), ("0", 1), ("x", 1), ("12", 12)):
        window.side._on_level("", typed)
        assert window.hive.cells[0, 0]["Level"] == right


def test_one_treat(window):
    assert words_on(fill(window, 1))[2:4] == ["10.0K honey to level", "1 treat with 100% bond"]


def test_where_it_is(window):
    """In the corner at the bottom right of the hive, as high as the buttons at the top, and never on top of a card."""
    shown, board = fill(window, *[PUPPY | {"Beequip": "Reindeer Antlers", "Modifiers": []}] * 50), window._board
    for size in ((940, 600), (1360, 1000), (2500, 700), (940, 1400)):
        window.resize(*size)
        for state in ("", "bee", "beequip", "pick"):
            window.side.open((3, 3) if state else None)
            window.side._show_beequip(state == "beequip")
            if state == "pick":
                window.side._choose("bee")
            QApplication.processEvents()
            place = shown.geometry()
            assert board.width() - place.right() == board.width() - window.load.geometry().right() and board.height() - place.bottom() == window.load.y() + 1
            assert place.height() == window.load.height() and place.x() > window.hive.geometry().right()
            for card in (window.side.bee, window.side.beequip, *window.side.pickers.values()):
                assert not card.isVisible() or card.geometry().bottom() + window.side.y() < place.y(), (size, state)


def test_its_name(window):
    """For who can't see it."""
    shown = fill(window, 15, 16)
    click(shown, "+goal")
    assert re.fullmatch(r"Hive level 15\.5, [\d.]+T honey to level 17, [\d.]+M treats with 100% bond", shown.accessibleName())
