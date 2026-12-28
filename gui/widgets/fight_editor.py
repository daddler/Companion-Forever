"""
Der eigene Kampf im Einzelnen (1.9.0): Gegner, Gruppe, Buffs, Verbrauchsgüter.

Wunsch: einstellen können, was man auch bei wowsims einstellt - aber so,
dass man es versteht. Deshalb beginnt es mit der Frage, wer dabei ist:
eine Klasse anzuklicken schaltet ein, was sie dieser Rolle mitbringt; jede
Zeile darunter zeigt ihre Buffs und lässt sie einzeln ändern.

Welche Buffs es gibt und welche Gegenstände zur Wahl stehen, sagt
core/sim/options.py. Dieses Widget hält nur die Auswahl.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.sim import bosses
from core.sim import fight as sim_fight
from core.sim import names as sim_names
from core.sim import options
from gui.theme import tokens
from gui.theme.fonts import font
from gui.theme.theme_manager import theme
from gui.theme.wow_colors import class_color
from gui.widgets.eyebrow import eyebrow_label
from gui.widgets.flow_layout import FlowLayout
from gui.widgets.icon_store import draw_icon, icon_store

CHIP_H = 28
OWNER_W = 118
GROUP_MAX = 5               # so viele passen in einen Dungeon


def owner_color(owner: str) -> str:
    return class_color(owner.title()) if owner in options.OWNERS else tokens.TEXT["secondary"]


class OptionChip(QAbstractButton):
    """Ein Schalter mit Symbol und Namen; an = Farbe der Klasse, aus = gedämpft."""

    def __init__(self, text: str, icon: str = "", color: str = "", parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._icon = icon
        self._color = color
        if icon:
            icon_store().changed.connect(self.update)

    def sizeHint(self) -> QSize:
        width = QFontMetrics(font("small")).horizontalAdvance(self.text())
        return QSize(width + (20 + 6 if self._icon else 0) + 20, CHIP_H)

    minimumSizeHint = sizeHint

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        on, usable = self.isChecked(), self.isEnabled()
        color = self._color or theme().accent_base()
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if on:
            fill, edge = tokens.mix(color, tokens.SURFACE["card"], 0.18), tokens.mix(color, tokens.SURFACE["card"], 0.62)
        else:
            fill = tokens.SURFACE["raised"] if self.underMouse() and usable else tokens.SURFACE["sunken"]
            edge = tokens.mix(tokens.TEXT["muted"], tokens.SURFACE["card"], 0.30)
        if self.hasFocus():
            edge = theme().accent_base()
        painter.setPen(QPen(QColor(edge), 1.0))
        painter.setBrush(QColor(fill))
        painter.drawRoundedRect(rect, 7, 7)
        left = 10.0
        if self._icon:
            painter.setOpacity(1.0 if on else 0.55)
            draw_icon(painter, QRectF(6, (self.height() - 18) / 2, 18, 18), self._icon, self.text())
            painter.setOpacity(1.0)
            left = 30.0
        painter.setFont(font("small"))
        ink = tokens.TEXT["primary"] if on else tokens.TEXT["secondary"] if usable else tokens.TEXT["faint"]
        painter.setPen(QColor(ink))
        painter.drawText(QRectF(left, 0, self.width() - left, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()


def _muted(text: str = "", wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setFont(font("small"))
    label.setStyleSheet(f"color:{tokens.TEXT['muted']};background:transparent;")
    label.setWordWrap(wrap)
    return label


class FightEditor(QWidget):

    changed = Signal()

    resetRequested = Signal()

    saveRequested = Signal()

    deleteRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fight = sim_fight.Fight()
        self._template = None
        self._own = ""
        self._loading = False
        self._chips: dict[str, OptionChip] = {}
        self._owners: dict[str, OptionChip] = {}
        self._rows: dict[str, tuple] = {}
        self._combos: dict[str, tuple] = {}
        self._extras: dict[str, OptionChip] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        root.setSpacing(10)
        self._build_enemy(root)
        self._build_group(root)
        self._build_consumes(root)

    # -------------------------------------------------- Aufbau

    def _build_enemy(self, root):
        head = QHBoxLayout()
        head.addWidget(eyebrow_label("Gegner"))
        head.addStretch(1)
        self.reset_button = QPushButton("Zurücksetzen")
        self.reset_button.setObjectName("secondary")
        self.reset_button.setCursor(Qt.PointingHandCursor)
        self.reset_button.clicked.connect(self.resetRequested)
        self.save_button = QPushButton("Speichern unter …")
        self.save_button.setObjectName("secondary")
        self.save_button.setCursor(Qt.PointingHandCursor)
        self.save_button.setToolTip("Merkt diesen Kampf unter einem eigenen Namen. Er steht dann oben in der Auswahl.")
        self.save_button.clicked.connect(self.saveRequested)
        self.delete_button = QPushButton("Löschen")
        self.delete_button.setObjectName("secondary")
        self.delete_button.setCursor(Qt.PointingHandCursor)
        self.delete_button.setToolTip("Löscht diesen gespeicherten Kampf. Fertige Sims bleiben.")
        self.delete_button.clicked.connect(self.deleteRequested)
        for button in (self.delete_button, self.reset_button, self.save_button):
            head.addWidget(button)
        root.addLayout(head)

        self.boss_row = QWidget()
        line = QHBoxLayout(self.boss_row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        self.raid_box = QComboBox()
        for key, name in bosses.choices():
            self.raid_box.addItem(name, key)
        self.boss_box = QComboBox()
        self.boss_box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.boss_box.setMinimumContentsLength(28)
        line.addWidget(self.raid_box)
        line.addWidget(self.boss_box)
        line.addStretch(1)
        root.addWidget(self.boss_row)
        self.raid_box.currentIndexChanged.connect(self._on_raid)
        self.boss_box.currentIndexChanged.connect(self._on_boss)

        self.note = _muted(wrap=True)
        root.addWidget(self.note)

        line = QHBoxLayout()
        line.setSpacing(8)
        self.duration_box = QComboBox()
        for sec in sim_fight.DURATIONS:
            self.duration_box.addItem(sim_fight._minutes(sec), sec)
        self.duration_box.setToolTip("Wie lange der Kampf dauert. Kurze Kämpfe: Abklingzeiten und Pull zählen mehr.")
        self.targets_box = QSpinBox()
        self.targets_box.setRange(1, sim_fight.MAX_TARGETS)
        self.targets_box.setSuffix(" Ziel(e)")
        self.targets_box.setToolTip(
            "Wie viele Gegner gleichzeitig. Ob die Rotation mehrere Ziele nutzt (Wirbelwind, "
            "Salve …), entscheidet die Vorlage von wowsims. Tanks rechnen immer mit einem.")
        self.level_box = QComboBox()
        for lvl in sim_fight.LEVELS:
            self.level_box.addItem(f"Stufe {lvl}" + (" (Schlachtzugboss)" if lvl == 63 else ""), lvl)
        self.level_box.setToolTip("Je höher das Ziel, desto öfter verfehlst du – Trefferwertung zählt mehr.")
        self.mob_box = QComboBox()
        for key, label in sim_fight.MOBS:
            self.mob_box.addItem(label if key else "Art wie die Vorlage", key)
        self.mob_box.setToolTip("Zählt für alles, was nur gegen manche Gegner wirkt – etwa gegen Untote oder Dämonen.")
        for w in (self.duration_box, self.targets_box, self.level_box, self.mob_box):
            line.addWidget(w)
        line.addStretch(1)
        root.addLayout(line)
        self.duration_box.currentIndexChanged.connect(self._on_enemy)
        self.level_box.currentIndexChanged.connect(self._on_enemy)
        self.mob_box.currentIndexChanged.connect(self._on_enemy)
        self.targets_box.valueChanged.connect(self._on_enemy)

    def _build_group(self, root):
        self.group_head = eyebrow_label("Wer ist dabei?")
        root.addWidget(self.group_head)
        box = QWidget()
        flow = FlowLayout(box)
        for owner in options.OWNERS:
            chip = OptionChip(options.OWNER_LABELS[owner], color=owner_color(owner))
            chip.setProperty("owner", owner)
            chip.clicked.connect(self._on_owner)
            flow.addWidget(chip)
            self._owners[owner] = chip
        root.addWidget(box)

        self.count_label = eyebrow_label("Buffs und Debuffs")
        root.addWidget(self.count_label)
        grid = QWidget()
        rows = QVBoxLayout(grid)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(6)
        for owner in (*options.OWNERS, options.CAMP, options.ITEM):
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(8)
            label = QLabel(options.OWNER_LABELS[owner])
            label.setFont(font("small"))
            label.setStyleSheet(f"color:{owner_color(owner)};background:transparent;")
            label.setFixedSize(OWNER_W, CHIP_H)
            line.addWidget(label, 0, Qt.AlignTop)
            holder = QWidget()
            policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            policy.setHeightForWidth(True)
            holder.setSizePolicy(policy)
            flow = FlowLayout(holder)
            for buff in options.of(owner):
                chip = OptionChip(buff.label, buff.icon or "inv_misc_questionmark", owner_color(owner)
                                  if owner in options.OWNERS else "")
                chip.setToolTip(buff.hint)
                chip.setProperty("buff", buff.key)
                chip.clicked.connect(self._on_buff)
                flow.addWidget(chip)
                self._chips[buff.key] = chip
            line.addWidget(holder, 1)
            rows.addWidget(row)
            self._rows[owner] = (row, label)
        root.addWidget(grid)
        self.group_note = _muted(
            "Lager und Gegenstände gelten nur, wenn jemand sie wirklich hat. Was wegen eines stärkeren Buffs "
            "nicht zählt, rechnet wowsims von selbst nicht doppelt – der Tooltip nennt es.", wrap=True)
        root.addWidget(self.group_note)

    def _build_consumes(self, root):
        self.consumables_box = QCheckBox("Verbrauchsgüter")
        self.consumables_box.setToolTip("Zur Wahl steht, was wowsims in seinen Vorlagen für deine Rolle verwendet.")
        self.consumables_box.toggled.connect(self._on_enemy)
        root.addWidget(self.consumables_box)
        self.consume_area = QWidget()
        col = QVBoxLayout(self.consume_area)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        self._consume_grid = QGridLayout()
        self._consume_grid.setHorizontalSpacing(12)
        self._consume_grid.setVerticalSpacing(8)
        for i, (field, label, _own) in enumerate(options.CONSUMES):
            name, box = _muted(label), QComboBox()
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(16)
            box.setProperty("field", field)
            box.currentIndexChanged.connect(self._on_consume)
            self._combos[field] = (name, box)
        for column in (1, 3):
            self._consume_grid.setColumnStretch(column, 1)
        col.addLayout(self._consume_grid)
        self._lists = {}
        for field, label in options.CONSUME_LISTS:
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(8)
            name = _muted(label)
            name.setFixedSize(OWNER_W, CHIP_H)
            line.addWidget(name, 0, Qt.AlignTop)
            holder = QWidget()
            policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            policy.setHeightForWidth(True)
            holder.setSizePolicy(policy)
            line.addWidget(holder, 1)
            col.addWidget(row)
            self._lists[field] = (row, FlowLayout(holder))
        root.addWidget(self.consume_area)

    # -------------------------------------------------- Zustand

    def load(self, fight, template, own: str):
        """`own`: Klasse des Charakters ("MAGE") - im Dungeon immer dabei."""

        self._loading = True
        self._fight = sim_fight.Fight.from_dict(fight.as_dict())
        f = self._fight
        f.picks = options.ordered(f.picks or [])
        f.consumes = dict(options.consumes_of(template), **(f.consumes or {}))
        f.group = [g for g in f.group or options.owners_of(f.picks) if g in options.OWNERS]
        self._template, self._own = template, own
        self._show_enemy()
        self._fill_consumes()
        self._loading = False
        self._sync()

    def _show_enemy(self):
        """Gegner, Dauer und Erklärung in die Felder."""

        f = self._fight
        boss = f.kind == sim_fight.BOSS
        self.boss_row.setVisible(boss)
        if boss:
            raid, chosen = bosses.find(f.boss)
            raid = raid or bosses.RAIDS[0]
            self.raid_box.setCurrentIndex(max(0, self.raid_box.findData(raid.id)))
            self._fill_bosses(raid, chosen)
        i = self.duration_box.findData(f.duration)
        if i < 0:
            self.duration_box.addItem(sim_fight._minutes(f.duration), f.duration)
            i = self.duration_box.count() - 1
        self.duration_box.setCurrentIndex(i)
        self.targets_box.setValue(f.targets)
        self.level_box.setCurrentIndex(max(0, self.level_box.findData(f.level)))
        self.mob_box.setCurrentIndex(max(0, self.mob_box.findData(f.mob)))
        self.consumables_box.setChecked(f.consumables)
        self.note.setText(
            bosses.note_of(f.boss) if boss else sim_fight.DUNGEON_NOTE if f.kind == sim_fight.DUNGEON else
            "Beginnt mit den Werten der Schlachtzugvorlage. Alles lässt sich einzeln ändern.")
        self.reset_button.setVisible(not f.name)
        self.delete_button.setVisible(bool(f.name))

    def _fill_bosses(self, raid, chosen):
        self.boss_box.blockSignals(True)
        self.boss_box.clear()
        if len(raid.bosses) > 1:
            self.boss_box.addItem("Alle Bosse (Mitte)", raid.id)
        for boss in raid.bosses:
            self.boss_box.addItem(boss.name, f"{raid.id}/{boss.id}")
        self.boss_box.setCurrentIndex(max(0, self.boss_box.findData(f"{raid.id}/{chosen.id}" if chosen else raid.id)))
        self.boss_box.setEnabled(self.boss_box.count() > 1)
        self.boss_box.blockSignals(False)

    def fight(self):
        return sim_fight.Fight.from_dict(self._fight.as_dict())

    def _fill_consumes(self):
        while self._consume_grid.count():
            self._consume_grid.takeAt(0)
        shown = 0
        for field, _label, _own in options.CONSUMES:
            name, box = self._combos[field]
            choices = options.choices(field, self._template)
            current = int(self._fight.consumes.get(field) or 0)
            if current and current not in choices:
                choices.append(current)
            choices = [n for n in choices if options.item_label(n)]
            name.setVisible(bool(choices))
            box.setVisible(bool(choices))
            box.blockSignals(True)
            box.clear()
            box.addItem("–", 0)
            for number in choices:
                box.addItem(options.item_label(number), number)
            box.setCurrentIndex(max(0, box.findData(current)))
            box.blockSignals(False)
            if choices:
                row, column = divmod(shown, 2)
                self._consume_grid.addWidget(name, row, column * 2)
                self._consume_grid.addWidget(box, row, column * 2 + 1)
                shown += 1
        for chip in self._extras.values():
            chip.setParent(None)
            chip.deleteLater()
        self._extras = {}
        for field, (row, flow) in self._lists.items():
            while flow.count():
                flow.takeAt(0)
            numbers = list(dict.fromkeys(options.choices(field, self._template) + self._fight.consumes.get(field, [])))
            for number in (n for n in numbers if options.item_label(n)):
                chip = OptionChip(options.item_label(number), sim_names.item_icon(number) or "inv_misc_questionmark")
                chip.setProperty("field", field)
                chip.setProperty("number", number)
                chip.clicked.connect(self._on_extra)
                flow.addWidget(chip)
                chip.show()
                self._extras[f"{field}:{number}"] = chip
            row.setVisible(flow.count() > 0)

    def _sync(self):
        """Schalter und Zeilen nach der Auswahl zeichnen."""

        f = self._fight
        dungeon = f.kind == sim_fight.DUNGEON
        present = set(f.group or [])
        full = dungeon and len(present) >= GROUP_MAX
        self.group_head.setText("WER IST IN DEINER GRUPPE?" if dungeon else "WER IST DABEI?")
        for owner, chip in self._owners.items():
            chip.setChecked(owner in present)
            fixed = dungeon and owner == self._own
            chip.setEnabled(not fixed and not (full and owner not in present))
            chip.setToolTip("Das bist du." if fixed else "Die Gruppe ist voll." if not chip.isEnabled()
                            else "Klick: dabei oder nicht. Schaltet ein, was die Klasse deiner Rolle mitbringt.")
        for owner, (row, _label) in self._rows.items():
            row.setVisible(owner in present or owner not in options.OWNERS)
        chosen = set(f.picks)
        resists = self._resists()
        for key, chip in self._chips.items():
            chip.setChecked(key in chosen)
            if key in options.RESISTS:
                chip.setVisible(resists or key in chosen)
        self.count_label.setText(("Buffs und Debuffs · " + sim_fight.count_text(f.picks)).upper())
        self.consume_area.setVisible(f.consumables)
        for key, chip in self._extras.items():
            chip.setChecked(int(chip.property("number")) in f.consumes.get(chip.property("field"), []))
        self.updateGeometry()

    def _done(self):
        self._sync()
        self.changed.emit()

    def _resists(self) -> bool:
        """Zählen Widerstände hier? Nur beim Tank gegen einen nachgebildeten Boss."""

        boss = bosses.find(self._fight.boss)[1] if self._fight.kind == sim_fight.BOSS else None
        return bool(boss and boss.resists) and options.role_of(self._template) == options.TANK

    # -------------------------------------------------- Bedienung

    def _on_raid(self, *_args):
        if self._loading:
            return
        raid = bosses.raid(self.raid_box.currentData())
        self._set_boss(raid.id if len(raid.bosses) > 1 else f"{raid.id}/{raid.bosses[0].id}")

    def _on_boss(self, *_args):
        if not self._loading and self.boss_box.currentData():
            self._set_boss(self.boss_box.currentData())

    def _set_boss(self, key: str):
        sim_fight.set_boss(self._fight, key)
        self._loading = True
        self._show_enemy()
        self._loading = False
        self._done()

    def _on_enemy(self, *_args):
        if self._loading:
            return
        f = self._fight
        f.duration = int(self.duration_box.currentData() or f.duration)
        f.targets = int(self.targets_box.value())
        f.level = int(self.level_box.currentData() or f.level)
        f.mob = self.mob_box.currentData() or ""
        f.consumables = self.consumables_box.isChecked()
        self._done()

    def _on_owner(self, checked: bool):
        owner, f = self.sender().property("owner"), self._fight
        role = options.role_of(self._template)
        if checked:
            f.group = [o for o in options.OWNERS if o in f.group or o == owner]
            f.picks = options.join(f.picks, owner, role)
        else:
            f.group = [o for o in f.group if o != owner]
            f.picks = options.leave(f.picks, owner)
        self._done()

    def _on_buff(self, checked: bool):
        f = self._fight
        f.picks = options.toggle(f.picks, self.sender().property("buff"), checked, f.kind == sim_fight.DUNGEON)
        self._done()

    def _on_consume(self, *_args):
        if self._loading:
            return
        box = self.sender()
        self._fight.consumes[box.property("field")] = int(box.currentData() or 0)
        self._done()

    def _on_extra(self, checked: bool):
        chip, consumes = self.sender(), self._fight.consumes
        field, number = chip.property("field"), int(chip.property("number"))
        have = [n for n in consumes.get(field, []) if n != number]
        consumes[field] = have + [number] if checked else have
        self._done()
