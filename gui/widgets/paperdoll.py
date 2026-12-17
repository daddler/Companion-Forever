"""
Die Charakteransicht der Sim-Seite (1.0.15): die Ausrüstungsplätze um
den Charakter, angeordnet wie im Charakterfenster des Spiels - links
Kopf bis Handgelenke, rechts Hände bis Schmuck, unten die Waffen.

Kein 3D-Modell und keine Symbole aus dem Spiel: beides ist Material von
Blizzard, liegt nicht als Datei vor und darf nicht ausgeliefert werden
(dieselbe Begründung wie `ClassAvatar`). In der Mitte steht deshalb das
Klassenwappen mit den Werten, die wowsims für diese Ausrüstung rechnet.
Hemd und Wappenrock fehlen: sie tragen keine Werte und stehen nicht in
der Sim-Anfrage.

Das Widget zeichnet nur, was ihm gegeben wird (`set_data`); was ein Platz
zeigt, rechnet die Seite. Ein Platz ohne Angabe ist „leer“, ein Wert
ohne Messung steht nicht da - nie eine 0.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from gui.theme import tokens
from gui.theme.fonts import font
from gui.theme.restyle import restyle
from gui.widgets.class_avatar import ClassAvatar


LEFT = ["HeadSlot", "NeckSlot", "ShoulderSlot", "BackSlot", "ChestSlot", "WristSlot"]
RIGHT = ["HandsSlot", "WaistSlot", "LegsSlot", "FeetSlot", "Finger0Slot", "Finger1Slot",
         "Trinket0Slot", "Trinket1Slot"]
BOTTOM = ["MainHandSlot", "SecondaryHandSlot", "RangedSlot"]

TILE_WIDTH = 236


def _label(role: str, color: str, wrap: bool = False) -> QLabel:
    label = QLabel("")
    label.setFont(font(role))
    label.setWordWrap(wrap)
    restyle(label, f"color:{color};background:transparent;border:none;")
    return label


class SlotTile(QFrame):
    """Ein Platz: Bezeichnung, Name in Qualitätsfarbe, Stufe/Verzauberung, Wert."""

    def __init__(self, slot: str, parent=None):
        super().__init__(parent)
        self.slot = slot
        self.setObjectName("slotTile")
        self.setFixedWidth(TILE_WIDTH)
        col = QVBoxLayout(self)
        col.setContentsMargins(10, 6, 10, 6)
        col.setSpacing(1)
        self.caption = _label("small", tokens.TEXT["faint"])
        self.name = _label("ui", tokens.TEXT["primary"])
        self.sub = _label("small", tokens.TEXT["muted"])
        self.value = _label("small", tokens.TEXT["secondary"])
        for w in (self.caption, self.name, self.sub, self.value):
            col.addWidget(w)
        self._edge = None
        self.set_info({})

    def set_info(self, info: dict):
        self.caption.setText(info.get("caption", ""))
        empty = not info.get("name")
        name = info.get("name") or "leer"
        metrics = self.name.fontMetrics()
        self.name.setText(metrics.elidedText(name, Qt.ElideRight, TILE_WIDTH - 24))
        color = info.get("color") or (tokens.TEXT["faint"] if empty else tokens.TEXT["primary"])
        restyle(self.name, f"color:{color};background:transparent;border:none;")
        self.sub.setText(metrics.elidedText(info.get("sub", ""), Qt.ElideRight, TILE_WIDTH - 24))
        self.sub.setVisible(bool(info.get("sub")))
        self.value.setText(info.get("value", ""))
        self.value.setVisible(bool(info.get("value")))
        self.setToolTip(info.get("tip", ""))
        edge = info.get("color") or tokens.BORDER["strong"]
        if edge != self._edge:
            self._edge = edge
            restyle(self, (
                f"QFrame#slotTile{{background:{tokens.SURFACE['raised']};"
                f"border:1px solid {tokens.BORDER['base']};border-left:3px solid {edge};"
                f"border-radius:{tokens.RADIUS['sm']}px;}}"
            ))


class PaperDoll(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tiles: dict[str, SlotTile] = {}
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)

        for row, slot in enumerate(LEFT):
            self.tiles[slot] = SlotTile(slot)
            grid.addWidget(self.tiles[slot], row, 0)
        for row, slot in enumerate(RIGHT):
            self.tiles[slot] = SlotTile(slot)
            grid.addWidget(self.tiles[slot], row, 2)

        self.center = QFrame()
        self.center.setObjectName("dollCenter")
        restyle(self.center, (
            f"QFrame#dollCenter{{background:{tokens.SURFACE['sunken']};"
            f"border:1px solid {tokens.BORDER['faint']};border-radius:{tokens.RADIUS['md']}px;}}"
        ))
        ccol = QVBoxLayout(self.center)
        ccol.setContentsMargins(16, 14, 16, 14)
        ccol.setSpacing(4)
        head = QHBoxLayout()
        self.avatar = ClassAvatar("", 64)
        head.addWidget(self.avatar, 0, Qt.AlignTop)
        names = QVBoxLayout()
        self.title = _label("card", tokens.TEXT["primary"])
        self.subtitle = _label("small", tokens.TEXT["muted"], wrap=True)
        names.addWidget(self.title)
        names.addWidget(self.subtitle)
        names.addStretch(1)
        head.addLayout(names, 1)
        ccol.addLayout(head)
        self.lines = _label("body", tokens.TEXT["secondary"], wrap=True)
        ccol.addWidget(self.lines)
        self.stats = QGridLayout()
        self.stats.setHorizontalSpacing(12)
        self.stats.setVerticalSpacing(1)
        ccol.addLayout(self.stats)
        self.foot = _label("small", tokens.TEXT["muted"], wrap=True)
        ccol.addWidget(self.foot)
        ccol.addStretch(1)
        grid.addWidget(self.center, 0, 1, len(RIGHT), 1)

        weapons = QHBoxLayout()
        weapons.addStretch(1)
        for slot in BOTTOM:
            self.tiles[slot] = SlotTile(slot)
            weapons.addWidget(self.tiles[slot])
        weapons.addStretch(1)
        grid.addLayout(weapons, len(RIGHT), 0, 1, 3)
        grid.setColumnStretch(1, 1)
        self._stat_labels: list[QLabel] = []

    def set_data(self, slots: dict, center: dict):
        """
        slots: {Platz: {"caption", "name", "color", "sub", "value", "tip"}}
        center: {"class", "title", "subtitle", "lines", "stats": [(Name, ohne, mit)], "foot"}
        """

        for slot, tile in self.tiles.items():
            tile.set_info(slots.get(slot) or {"caption": center.get("captions", {}).get(slot, slot)})
        self.avatar.setClass(center.get("class", ""))
        self.title.setText(center.get("title", ""))
        self.subtitle.setText(center.get("subtitle", ""))
        self.lines.setText("\n".join(center.get("lines") or []))
        self.lines.setVisible(bool(center.get("lines")))

        for label in self._stat_labels:
            self.stats.removeWidget(label)
            label.deleteLater()
        self._stat_labels = []
        rows = center.get("stats") or []
        if rows:
            for col, text in enumerate(("", "ohne Buffs", "im Kampf")):
                self._add_stat(text, 0, col, tokens.TEXT["faint"], right=col > 0)
        for i, (name, plain, final) in enumerate(rows, start=1):
            self._add_stat(name, i, 0, tokens.TEXT["secondary"])
            self._add_stat(plain, i, 1, tokens.TEXT["primary"], right=True)
            self._add_stat(final, i, 2, tokens.TEXT["primary"], right=True)
        self.foot.setText(center.get("foot", ""))
        self.foot.setVisible(bool(center.get("foot")))

    def _add_stat(self, text: str, row: int, col: int, color: str, right: bool = False):
        label = _label("small", color)
        label.setText(text)
        if right:
            label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.stats.addWidget(label, row, col)
        self._stat_labels.append(label)
