"""
Ansicht „Verzauberungen“ der Sim-Seite (1.9.0): je Platz, was angelegt ist,
was am meisten bringt und wie viel - aufgeklappt alle gemessenen.

Zeichnet nur; gerechnet wird in core/sim/enchant_run.py.
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
)

from core.sim import enchant_run, enchants
from core.sim.history import SLOT_LABELS
from gui.pages.professions import muted_label, style_tree
from gui.theme import tokens
from gui.widgets.card import Card
from gui.widgets.eyebrow import eyebrow_label

METRIC_TEXT = {"dps": "Schaden", "hps": "Heilung", "tps": "Bedrohung", "dtps": "erlittenem Schaden"}

INTRO = ("Jede Verzauberung einzeln, mit deiner Ausrüstung, deinen Talenten und dem Kampf von oben. Zur Wahl steht, "
         "was es im Spiel schon gibt und was deine Klasse tragen kann. Was sie kostet, weiß der Sim nicht.")


def percent(value: float) -> str:
    return f"{value:+.1f} %".replace(".", ",").replace("-", "−")


class EnchantView(Card):

    measureRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rec = None
        self._tank = False

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(eyebrow_label("WELCHE VERZAUBERUNG BRINGT AM MEISTEN?"), 1)
        self.metric_box = QComboBox()
        self.metric_box.addItem("nach Bedrohung", "tps")
        self.metric_box.addItem("nach erlittenem Schaden", "dtps")
        self.metric_box.setToolTip("Als Tank zählt beides – gemessen wird immer eins.")
        head.addWidget(self.metric_box)
        self.button = QPushButton("Verzauberungen messen")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self._on_measure)
        head.addWidget(self.button)
        self.root.addLayout(head)

        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setStyleSheet(f"color:{tokens.TEXT['secondary']};background:transparent;")
        self.addWidget(self.summary)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Platz", "Verzauberung", "Unterschied", "Woher"])
        self.tree.setRootIsDecorated(True)
        style_tree(self.tree)
        bar = self.tree.header()
        bar.setStretchLastSection(False)
        bar.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        bar.setSectionResizeMode(1, QHeaderView.Stretch)
        bar.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        bar.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tree.itemExpanded.connect(self._fit)
        self.tree.itemCollapsed.connect(self._fit)
        self.addWidget(self.tree)

        self.note = muted_label()
        self.note.setWordWrap(True)
        self.addWidget(self.note)
        self.show_record(None)

    # --------------------------------------------------

    def _on_measure(self, _checked: bool = False):
        self.measureRequested.emit(self.metric_box.currentData() if self._tank else "")

    def set_state(self, enabled: bool, tank: bool):
        self._tank = tank
        self.button.setEnabled(enabled)
        self.metric_box.setVisible(tank)
        self.metric_box.setEnabled(enabled)

    def show_record(self, rec: dict | None, request=None):
        self._rec = rec
        self.tree.clear()
        self.tree.setVisible(bool(rec))
        if not rec:
            self.summary.setText(INTRO)
            self.note.setText("Dauert je nach Rechner meist eine halbe bis drei Minuten.")
            return
        if rec.get("tank"):
            self.metric_box.setCurrentIndex(max(0, self.metric_box.findData(rec.get("metric"))))
        when = time.strftime("%d.%m. %H:%M", time.localtime(rec.get("at") or 0))
        self.summary.setText(f"Gemessen am {when} nach {METRIC_TEXT.get(rec.get('metric'), 'Schaden')} · "
                             f"{rec.get('fightText') or rec.get('title') or ''}")
        changed = set(enchant_run.changed_slots(rec, request)) if request is not None else set()
        for slot in enchants.SLOT_ORDER:
            info = rec["slots"].get(slot)
            if info:
                self.tree.addTopLevelItem(self._slot_item(slot, info, slot in changed))
        lines = ["Das Plus gilt je Platz gegenüber dem, was jetzt drauf ist; mehrere zusammen bringen nicht genau die Summe."]
        if rec.get("metric") == "dtps":
            lines.insert(0, "Plus heißt hier: weniger erlittener Schaden.")
        elif rec.get("metric") == "tps":
            lines.insert(0, "Gemessen ist nur Bedrohung – was dich länger leben lässt, zählt hier nicht.")
        if changed:
            lines.append("Du trägst inzwischen etwas anderes an: "
                         + ", ".join(SLOT_LABELS.get(s, s) for s in enchants.SLOT_ORDER if s in changed)
                         + ". Dort gilt die Messung nicht mehr – neu messen.")
        self.note.setText(" ".join(lines))
        self._fit()

    def _slot_item(self, slot: str, info: dict, changed: bool) -> QTreeWidgetItem:
        kind, best = enchants.verdict(info)
        now = next((r for r in info["rows"] if r.get("now")), None)
        have = now["label"] if now else "ohne"
        if kind in ("better", "none"):
            text, gain, tone = f"{have}  →  {best['label']}", percent(best["pct"]), tokens.STATE_TEXT["ok"]
        elif kind == "best":
            text, gain, tone = f"{have} – nichts messbar Besseres", "", tokens.TEXT["secondary"]
        else:
            text, gain, tone = f"{have} – kein messbarer Unterschied", "", tokens.TEXT["muted"]
        item = QTreeWidgetItem([SLOT_LABELS.get(slot, slot), text, gain, (best or {}).get("origin", "") if gain else ""])
        item.setData(0, Qt.UserRole, slot)
        item.setForeground(1, QColor(tokens.TEXT["muted"] if changed else tokens.TEXT["primary"]))
        item.setForeground(2, QColor(tokens.TEXT["muted"] if changed else tone))
        flat = 0
        for row in info["rows"]:
            if not row.get("now") and not enchants.clear(row):
                flat += 1
                continue
            child = QTreeWidgetItem([
                "jetzt" if row.get("now") else "",
                row["label"] + (f" ({row['note']})" if row.get("note") else ""),
                "–" if row.get("now") else percent(row["pct"]), row.get("origin", "")])
            child.setToolTip(2, "" if row.get("now") else f"Unsicherheit ± {row['se']:.1f} %".replace(".", ","))
            if not row.get("now"):
                child.setForeground(2, QColor(tokens.STATE_TEXT["ok" if row["pct"] > 0 else "error"]))
            item.addChild(child)
        if flat:
            child = QTreeWidgetItem(["", f"{flat} weitere ohne messbaren Unterschied" if item.childCount()
                                     else f"{flat} gemessen, alle ohne Unterschied", "", ""])
            child.setForeground(1, QColor(tokens.TEXT["muted"]))
            item.addChild(child)
        return item

    def _fit(self, *_args):
        """So hoch wie die sichtbaren Zeilen - die Seite rollt, nicht der Baum."""

        tree = self.tree
        rows = tree.topLevelItemCount()
        for i in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(i)
            rows += item.childCount() if item.isExpanded() else 0
        tree.ensurePolished()
        height = tree.sizeHintForRow(0) if rows else 0
        height = height if height > 0 else tree.fontMetrics().height() + 8
        tree.setFixedHeight(tree.header().sizeHint().height() + height * max(rows, 1) + 8)
        tree.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
