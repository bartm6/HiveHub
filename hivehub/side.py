"""The right side of the window: the card of the bee that you clicked, with its beequip, or a list to choose from."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme
from .cards import BeeCard, BeequipCard, Card
from .draw import as_list
from .facts import BEEQUIPS, BEES, HIGHEST, MUTATIONS, changed, known_mutation
from .hive import Hive
from .pickers import BeePicker, BeequipPicker, MutationPicker

GAP = 22  # between the two cards, at 150%
FULL = 1 / 1.5  # how big a card is at most
BELOW = 10  # the room between the buttons in the corner and the cards


class Side(QWidget):
    """Shows what the hive has in the selected cell, and puts back what you change."""

    def __init__(self, hive: Hive) -> None:
        super().__init__()
        self.hive = hive
        self.bee, self.beequip = BeeCard(self), BeequipCard(self)
        self.pickers: dict[str, Card] = {"bee": BeePicker(self), "mutation": MutationPicker(self), "beequip": BeequipPicker(self)}
        self._choosing = ""  # which of the lists is open
        self.editing = False  # whether the card shows its tab Edit
        self._with_beequip = False  # whether you clicked the beequip of the bee, to see its card too
        self._level = 15  # a new bee starts with the level that you used last
        self.above = 0  # how much room the buttons in the top right corner need
        self.source = "Inspect hive"  # the button to press for your own hive
        self.setMinimumWidth(300)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        hive.picked.connect(self._on_cell)
        hive.changed.connect(self.refresh)
        self.bee.clicked.connect(self._on_bee)
        self.bee.typed.connect(self._on_level)
        self.beequip.clicked.connect(self._on_beequip)
        self.beequip.typed.connect(self._on_bonus)
        self.pickers["bee"].clicked.connect(self._on_new_bee)
        self.pickers["mutation"].clicked.connect(self._on_new_mutation)
        self.pickers["beequip"].clicked.connect(self._on_new_beequip)

    # ---------------------------------------------------------- what is open

    @property
    def values(self) -> dict:
        return self.hive.cells.get(self.hive.selected, {})

    def open(self, cell: tuple[int, int] | None) -> None:
        """Show a cell of the hive, or nothing."""
        self.bee.stop_asking()  # what you were typing belongs to the bee before it
        self.beequip.stop_asking()
        self.hive.select(cell)
        self._with_beequip = False
        self._choosing = "bee" if cell and not self.values.get("Bee") else ""
        if cell is None:
            self.editing = False  # the next card starts with its tab Stats again
        self.refresh()

    def edit(self, on: bool) -> None:
        """Show the tab Edit of the card, or the tab Stats."""
        if on != self.editing:
            self.bee.stop_asking()
            self.beequip.stop_asking()
            self.editing = on
            self.refresh()

    def close_one(self) -> None:
        """Close what you opened last."""
        if self._choosing and self.values:
            self._choose("")
        elif self._with_beequip:
            self._show_beequip(False)
        else:
            self.open(None)

    def _show_beequip(self, on: bool) -> None:
        self._with_beequip = on
        self.refresh()

    def _choose(self, what: str) -> None:
        self._choosing = what
        self.refresh()

    def _change(self, **values) -> None:
        if self.values:
            self.hive.change(self.hive.selected, **values)

    def refresh(self) -> None:
        values, cell = self.values, self.hive.selected
        if cell is None or not values and self._choosing != "bee":
            self._choosing = ""
        shown = []
        if self._choosing:
            shown = [self.pickers[self._choosing]]
        elif values.get("Level"):
            shown = [self.bee, self.beequip] if self._with_beequip and values.get("Beequip") else [self.bee]
        combos = [(c.title, list(c.texts)) for c in self.hive.combos if cell in c.cells]
        for card in (self.bee, self.beequip, *self.pickers.values()):
            if card not in shown and card.isAncestorOf(self.focusWidget() or self):
                self.setFocus()  # otherwise a button at the bottom gets it
            if card in shown:
                card.put(values | {"Combos": combos, "Type": BEES.get(values.get("Bee"), "")})
            card.setVisible(card in shown)
        self.bee.changing = self.beequip.changing = self.editing
        self._arrange(shown)
        self.update()

    # ---------------------------------------------------------- places

    def resizeEvent(self, _) -> None:
        self.refresh()

    def _arrange(self, shown: list[Card]) -> None:
        """The cards start right below the buttons in the corner, and below them is at least as much room as above them. That is where the
        level of the hive is. The beequip is next to the bee, at the same height. Only in a window that is too narrow for that it's below
        the bee."""
        if not shown:
            return
        top = self.above + BELOW
        width, height = self.width() - 2, self.height() - 2 * top
        wide = [card.room()[0] for card in shown]
        beside = min(FULL, width / (sum(wide) + GAP * (len(shown) - 1)))
        sizes = [min(beside, height / card.room(height / beside)[1]) for card in shown]
        others = sum(GAP + card.room()[1] for card in shown[1:])  # so much is below the first one
        below = min(FULL, width / max(wide))
        below = min(below, height / (shown[0].room(height / below - others)[1] + others))
        x, y = 1.0, float(top)
        if min(sizes) >= below * 0.75:
            for card, one, k in zip(shown, wide, sizes):
                card.fit(k, x, y, height / k)
                x += one * k + GAP * beside
            return
        for card, one in zip(shown, wide):
            most = height / below - others
            card.fit(below, x + max(0, (wide[0] - one) * below), y, most)  # it lines up with the yellow panel of the bee
            y += (card.room(most)[1] + GAP) * below

    def paintEvent(self, _) -> None:
        if self._choosing or self.values.get("Level"):
            return
        p = QPainter(self)
        p.setPen(QColor(theme.INK))
        p.setFont(theme.font(20))
        words = f"Press {self.source} to see your own hive,\nor click a slot to fill it in yourself."
        if self.hive.cells:
            words = "Click a bee to see its card."
        p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, words)

    # ---------------------------------------------------------- what you click on

    def _on_cell(self, cell: tuple[int, int]) -> None:
        """The same one again changes nothing, so a double click doesn't close anything."""
        if cell != self.hive.selected or not (self._choosing or self.values):
            self.open(cell)

    def _on_bee(self, part: str) -> None:
        values = self.values
        if part == "close":
            self.open(None)
        elif part in ("stats", "change"):
            self.edit(part == "change")
        elif part == "show":
            self._show_beequip(not self._with_beequip)
        elif part in ("-level", "+level"):
            self._on_level("", str(int(values["Level"]) + (1 if part[0] == "+" else -1)))
        elif part == "type:level":
            self.bee.ask(part, str(values["Level"]))
        elif part == "gifted":
            self._change(Gifted="" if values.get("Gifted") else "yes")
        elif part in ("-mutation", "+mutation"):
            mutation = str(values["Mutation"])
            self._change(Mutation=changed(mutation, known_mutation(mutation, int(values["Level"])), 1 if part[0] == "+" else -1))
        elif part in ("mutation", "beequip"):
            self._choose(part)
        elif part == "other":
            self._choose("bee")
        elif part == "remove":
            cell = self.hive.selected
            self.open(None)
            self.hive.remove(cell)

    def _on_level(self, _, text: str) -> None:
        if text.isdigit():
            self._level = min(HIGHEST, max(1, int(text)))
            self._change(Level=self._level)

    def _on_beequip(self, part: str) -> None:
        bonuses, known = [str(bonus) for bonus in as_list(self.values.get("Modifiers"))], BEEQUIPS.get(self.values.get("Beequip"))
        name, _, rest = part.partition(":")
        if part == "close":
            self._show_beequip(False)
        elif part == "beequip":
            self._choose("beequip")
        elif part == "off":
            self._take_off()
        elif name == "stars":
            now = str(self.values.get("Potential", ""))
            self._change(Potential="0/5" if rest == "1" and now == "1/5" else f"{rest}/5")
        elif name == "type":
            self.beequip.ask(part, bonuses[int(rest.split(":")[1])], 24)
        elif name in ("-bonus", "+bonus", "drop", "add") and known:
            self._change(Modifiers=known.changed(bonuses, part))

    def _on_bonus(self, part: str, text: str) -> None:
        """You typed another amount. Only the number counts."""
        bonuses, known = [str(bonus) for bonus in as_list(self.values.get("Modifiers"))], BEEQUIPS.get(self.values.get("Beequip"))
        if known and text not in bonuses:
            self._change(Modifiers=known.changed(bonuses, part, text))

    # ---------------------------------------------------------- what you choose from a list

    def _on_new_bee(self, bee: str) -> None:
        if bee == "close":
            self.close_one()
            return
        cell, before = self.hive.selected, self.values
        self._choosing = ""
        if before.get("Bee") == bee:
            self.refresh()
            return
        # the bond belonged to the bee before it
        kept = {k: before[k] for k in ("Level", "Gifted", "Mutation") if before.get(k)}
        new = {"Level": self._level, "Gifted": "", "Mutation": ""} | kept | {"Bee": bee}
        self.editing = True  # there is no bond of it, but you can choose its level and the rest
        self.hive.fill({**self.hive.without_combos(cell), cell: new}, {cell})

    def _on_new_mutation(self, number: str) -> None:
        self._choosing = ""
        if number == "close":
            self.refresh()
        else:
            self._change(Mutation="" if number == "none" else MUTATIONS[int(number)].text())

    def _on_new_beequip(self, name: str) -> None:
        self._choosing = ""
        if name == "close" or name == self.values.get("Beequip"):
            self.refresh()
            return
        new = BEEQUIPS[name]
        self._with_beequip = True
        self._wear(
            Beequip=name, BeequipLevel=new.level, BeequipColor=new.color, BeequipLimit=new.limit, Potential="5/5",
            BeequipTag="Beesmas" if new.beesmas else "", OnlyFor=list(new.bees), Needs=new.needs, Modifiers=new.complete([]),
        )  # fmt: skip

    def _take_off(self) -> None:
        self._with_beequip = False
        self._wear()

    def _wear(self, **beequip) -> None:
        """Give the bee this one, or nothing, in place of the beequip that it has."""
        cell = self.hive.selected
        about = ("Beequip", "Potential", "OnlyFor", "Needs", "Modifiers", "Waxes", "WaxKinds")
        rest = {k: v for k, v in self.values.items() if not k.startswith("Beequip") and k not in about}
        self.hive.fill({**self.hive.cells, cell: rest | beequip}, {cell})
