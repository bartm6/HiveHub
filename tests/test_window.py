"""The window: what you see and what the buttons do."""
import json
import time
from itertools import combinations

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from hivehub import files, hive, honey_tab, overlay, theme, update
from hivehub.comb import next_to
from hivehub.facts import BEEQUIPS, BEES
from hivehub.roblox import Person

LEFT = Qt.MouseButton.LeftButton
PUPPY = {
    "Row": 9, "Column": 2, "Bee": "Puppy", "Level": 15, "Gifted": "yes", "Mutation": "+17% Convert Amount",
    "Beequip": "Reindeer Antlers", "Combo": [],
}  # fmt: skip


def press(button):
    assert button.isVisible() and button.isEnabled(), button.text()
    QTest.mouseClick(button, LEFT)
    QApplication.processEvents()


def click_cell(window, column, row):
    QTest.mouseClick(window.hive, LEFT, pos=window.hive._centre(column, row).toPoint())
    QApplication.processEvents()


def click(card, name):
    """Click something on a card or in a list."""
    assert card.isVisible(), name
    card.grab()
    places = [place for spot, place in card._spots if spot == name]
    assert places, f"{name} isn't on this card"
    QTest.mouseClick(card, LEFT, pos=places[-1].boundingRect().center().toPoint())
    QApplication.processEvents()


def test_the_first_time(window):
    names = {button.text() for button in window.findChildren(QPushButton) if button.isVisible()}
    assert names == {"Inspect hive", "Log in", "Clear", "Undo", "Load hive"}
    assert window.windowTitle() == "HiveHub" and looks(window) == ["Clear", "Undo", "Load hive"] and not window.notice.isVisible()


def test_the_tabs(window):
    assert window.tabs.names == ["Hive", "Collectables", "Character", "Market", "User"]
    assert window.collectables.tabs.names == ["Hive combos", "Stickers", "Beequips"]
    assert window.character.tabs.names == ["Honey", "Equipment"] and window.user.tabs.names == ["Beequips", "Stickers", "Account"]
    for number in range(5):
        window.tabs.go(number)
        window.grab()
        assert window.pages.currentIndex() == number and window.load.isVisible() == (number == 0)
    for number, section in ((1, window.collectables), (2, window.character), (4, window.user)):
        window.tabs.go(number)
        for part in range(len(section.tabs.names)):
            section.tabs.go(part)
            window.grab()
            assert section.pages.currentIndex() == part
            assert [one.isVisible() for one in section._beside if one] == [i == part for i, one in enumerate(section._beside) if one]


def test_behind_the_hive(window):
    """It has the same light blue as all other pages."""
    seen = window._board.grab().toImage()
    ratio = seen.devicePixelRatio()
    assert seen.pixelColor(round(8 * ratio), round(60 * ratio)).name() == theme.INSIDE.lower()


def test_a_page_has_the_colour_of_its_tab(window):
    """Like in a binder: every tab has its own colour, and there is no line between the open one and its page."""
    for number, tabs in ((0, None), (1, window.collectables.tabs), (2, window.character.tabs), (3, None), (4, window.user.tabs)):
        window.tabs.go(number)
        assert len(set(window.tabs.colours)) == 5
        for part in range(len(tabs.names) if tabs else 1):
            if tabs:
                tabs.go(part)
            shown = window.grab().toImage()
            for one, below in ((window.tabs, 6), (tabs, 5)) if tabs else ((window.tabs, 6),):
                corner = one.mapTo(window, one.rect().topLeft())
                for i in range(len(one.names)):
                    middle, bottom = round(corner.x() + one.place(i).center().x()), corner.y() + one.height()
                    colours = {shown.pixelColor(middle, y).name() for y in range(bottom - 5, bottom + below)}
                    if i == one.now:
                        assert colours == {QColor(one.colour).name()}, (one.names, i, colours)
                    else:
                        assert QColor(theme.EDGE).name() in colours and len(colours) == 3, (one.names, i, colours)


def test_the_version_is_in_the_corner(window):
    version, made = files.version()
    text, corner = window._corner.text, window._corner
    assert text.endswith(f"v{version}") and made[:4] in text
    place = corner.mapTo(window, corner.rect().bottomRight())
    assert window.width() - place.x() < 24 and window.height() - place.y() < 5


def test_errors_are_in_the_red_block(window):
    window._game.open = False
    press(window.go)
    assert window.notice.lines == ("Roblox isn't open", "Start Bee Swarm Simulator first.")
    assert window.notice.colour == theme.RED and not window._playing
    QApplication.processEvents()
    assert 0 < window.go.x() - window.notice.geometry().right() < 16
    window._game.open = True
    press(window.go)
    assert window._playing and not window.notice.isVisible()
    window._on_finished("failed", "Couldn't find a free hive.", "Press Inspect hive to try again.")
    assert window.notice.isVisible() and window.notice.colour == theme.RED and window.go.text() == "Inspect hive"


def test_a_message_drops_down_and_fades_away(window):
    """Below, half way and gone: red is only where the block is at that moment."""
    notice = window.notice
    notice.say("Roblox isn't open", "Start Bee Swarm Simulator first.")
    until(lambda: notice._life.state() == notice._life.State.Running)
    notice._life.pause()
    bar, at = notice.parentWidget(), notice.geometry()
    assert at.top() == 0

    def look(milliseconds: int) -> tuple[int, int]:
        """The first and the last line of the bar with red in it, at the left edge of the message where no letters are."""
        notice._life.setCurrentTime(milliseconds)
        picture = bar.grab().toImage()
        red = [y for y in range(picture.height()) if picture.pixelColor(at.left() + 4, y).name() == theme.RED.lower()]
        return (red[0], red[-1]) if red else (-1, -1)

    drop, stay, fade = notice.DROP, notice.STAY, notice.FADE
    assert (drop, stay) == (260, 3000)
    first, below = look(0), look(drop // 6)
    assert first == (-1, -1) and below[0] == 0 and 0 < below[1] < 50  # it comes from behind the top
    assert look(drop + 10) == look(drop + stay - 10) == (5, 50)
    assert look(drop + stay + fade // 2) == (-1, -1) and notice.isVisible()  # not as red as before
    half = bar.grab().toImage().pixelColor(at.left() + 4, 20)
    assert theme.QColor(theme.RED).green() < half.green() < theme.QColor(theme.YELLOW).green()
    notice._life.setCurrentTime(drop + stay + fade)
    assert not notice.isVisible()


def test_no_black_boxes(window):
    """No text shows up when the mouse stays on something, also not on what only comes with somebody who is logged in."""
    window.account.put(Person("4815", "Zoë", "zoe_bees"))
    window._show_buttons()
    for page in range(5):
        window.tabs.go(page)
        QApplication.processEvents()
    assert not [one for one in (window, *window.findChildren(QWidget)) if one.toolTip()]


def test_the_mouse_does_nothing_with_a_message(window):
    window.notice.say("Roblox isn't open", "Start Bee Swarm Simulator first.")
    QApplication.processEvents()
    bar, at = window.notice.parentWidget(), window.notice.geometry().center()
    assert bar.childAt(at) is None
    QTest.mouseClick(window.windowHandle(), Qt.MouseButton.LeftButton, pos=bar.mapTo(window, at))
    assert window.notice.isVisible()


def test_a_message_waits_until_you_can_see_it(window):
    window.hide()
    window.notice.say("Couldn't find a free hive")
    QApplication.processEvents()
    assert window.notice._life.state() == window.notice._life.State.Stopped
    window.show()
    until(lambda: window.notice._life.state() == window.notice._life.State.Running)


def test_the_next_message_starts_again(window):
    notice = window.notice
    notice.say("One")
    QApplication.processEvents()
    notice._life.setCurrentTime(notice.DROP + notice.STAY + 10)
    notice.say("Two")
    assert (notice._down, notice._clear) == (0.0, 1.0)
    until(lambda: notice._down == 1.0)
    assert notice.isVisible() and notice._life.currentTime() < 1500


def test_fill_in_a_bee_yourself(window):
    side = window.side
    click_cell(window, 1, 2)
    click(side.pickers["bee"], "Puppy")
    click(side.bee, "+level")
    click(side.bee, "gifted")
    click(side.bee, "beequip")
    click(side.pickers["beequip"], "Reindeer Antlers")
    bee = lambda: window.hive.cells[1, 2]
    assert (bee()["Bee"], bee()["Level"], bee()["Gifted"], bee()["Beequip"]) == ("Puppy", 16, "yes", "Reindeer Antlers")
    click(side.bee, "mutation")
    click(side.pickers["mutation"], "1")
    assert bee()["Mutation"] == "+2 Attack"
    click(side.bee, "-mutation")
    assert bee()["Mutation"] == "+1 Attack" and "-mutation" not in dict(side.bee._spots)  # that's the lowest one
    click(side.bee, "remove")
    assert not window.hive.cells


def test_change_a_beequip(window):
    """It has what it always has, you can only add what it can have, and the amounts stay within its limits."""
    side = window.side
    click_cell(window, 1, 2)
    click(side.pickers["bee"], "Basic")
    click(side.bee, "beequip")
    click(side.pickers["beequip"], "Elf Cap")
    bonuses = lambda: window.hive.cells[1, 2]["Modifiers"]
    assert bonuses() == BEEQUIPS["Elf Cap"].complete([]) and not [name for name, _ in side.beequip._spots if name.startswith("drop")]
    click(side.beequip, "add:3")
    assert bonuses()[3] == "[Hive Bonus] +1% Honey At Hive"
    click(side.beequip, "type:bonus:2")
    QTest.keyClicks(side.beequip._entry, "118")
    QTest.keyClick(side.beequip._entry, Qt.Key.Key_Return)
    side.beequip.grab()
    assert bonuses()[2] == "[Hive Bonus] +13% Convert Rate At Hive" and "+bonus:2" not in dict(side.beequip._spots)
    click(side.beequip, "-bonus:2")
    click(side.beequip, "drop:3")
    assert bonuses()[2:] == ["[Hive Bonus] +12% Convert Rate At Hive"]


def test_a_saved_beequip_that_is_not_possible(make_window):
    """What is known about it can be different now. Then it gets the nearest amount that it can have, and what every one has."""
    files.save("hive", json.dumps([PUPPY | {"Beequip": "Elf Cap", "Modifiers": ["[Hive Bonus] +118% Convert Rate At Hive"]}]))
    bee = make_window().hive.cells[1, 8]
    assert len(bee["Modifiers"]) == 3 and bee["Modifiers"][2] == "[Hive Bonus] +13% Convert Rate At Hive"


def test_every_bee_and_beequip_can_be_drawn(window):
    side = window.side
    click_cell(window, 2, 2)
    click(side.pickers["bee"], "Basic")
    for name in BEES:
        click(side.bee, "other")
        click(side.pickers["bee"], name)
        assert window.hive.cells[2, 2]["Bee"] == name
    for name in BEEQUIPS:
        click(side.beequip if window.hive.cells[2, 2].get("Beequip") else side.bee, "beequip")
        click(side.pickers["beequip"], name)
        window.grab()
        assert window.hive.cells[2, 2]["Beequip"] == name


def test_every_size(window):
    """It's like any other window, so it can have every size and every shape."""
    assert (window.minimumWidth(), window.minimumHeight()) <= (940, 600) and not window.maximumWidth() < 10_000 > window.maximumHeight()
    for size in ((940, 600), (2500, 700), (940, 1400), (1280, 1000), (2560, 1392)):
        window.resize(*size)
        QApplication.processEvents()
        assert (window.width(), window.height()) == size


def test_the_corner_of_the_hive(window):
    """Clear, Undo and Load hive are in the top right corner of the hive, and the cards start right below them. The beequip is next to the
    bee."""
    window._on_row(dict(PUPPY))
    window._on_row(PUPPY | {"Row": 10, "Beequip": "", "Mutation": ""})
    side, board = window.side, window.clear.parentWidget()
    for wide, high in ((940, 600), (1200, 1000), (1360, 1040), (1100, 640), (2500, 700)):
        window.resize(wide, high)
        QApplication.processEvents()
        left, corner = window.undo.geometry(), window.load.geometry()
        assert board.isAncestorOf(window.hive) and board.width() - corner.right() < 24 and corner.y() == left.y() < 24
        assert 0 < corner.left() - left.right() < 12 and window.clear.x() > window.hive.geometry().right()
        for show in ("bee", "beequip", "bee picker", "mutation", "beequip picker"):
            side.open((1, 9 if show == "bee" else 8))
            side._with_beequip = show == "beequip"
            side._choosing = {"bee picker": "bee", "beequip picker": "beequip"}.get(show, "mutation" if show == "mutation" else "")
            side.refresh()
            cards = [card for card in (side.bee, side.beequip, *side.pickers.values()) if card.isVisible()]
            assert len(cards) == (2 if show == "beequip" else 1), show
            for card in cards:
                place = card.geometry().translated(side.pos())
                assert side.geometry().adjusted(0, 0, 1, 1).contains(place) and not place.intersects(corner | left), (show, wide, high)
                assert place.top() - corner.bottom() == 11, (show, wide, high)
            assert show != "beequip" or side.bee.geometry().right() < side.beequip.x()
        side.open(None)
    window.resize(940, 1000)  # too narrow for two of them next to each other
    side.open((1, 8))
    side._show_beequip(True)
    assert side.bee.geometry().bottom() < side.beequip.y() and side.rect().adjusted(0, 0, 1, 1).contains(side.beequip.geometry())


def test_ctrl_f(window):
    """It goes to the field to search in, wherever there is one."""
    find = lambda: QTest.keyClick(window.focusWidget() or window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    pages = {
        (1, 0): window.combos, (1, 1): window.stickers, (1, 2): window.beequips, (3, 0): window.shop.pages[0], (3, 1): window.shop.pages[1],
        (3, 2): window.shop.pages[2], (4, 0): window.your_beequips, (4, 1): window.your_stickers,
    }  # fmt: skip
    sections = {1: window.collectables, 3: window.shop.section, 4: window.user}
    for (tab, inside), page in pages.items():
        window.tabs.go(tab)
        sections[tab].tabs.go(inside)
        QApplication.processEvents()
        assert window.focusWidget() is not page.search.entry
        page.search.entry.setText("moai")
        find()
        assert window.focusWidget() is page.search.entry and page.search.entry.selectedText() == "moai", (tab, inside)
        find()  # also from the field itself
        QTest.keyClicks(page.search.entry, "red")
        assert page.search.entry.text() == "red"
    for tab in (0, 2):  # there is nothing to search in here
        window.tabs.go(tab)
        before = window.focusWidget()
        find()
        assert window.focusWidget() is before


def test_escape_in_a_field_to_search_in(window):
    """The first time it only empties the field, so that you can type something else. The second time you leave it."""
    window.tabs.go(1)
    for number, page in enumerate((window.combos, window.stickers, window.beequips)):
        window.collectables.tabs.go(number)
        QApplication.processEvents()
        entry, everything = page.search.entry, len(page.grid.items)
        escape = lambda: QTest.keyClick(window.focusWidget() or window, Qt.Key.Key_Escape)
        QTest.keyClick(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(entry, "bear")
        assert entry.text() == "bear" and 0 < len(page.grid.items) < everything
        escape()
        assert entry.text() == "" and window.focusWidget() is entry and len(page.grid.items) == everything
        QTest.keyClicks(entry, "re")
        assert entry.text() == "re"
        if number:
            page.open(page.grid.items[0])
        escape()
        escape()
        assert entry.text() == "" and window.focusWidget() is window
        QTest.keyClicks(window, " r")
        assert entry.text() == "" and not window._playing  # the space bar doesn't start Inspect hive
        if number:
            assert page.card.isVisible()  # what you clicked stayed open, until now
            escape()
            assert not page.card.isVisible()
        QTest.keyClick(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        assert window.focusWidget() is entry


def test_a_click_next_to_something_closes_nothing(window):
    """What you opened stays there until you click another bee or another icon, or its red X."""
    window._on_row(dict(PUPPY))
    window._on_row(PUPPY | {"Row": 10, "Beequip": "", "Mutation": ""})
    side, hive = window.side, window.hive

    def misclick():
        for one, x, y in ((hive, 2, 2), (hive, hive.width() - 2, hive.height() - 2), (side, side.width() - 3, side.height() - 3), (window, 30, 12), (window, 8, 300)):
            QTest.mouseClick(one, LEFT, pos=QPoint(x, y))
            QApplication.processEvents()

    misclick()
    assert hive.selected is None and not side.bee.isVisible()
    click_cell(window, 1, 8)
    click(side.bee, "show")
    misclick()
    click_cell(window, 1, 8)  # the same bee once more
    assert hive.selected == (1, 8) and side.bee.isVisible() and side.beequip.isVisible()
    click(side.bee, "change")
    click(side.bee, "mutation")
    misclick()
    assert side.pickers["mutation"].isVisible() and side.editing
    click(side.pickers["mutation"], "close")
    click_cell(window, 1, 9)
    assert hive.selected == (1, 9) and side.bee.isVisible() and not side.beequip.isVisible()
    click(side.bee, "close")
    assert hive.selected is None and not side.bee.isVisible()
    window.tabs.go(1)
    for number, page in ((1, window.stickers), (2, window.beequips)):
        window.collectables.tabs.go(number)
        QApplication.processEvents()
        grid = page.grid
        for box in (grid.places[0], grid.places[0], grid.places[0].translated(0, -30)):  # twice on the first icon, and once above it
            QTest.mouseClick(grid.viewport(), LEFT, pos=(box.topLeft() + QPointF(20, 20)).toPoint())
            assert grid.chosen == grid.items[0] and page.card.isVisible()
        misclick()
        QTest.mouseClick(page.shelf, LEFT, pos=QPoint(page.shelf.width() - 5, page.shelf.height() - 5))
        assert grid.chosen == grid.items[0] and page.card.isVisible()
        click(page.card, "close")
        assert grid.chosen is None and not page.card.isVisible()


def test_a_panel_never_gets_too_high(window):
    """Below it is at least as much room as above it, also for a bee with a lot of abilities."""
    window._on_row(PUPPY | {"Bee": "Digital"})
    side, room = window.side, window.clear.y()  # the board has the same room around everything
    for wide, high in ((940, 600), (1360, 1040), (1360, 800), (2500, 1400)):
        window.resize(wide, high)
        QApplication.processEvents()
        for show in ("bee", "beequip", "bee picker"):
            side.open((1, 8))
            side._with_beequip, side._choosing = show == "beequip", "bee" if show == "bee picker" else ""
            side.refresh()
            for card in (side.bee, side.beequip, side.pickers["bee"]):
                above, below = card.y() + room, side.height() - card.geometry().bottom() - 1 + room
                assert not card.isVisible() or below >= above, (show, wide, high)
                assert show != "bee" or card is not side.bee or high > 1100 or below == above, (wide, high)


def looks(window):
    """The buttons in the corner of the hive, with a * when you can click on it."""
    return [one.text() + "*" * one.isEnabled() for one in (window.clear, window.undo, window.load)]


def inspected(window, *rows):
    window._go()
    for row in rows:
        window._on_row(dict(row))
    window._on_finished("done", "", "")
    return window.hive.contents


def test_clear_undo_and_load_hive(window, make_window):
    """Undo takes back what you did, one by one. Also Clear and Load hive."""
    assert looks(window) == ["Clear", "Undo", "Load hive"]
    own = inspected(window, PUPPY, {"Row": 1, "Column": 1, "Locked": "yes"})
    assert looks(window) == ["Clear*", "Undo", "Load hive*"] and window.mine.hive == own  # the macro did that, and not you
    press(window.load)
    assert looks(window)[1] == "Undo"  # nothing is different
    window.hive.change((1, 8), Level=20)
    one = window.hive.contents
    window.hive.change((3, 3), Bee="Rage", Level=3)
    two = window.hive.contents
    press(window.clear)
    assert not window.hive.cells and not window.hive.locked and looks(window) == ["Clear", "Undo*", "Load hive*"]
    press(window.load)
    assert window.hive.contents == own and looks(window) == ["Clear*", "Undo*", "Load hive*"]
    seen = []
    while window.undo.isEnabled():
        press(window.undo)
        seen.append(window.hive.contents)
    assert seen == [hive.NOTHING, two, one, own] and looks(window) == ["Clear*", "Undo", "Load hive*"]
    press(window.load)
    window.hive.change((0, 0), Bee="Basic", Level=1)
    window.close()
    again = make_window()
    assert again.mine.hive == own and len(again.hive.cells) == 2 and looks(again) == ["Clear*", "Undo", "Load hive*"]
    press(again.load)
    assert again.hive.contents == own


def test_undo_what_you_clicked(window):
    """What one click does, or holding a button down, is one thing. The card of the bee stays open as long as there is one."""
    window._on_row(dict(PUPPY))
    window._replace(window.hive.contents)
    window._steps.clear()
    side, start = window.side, window.hive.contents
    click_cell(window, 1, 8)
    click(side.bee, "show")
    click(side.bee, "change")
    click(side.beequip, "beequip")
    click(side.pickers["beequip"], "Snowglobe")  # in place of the one that it had
    assert window.hive.cells[1, 8]["Beequip"] == "Snowglobe" and len(window._steps) == 1
    click(side.bee, "-level")
    side.bee._held = "-level"
    for _ in range(5):  # as long as you hold it
        side.bee.grab()
        side.bee._click_again()
    side.bee._again.stop()
    assert window.hive.cells[1, 8]["Level"] == 9 and len(window._steps) == 2
    click(side.bee, "type:level")
    side.bee._entry.setText("25")
    QTest.keyClick(side.bee._entry, Qt.Key.Key_Return)
    assert window.hive.cells[1, 8]["Level"] == 25 and len(window._steps) == 3
    press(window.undo)
    assert window.hive.cells[1, 8]["Level"] == 9 and side.bee.isVisible() and side.editing and side.values["Level"] == 9
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert window.hive.cells[1, 8]["Level"] == 15 and window.hive.cells[1, 8]["Beequip"] == "Snowglobe"
    window.tabs.go(1)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert len(window._steps) == 1  # there you don't see the hive
    window.tabs.go(0)
    press(window.undo)
    assert window.hive.contents == start and looks(window)[1] == "Undo"
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert window.hive.contents == start

    click_cell(window, 4, 4)
    click(side.pickers["bee"], "Rage")
    assert side.bee.isVisible() and (4, 4) in window.hive.cells
    press(window.undo)
    assert window.hive.contents == start and window.hive.selected is None and not side.bee.isVisible()  # that bee is gone
    click_cell(window, 1, 8)
    click(side.bee, "change")
    click(side.bee, "remove")
    assert not window.hive.cells
    press(window.undo)
    assert window.hive.contents == start


def test_the_last_20_things(window):
    for level in range(1, 26):
        window.hive.change((2, 2), Bee="Rage", Level=level)
    for level in range(24, 4, -1):
        press(window.undo)
        assert window.hive.cells[2, 2]["Level"] == level
    assert looks(window)[1] == "Undo"


def test_what_you_made_stays_after_inspect_hive(window):
    window.hive.change((2, 2), Bee="Rage", Level=3)
    window.hive.change((2, 3), Bee="Rad", Level=4)
    made = window.hive.contents
    own = inspected(window, PUPPY)
    assert set(own.cells) == {(1, 8)} and looks(window) == ["Clear*", "Undo*", "Load hive*"]
    press(window.undo)
    assert window.hive.contents == made
    press(window.undo)
    assert set(window.hive.cells) == {(2, 2)} and window.mine.hive == own


def test_the_buttons_fit(window):
    """Also in a narrow window. They are never on top of a bee."""
    for number in range(50):
        window.hive.change((number % 5, number // 5), Bee="Rage", Level=15)
    for size in ((940, 600), (940, 1100), (940, 1400), (1360, 1040), (2500, 700)):
        window.resize(*size)
        QApplication.processEvents()
        boxes = [one.geometry() for one in (window.clear, window.undo, window.load)]
        assert all(one.right() < other.left() < one.right() + 12 for one, other in zip(boxes, boxes[1:])) and len({one.y() for one in boxes}) == 1
        assert boxes[-1].right() < window.clear.parentWidget().width() - 10
        corner = window.hive.mapFrom(window.clear.parentWidget(), boxes[0].bottomLeft())
        assert all(window.hive.cell_at(QPointF(corner) + QPointF(x, -y)) is None for x in range(0, 300, 5) for y in range(0, 44, 4)), size


def test_a_run_that_stops_halfway(window):
    """Then your last hive is still there with Load hive."""
    before = inspected(window, PUPPY)
    window._go()
    assert looks(window) == ["Clear", "Undo", "Load hive"] and not window.side.isEnabled(), "nobody changes it while the macro fills it"
    click_cell(window, 4, 4)
    assert not window.side.pickers["bee"].isVisible()
    window._on_row(PUPPY | {"Row": 1, "Bee": "Rage"})
    window._on_finished("stopped", "", "")
    assert [bee["Bee"] for bee in window.hive.cells.values()] == ["Rage"] and looks(window) == ["Clear*", "Undo", "Load hive*"] and window.side.isEnabled()
    press(window.load)
    assert window.hive.contents == before


def test_the_tabs_inside_a_tab(window):
    """It's easy to see which one is which, also of the ones that aren't open. Every page has an edge in the colour of its tab, and
    inside of that all of them are the same."""
    apart = lambda one, other: sum(abs(a - b) for a, b in zip(one.getRgb(), other.getRgb()))
    for number, section, colours in (
        (1, window.collectables, theme.IN_COLLECTABLES), (2, window.character, theme.IN_CHARACTER), (3, window.shop.section, theme.IN_MARKET),
        (4, window.user, theme.IN_USER),
    ):  # fmt: skip
        assert section.tabs.colours == list(colours)
        window.tabs.go(number)
        for part, colour in enumerate(map(QColor, colours)):
            section.tabs.go(part)
            QApplication.processEvents()
            seen = section._panels[part].grab().toImage()
            ratio = seen.devicePixelRatio()
            assert seen.pixelColor(round(6 * ratio), round(60 * ratio)).name() == colour.name()
            assert seen.pixelColor(round(16 * ratio), round(60 * ratio)).name() == theme.INSIDE.lower()
            tabs, row = section.tabs, section.tabs.grab().toImage()
            shown = [row.pixelColor(round((tabs.place(i).left() + 20) * ratio), round((tabs.height() - 6) * ratio)) for i in range(len(colours))]
            assert shown[part].name() == colour.name() and all(apart(one, other) > 45 for one, other in combinations(shown, 2))
    assert all(apart(QColor(one), QColor(other)) > 40 for one, other in combinations(theme.TABS, 2))
    assert all(apart(QColor(one), QColor(other)) > 90 for one in theme.IN_USER for other in theme.IN_COLLECTABLES)  # both have Beequips and Stickers


def test_a_hive_with_locked_slots(window, make_window):
    slots = [6, 6, 5, 5, 5]
    window._go()
    window._on_step("Inspecting your hive", "Bee 1 of 27", 0.0)
    for column, high in enumerate(slots):
        for row in range(10 - high):
            window._on_row({"Row": row + 1, "Column": column + 1, "Locked": "yes"})
    window._on_row(dict(PUPPY))
    window._on_finished("done", "Finished inspecting your hive", "")
    assert len(window.hive.locked) == 50 - sum(slots) and set(window.hive.cells) == {(1, 8)}
    assert window.notice.lines == ("Finished inspecting your hive",) and window.notice.colour == theme.BLUE
    window.grab()
    window.close()
    again = make_window()
    assert len(again.hive.locked) == 50 - sum(slots) and again.hive.cells[1, 8]["Bee"] == "Puppy"


def test_no_bee_opens_by_itself(window, make_window):
    window._go()
    window._on_row(dict(PUPPY))
    window._on_finished("done", "Finished inspecting your hive", "")
    assert not window.side.bee.isVisible() and window.hive.selected is None
    window.close()
    again = make_window()
    assert again.hive.cells and not again.side.bee.isVisible() and again.hive.selected is None
    click_cell(again, 1, 8)
    assert again.side.bee.isVisible()


def test_the_bar_on_top_of_the_game(window):
    window._go()
    window._on_step("Going to your hive", "Walking to a free hive", None)
    assert window.overlay._part == 0 and not window.overlay._count
    window._on_step("Inspecting your hive", "14 / 50", 0.28)
    assert window.overlay._part == 0.28 and window.overlay._count == "14 / 50"
    for look in ("warning", "asking", "working", "paused", "done"):
        window.overlay._change(look)
        window.overlay.grab()
    window._on_paused()
    assert window.notice.lines[0] == "Paused"
    window._on_resumed()
    assert not window.notice.isVisible()
    window._on_finished("stopped", "Stopped.", "")
    assert not window.notice.isVisible()


def until(true, seconds=10):
    """Wait for something, also on a slow computer."""
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "it took too long"
        QTest.qWait(10)


def test_the_wait_before_it_starts(window, monkeypatch):
    """The macro starts a full second after the overlay went to the side."""
    moments = []
    monkeypatch.setattr(overlay, "FIRST", 0.2)
    monkeypatch.setattr(window._runner, "start", lambda macro: moments.append((time.monotonic(), macro)))
    window.overlay.moved.connect(lambda: moments.append((time.monotonic(), window.overlay._look)))
    press(window.go)
    assert window.overlay._look == "warning" and window.overlay.isVisible() and not moments
    until(lambda: len(moments) == 2)
    (moved, look), (started, macro) = moments
    assert look == "working" and macro is window._macro and started - moved > 0.99
    assert window._playing and window.overlay.isVisible() and not window._keys.isActive()


@pytest.mark.parametrize("look", ["warning", "working"])
@pytest.mark.parametrize("how", ["button", "key"])
def test_stop_while_it_waits(window, monkeypatch, look, how):
    """While the big warning shows, and in the second after that."""
    started = []
    monkeypatch.setattr(overlay, "FIRST", 60 if look == "warning" else 0.05)
    monkeypatch.setattr(window._runner, "start", started.append)
    window._soon.setInterval(60_000)
    press(window.go)
    until(lambda: window.overlay._look == look)
    assert window._playing
    if how == "button":
        press(window.go)
    else:
        window._game.stop_key = True
        until(lambda: not window._playing)
        window._game.stop_key = False
    assert not window._playing and not window.overlay.isVisible() and window.go.text() == "Inspect hive"
    assert not started and not window.notice.isVisible()
    assert not any(timer.isActive() for timer in (window._soon, window._keys, window.overlay._later))
    monkeypatch.setattr(overlay, "FIRST", 0.05)
    window._soon.setInterval(50)
    press(window.go)
    until(lambda: started)
    assert window._playing and window.go.text().startswith("Stop")


def test_roblox_becomes_full_screen(window, monkeypatch):
    """F11 does that. When it doesn't, you have to do it yourself, and then it goes on."""
    game, started = window._game, []
    monkeypatch.setattr(overlay, "FIRST", 0.05)
    monkeypatch.setattr(window._runner, "start", started.append)
    window._soon.setInterval(20)
    press(window.go)
    until(lambda: started)
    assert game.pressed == []  # it already was, and F11 would undo that
    window._on_finished("stopped", "Stopped.", "")

    game.full = False
    press(window.go)
    until(lambda: window.overlay._look == "asking")
    window.overlay.grab()
    QTest.qWait(600)
    assert game.pressed == ["f11"] and len(started) == 1 and window._playing
    game.full = True
    until(lambda: len(started) == 2)
    assert window.overlay._look == "working" and game.pressed == ["f11"]
    window._on_finished("done", "Done.", "")

    game.full = game.front = False  # Windows doesn't always put it in front
    press(window.go)
    until(lambda: window.overlay._look == "asking")
    assert game.pressed == ["f11"]
    game.front = True
    until(lambda: game.pressed == ["f11", "f11"])
    window._stop()
    assert not window._playing and not window.overlay.isVisible() and not window.overlay._later.isActive() and len(started) == 2


def test_the_bar_stays_on_the_game(window, monkeypatch):
    """Also when the game gets another size."""
    places = []
    monkeypatch.setattr(type(window._game), "cover", lambda self, widget, *place, hidden=True: places.append(place) or True)
    press(window.go)
    places.clear()
    monkeypatch.setattr(type(window._game), "area", lambda self: (0, 0, 3840, 2160))
    until(lambda: places)
    left, top, wide, high = places[-1]
    assert abs(left + wide / 2 - 1920) < 2 and abs(top + high / 2 - 1080) < 2
    window._stop()


def test_the_line_around_a_combo(window):
    """The corners of one cell, of a chain, and of a ring that also has an inner side."""
    hive = window.hive
    chain = frozenset({(3, 6), (2, 6), (2, 7)})
    ring = frozenset(next_to(2, 4))
    for wide in (300, 431, 642):
        hive.resize(wide, round(wide * 1.7))
        assert [len(loop) for loop in hive._around(frozenset({(1, 1)}))] == [6]
        assert [len(loop) for loop in hive._around(chain)] == [18]
        assert sorted(len(loop) for loop in hive._around(ring)) == [12, 24]


def test_a_new_version_slides_in(window, monkeypatch):
    """From the right, at 30% of the height. It comes from behind the line around the page, and stays inside of that."""
    done = []
    monkeypatch.setattr(window.updates, "install", lambda: done.append("install"))
    monkeypatch.setattr(update, "start_again", lambda: done.append("start again"))
    monkeypatch.setattr(QApplication, "quit", lambda: done.append("quit"))
    prompt, slide = window.prompt, window.prompt._slide
    line = lambda: window.pages.mapTo(window, window.pages.rect().topRight()).x() - 1  # the first pixel of it
    seen = lambda: prompt.x() + prompt.mask().boundingRect().right()  # as far as it shows
    assert not prompt.isVisible()
    window.updates.found = {"version": "0.02"}
    window._on_newer("0.02")
    assert prompt.isVisible() and prompt.x() == line() and prompt.lines == ["Version 0.02 is ready."]
    until(lambda: slide.state() == slide.State.Running and prompt.x() < line() - 20)
    assert seen() == line() - 1
    until(lambda: slide.state() == slide.State.Stopped)
    assert prompt.geometry().right() == line() - 15 and prompt.y() == round(window.height() * 0.3)
    window.resize(1100, 700)
    QApplication.processEvents()
    assert prompt.geometry().right() == line() - 15 and line() == 1100 - 14 - 2 and prompt.y() == 210
    press(prompt.button)
    window._on_updating(0.4)
    window.grab()
    assert prompt.part == 0.4 and "0.02" in prompt.lines[0] and not prompt.button.isVisible() and not window.go.isEnabled()
    window._on_not_updated("Put HiveHub.exe in another folder, such as Documents, and try again.")
    window.grab()
    assert len(prompt.lines) == 2 and prompt.button.isVisible() and window.go.isEnabled()
    assert prompt.rect().contains(prompt.button.geometry())
    assert prompt.mask().boundingRect().height() == prompt.height()  # all of it shows, also with more lines
    window._on_updated()
    assert done == ["install", "start again", "quit"]


def test_it_looks_for_a_new_version_when_you_come_back(window, monkeypatch):
    looks = []
    monkeypatch.setattr(window.updates, "look_now", lambda: looks.append(window.isActiveWindow()))
    other = QWidget()
    other.show()
    other.activateWindow()
    until(lambda: not window.isActiveWindow())
    assert not looks
    window.activateWindow()
    until(lambda: looks)
    assert looks == [True]


def test_put_the_new_version_away(window):
    window.updates.found = {"version": "0.02"}
    window._on_newer("0.02")
    until(lambda: window.prompt._slide.state() == window.prompt._slide.State.Stopped)
    QTest.mouseClick(window.prompt, LEFT, pos=window.prompt._cross().center().toPoint())
    until(lambda: not window.prompt.isVisible())
    window.resize(1200, 800)
    QApplication.processEvents()
    assert not window.prompt.isVisible()
    window._on_newer("0.03")
    assert window.prompt.isVisible() and window.prompt.lines == ["Version 0.03 is ready."]


def test_no_new_version_while_it_collects_data(window):
    window.updates.found = {"version": "0.02"}
    window._on_newer("0.02")
    window._go()
    assert not window.prompt.button.isEnabled()
    window._on_finished("stopped", "Stopped.", "")
    assert window.prompt.button.isEnabled()


def test_the_next_tabs_are_ready(window):
    """Shortly after the start their first cards are drawn, so that they are there right away when you open them."""
    window._on_row({"Book": {"Moai": 2}})
    window.tabs.go(0)
    pages = window.combos, window.stickers, window.beequips, window.your_beequips, window.your_stickers
    until(lambda: not window._ahead.isActive() and not any(page.grid._idle.isActive() for page in pages))
    for page, tabs, number in zip(pages, [window.collectables.tabs] * 3 + [window.user.tabs] * 2, (0, 1, 2, 0, 1)):
        before = dict(page.grid._drawn)
        assert not page.grid.isVisible() and bool(before) == bool(page.grid.items) == (page is not window.your_beequips)
        window.tabs.go(1 if tabs is window.collectables.tabs else 4)
        tabs.go(number)
        page.grid.grab()
        seen = [i for i, place in enumerate(page.grid.places) if place.top() < page.grid.viewport().height()]
        assert all(page.grid._drawn[page.grid.items[i], ""] is before[page.grid.items[i], ""] for i in seen)
        window.tabs.go(0)


def test_the_honey_graph(window, monkeypatch):
    """Your total honey, that goes down when you spend it."""
    honey = [300_000_000_000 + i * 20_000_000 - (5_000_000_000 if i >= 60 else 0) for i in range(100)]
    now = 1_798_460_000 + 99 * 30
    monkeypatch.setattr(time, "time", lambda: now + 5)
    for i, one in enumerate(honey):
        assert window._diary.add(one, now - 99 * 30 + i * 30)
    window.tabs.go(2)
    head, graph = window.honey.head.all, window.honey.graph
    assert list(head) == ["Total honey"] and head["Total honey"].value == f"{honey[-1]:,}"
    for period in range(4):
        window.honey.periods.go(period)
        graph._look(50)
        window.grab()
        assert [one for _, one in graph.points] == honey
        assert graph.steps[0] == 0 and graph.steps[-1] == 350_000_000_000
        assert graph.place(graph.points[0][0], 0).y() == graph._plot().bottom(), "it always starts at 0"
        assert graph.place(*max(graph.points, key=lambda point: point[1])).y() > graph._plot().top() + 10
    places = [graph.place(*point) for point in graph.points]
    assert all(b.y() < a.y() for a, b in zip(places[:59], places[1:60])) and places[60].y() > places[59].y()
    assert not [button for button in window.honey.findChildren(QPushButton) if button.isCheckable()]


def test_the_times_of_the_honey_graph(window, monkeypatch):
    """Every choice always shows that time: the last hour, the last 24 hours, 7 whole days, or everything since the first reading.
    The line ends at the time that it is now. Behind it is a bit of time that still has to come."""
    now = time.mktime((2026, 12, 29, 15, 14, 0, 0, 0, -1))
    first, written, graph = now - 41 * 3600, [], window.honey.graph
    readings = [(first + i * 30, 10**9 + i * 10**6) for i in range(20)] + [(now - 5 * 3600 + i * 30, 2 * 10**9 + i * 10**6) for i in range(20)]
    monkeypatch.setattr(time, "time", lambda: now)
    window.honey._readings[:] = readings
    window.resize(1360, 1000)
    window.tabs.go(2)
    monkeypatch.setattr(honey_tab, "write", lambda p, text, *_, **__: written.append(text))
    days = ["Wed 23 Dec", "Thu 24 Dec", "Fri 25 Dec", "Sat 26 Dec", "Sun 27 Dec", "Mon 28 Dec", "Tue 29 Dec"]
    midnight = now - 15 * 3600 - 14 * 60
    for period, start, amount, below in ((0, now - 3600, 0, "14:20"), (1, now - 86400, 20, "21:00"), (2, midnight - 6 * 86400, 40, days), (3, first, 40, days[-3:])):
        window.honey.periods.go(period)
        window.honey.refresh()
        written.clear()
        window.grab()
        assert (graph.start, graph.now, len(graph.points)) == (start, now, amount)
        assert graph.end == now + (now - start) / 6 and not graph._plot().contains(graph.place(graph.end + (now - start) * 0.01, 1))
        times = [text for text in written if ":" in text or "Dec" in text]
        assert times[: len(days)] == below if isinstance(below, list) else below in times and not any("Dec" in text for text in times)
        assert graph._runs[-1][-1] == (now, readings[-1][1]), "you still have it now"
        seen, tip, high = graph.grab().toImage(), graph.place(now, readings[-1][1]), graph.height()
        at = lambda right, up: seen.pixelColor(round(tip.x()) + right, round(high - 44 - (high - 70) * up)).name().upper()
        below_line = readings[-1][1] / graph.steps[-1] * 0.45
        assert abs((tip.x() - graph._plot().left()) / graph._plot().width() - 6 / 7) < 0.001
        assert seen.pixelColor(tip.toPoint()).name().upper() != theme.GOLD.upper(), "there is no ball at the end of the line"
        assert at(-12, below_line) != theme.CARD == at(12, below_line), "and nothing is behind it"
        assert graph._runs[0][0][0] == max(start, first), "the line comes in from the left"
    now = midnight + 8 * 60  # there is no room for the name of a day that only just is in the empty part
    window.honey.periods.go(2)
    window.honey.refresh()
    written.clear()
    window.grab()
    assert [text for text in written if "Dec" in text] == ["Wed 23 Dec", "Thu 24 Dec", "Fri 25 Dec", "Sat 26 Dec", "Sun 27 Dec", "Mon 28 Dec", "Tue 29 Dec"]
    for some in ([], [(now, 5)], [(now + 0.4, 5)], [(now - 1, 5), (now, 6)]):  # when you only just started
        window.honey._readings[:] = some
        for period in range(4):
            window.honey.periods.go(period)
            window.honey.refresh()
            window.grab()


def test_the_line_goes_on_while_you_look(window, monkeypatch):
    """Also when there is no new reading. And the reading that you look at stays the same one."""
    now = [time.time()]
    monkeypatch.setattr(time, "time", lambda: now[0])
    graph, tab = window.honey.graph, window.honey
    tab._readings[:] = [(now[0] - 3700 + i * 30, 10**9 + i * 10**6) for i in range(120)]
    window.resize(1360, 1000)
    window.tabs.go(2)
    tab.periods.go(0)
    QApplication.processEvents()
    assert tab._clock.isActive() and tab._clock.interval() == 3000 and graph.now == now[0]
    graph._look(40)
    seen = graph.points[40]
    now[0] += 1
    tab._go_on()
    assert graph.now == now[0] - 1  # that is less than one pixel
    now[0] += 60
    tab._go_on()
    assert graph.now == now[0] and graph.points[graph._at] == seen and graph._at < 40
    now[0] += 3600
    tab._go_on()
    assert graph._at is None
    window.tabs.go(0)
    assert not tab._clock.isActive()


def test_a_face_that_the_macro_did_not_know(window, make_window):
    """Then the bees that can wear a beequip come from the list."""
    scarf = {"Row": 7, "Column": 4, "Bee": "Rad", "Level": 15, "Beequip": "Warm Scarf"}
    window._on_row(dict(scarf))
    window._on_row({"Row": 7, "Column": 4, "OnlyFor": ["Basic", "Rad", "?", "Frosty", "Shy"], "Waxes": 2, "WaxKinds": ["Soft Wax", "Hard Wax, failed"]})
    bee = window.hive.cells[3, 6]
    assert bee["OnlyFor"] == ["Basic", "Rad", "Exhausted", "Frosty", "Shy"]
    window._save_hive()
    assert "Hard Wax, failed" in files.saved("hive")
    window.close()
    files.save("hive", json.dumps([scarf | {"OnlyFor": ["Basic", "?"], "Waxes": 1}]))
    again = make_window()
    assert again.hive.cells[3, 6]["OnlyFor"] == bee["OnlyFor"]
    click_cell(again, 3, 6)
    click(again.side.bee, "show")
    again.hive.change((3, 6), WaxKinds=["Soft Wax", "Hard Wax, failed", "Swirled Wax", "Caustic Wax", "Wax"], Waxes=5)
    again.grab()


def test_only_beequips_that_exist(window, make_window):
    window._on_row(PUPPY | {"Beequip": "Energy"})
    assert not window.hive.cells[1, 8]["Beequip"]
    files.save("hive", json.dumps([PUPPY | {"Beequip": "Energy"}, PUPPY | {"Row": 10}]))
    again = make_window()
    assert not again.hive.cells[1, 8]["Beequip"] and again.hive.cells[1, 9]["Beequip"] == "Reindeer Antlers"
