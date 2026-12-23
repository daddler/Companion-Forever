"""
Der Kopf der Sim-Seite (1.8.0): wer, was dabei herauskam und wie es sich
gegenüber dem letzten vergleichbaren Lauf verändert hat - auf einen Blick,
in der Farbe der Klasse.

Zeichnet nur, was `set_data` bekommt. Eine Kennzahl ohne Messung steht als
„–“ da, nie als 0.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from gui.theme import tokens
from gui.theme.fonts import font
from gui.theme.restyle import restyle
from gui.theme.wow_colors import class_color, class_icon
from gui.widgets.class_avatar import ClassAvatar
from gui.widgets.paperdoll import ElidedLabel
from gui.widgets.sparkline import Sparkline


TONES = {"good": tokens.STATE_TEXT["ok"], "bad": tokens.STATE_TEXT["error"], "warn": tokens.STATE_TEXT["warn"]}


def _label(role: str, color: str) -> QLabel:
    label = QLabel("")
    label.setFont(font(role))
    restyle(label, f"color:{color};background:transparent;border:none;")
    return label


class Figure(QWidget):
    """Eine Kennzahl: Überschrift, Zahl, Erläuterung."""

    def __init__(self, big: bool = False, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(1)
        self.caption = _label("micro", tokens.TEXT["muted"])
        self.value = _label("monoBig" if big else "section", tokens.TEXT["primary"])
        self.note = _label("small", tokens.TEXT["muted"])
        for w in (self.caption, self.value, self.note):
            col.addWidget(w)
        col.addStretch(1)

    def set(self, caption: str, value: str, note: str = "", tone: str = "", tip: str = ""):
        self.caption.setText(caption)
        self.value.setText(value or "–")
        self.note.setText(note)
        self.note.setVisible(bool(note))
        restyle(self.value, f"color:{TONES.get(tone, tokens.TEXT['primary'])};background:transparent;border:none;")
        self.setToolTip(tip)


class SimHero(QFrame):

    def __init__(self, parent=None):
        super().__init__(parent)
        self._class = ""
        self._trend_on = self._gear_on = False
        row = QHBoxLayout(self)
        row.setContentsMargins(20, 16, 20, 16)
        row.setSpacing(18)
        self.avatar = ClassAvatar("", 72)
        row.addWidget(self.avatar, 0, Qt.AlignVCenter)
        names = QVBoxLayout()
        names.setSpacing(2)
        self.title = _label("displayCard", tokens.TEXT["primary"])
        self.subtitle = ElidedLabel("body", tokens.TEXT["secondary"])
        self.state = ElidedLabel("small", tokens.TEXT["muted"])
        names.addStretch(1)
        for w in (self.title, self.subtitle, self.state):
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            w.setMinimumWidth(120)
            names.addWidget(w)
        names.addStretch(1)
        row.addLayout(names, 1)
        self.main = Figure(big=True)
        self.change = Figure()
        self.gear = Figure()
        row.setSpacing(28)
        for figure in (self.main, self.change, self.gear):
            row.addWidget(figure, 0, Qt.AlignTop)
        box = QVBoxLayout()
        box.setSpacing(2)
        self.trend_caption = _label("micro", tokens.TEXT["muted"])
        self.trend = Sparkline(132, 38)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.trend_caption)
        box.addWidget(self.trend)
        box.addStretch(1)
        self.trend_box = QWidget()
        self.trend_box.setLayout(box)
        row.addWidget(self.trend_box, 0, Qt.AlignTop)

    def set_data(self, data: dict):
        self._class = data.get("class", "")
        self.avatar.setClass(self._class)
        self.title.setText(data.get("title", ""))
        self.subtitle.setText(data.get("subtitle", ""))
        self.subtitle.setToolTip(data.get("subtitle", ""))
        self.state.setText(data.get("state", ""))
        self.state.set_color(TONES.get(data.get('stateTone', ''), tokens.TEXT['muted']))
        self.state.setToolTip(data.get("state", ""))
        for figure, key in ((self.main, "main"), (self.change, "change"), (self.gear, "gear")):
            info = data.get(key)
            figure.setVisible(bool(info))
            if info:
                figure.set(*info)
        values = data.get("trend") or []
        self.trend.setValues(values)
        self.trend_caption.setText(data.get("trendCaption", ""))
        self.trend_box.setToolTip(data.get("trendTip", ""))
        self._trend_on = len(values) > 1
        self._gear_on = bool(data.get("gear"))
        self._fit()
        self.update()

    def _fit(self):
        # Schmales Fenster: zuerst fällt der Verlauf weg, dann die Stufe - nie der Schaden.
        self.trend_box.setVisible(self._trend_on and self.width() >= 900)
        self.gear.setVisible(self._gear_on and self.width() >= 760)

    def minimumSizeHint(self) -> QSize:
        # `_fit` macht Platz; die Kennzahlen dürfen die Seite nicht breit halten.
        return QSize(560, super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        color = class_color(self._class) if class_icon(self._class) else tokens.TEXT["muted"]
        fill = QLinearGradient(rect.topLeft(), rect.topRight())
        card = tokens.CARD_GRADIENT[0]
        fill.setColorAt(0.0, QColor(tokens.mix(color, card, 0.20)))
        fill.setColorAt(0.45, QColor(tokens.mix(color, card, 0.06)))
        fill.setColorAt(1.0, QColor(card))
        painter.setBrush(fill)
        painter.setPen(QColor(tokens.mix(color, tokens.BORDER["base"], 0.25)))
        painter.drawRoundedRect(rect, tokens.RADIUS["lg"], tokens.RADIUS["lg"])
