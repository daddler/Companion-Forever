"""
Fähigkeiten eines Sims als Tabelle mit Balken (1.8.0), nach Art der
Schadensübersicht von Kampflogs: Symbol, Name, Anteil, Schaden je Sekunde,
Wirken je Kampf, mittlerer Treffer, kritisch, verfehlt.

Gemalt statt als Baum: der Balken liegt hinter der Zeile, und die Zahlen
stehen in festen Spalten. Was nicht gemessen ist, steht als „–“ da.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from gui.theme import tokens
from gui.theme.fonts import font
from gui.theme.theme_manager import theme
from gui.widgets.icon_store import draw_icon, icon_store


ROW, HEAD, SECTION = 36, 28, 34


class AbilityTable(QWidget):
    """
    rows: [{"section": Text, "note": Text}] oder
          [{"icon", "name", "share" 0..1, "bar" 0..1, "cells": [Text, …], "tip"}]
    columns: [(Überschrift, Breite)] für die Zellen rechts.
    """

    def __init__(self, columns: list[tuple[str, int]], first: str = "Fähigkeit", parent=None):
        super().__init__(parent)
        self._columns = list(columns)
        self._first = first
        self._rows: list[dict] = []
        self._hover = -1
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(220 + sum(w for _, w in columns))
        theme().accent_changed.connect(self.update)
        icon_store().changed.connect(self.update)
        self.set_rows([])

    def set_rows(self, rows: list[dict]):
        self._rows = list(rows)
        self._hover = -1
        self.setFixedHeight(HEAD + sum(SECTION if "section" in r else ROW for r in self._rows) + 2)
        self.update()

    def set_column(self, index: int, title: str):
        self._columns[index] = (title, self._columns[index][1])
        self.update()

    def rows(self) -> list[dict]:
        return list(self._rows)

    def sizeHint(self) -> QSize:
        return QSize(self.minimumWidth(), self.height())

    # --------------------------------------------------

    def _tops(self):
        y = HEAD
        for i, row in enumerate(self._rows):
            h = SECTION if "section" in row else ROW
            yield i, row, y, h
            y += h

    def _at(self, pos: QPoint) -> int:
        for i, row, y, h in self._tops():
            if y <= pos.y() < y + h and "section" not in row:
                return i
        return -1

    def mouseMoveEvent(self, event):
        index = self._at(event.position().toPoint())
        if index != self._hover:
            self._hover = index
            self.update()
            tip = self._rows[index].get("tip", "") if index >= 0 else ""
            if tip:
                QToolTip.showText(event.globalPosition().toPoint(), tip, self)
            else:
                QToolTip.hideText()

    def leaveEvent(self, event):
        self._hover = -1
        self.update()

    # --------------------------------------------------

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        accent = theme().accent_base()
        width = self.width()
        right = width - 8
        edges = []
        for _, w in reversed(self._columns):
            edges.insert(0, (right - w, w))
            right -= w
        name_right = right

        painter.setFont(font("small"))
        painter.setPen(QColor(tokens.TEXT["faint"]))
        painter.drawText(QRectF(10, 0, name_right - 10, HEAD - 6), int(Qt.AlignLeft | Qt.AlignVCenter), self._first)
        for (x, w), (title, _) in zip(edges, self._columns):
            painter.drawText(QRectF(x, 0, w, HEAD - 6), int(Qt.AlignRight | Qt.AlignVCenter), title)
        painter.fillRect(QRectF(0, HEAD - 4, width, 1), QColor(tokens.BORDER["base"]))

        for i, row, y, h in self._tops():
            if not event.rect().intersects(QRectF(0, y, width, h).toRect()):
                continue
            if "section" in row:
                painter.setFont(font("ui"))
                painter.setPen(QColor(tokens.TEXT["primary"]))
                painter.drawText(QRectF(10, y + 4, width - 20, h - 4), int(Qt.AlignLeft | Qt.AlignVCenter), row["section"])
                if row.get("note"):
                    painter.setFont(font("small"))
                    painter.setPen(QColor(tokens.TEXT["muted"]))
                    painter.drawText(QRectF(10, y + 4, width - 20, h - 4), int(Qt.AlignRight | Qt.AlignVCenter), row["note"])
                continue
            if i == self._hover:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(tokens.SURFACE["raised"]))
                painter.drawRoundedRect(QRectF(0, y + 1, width, h - 2), 6, 6)
            bar = row.get("bar") or 0
            if bar > 0:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(tokens.mix(row.get("color") or accent, tokens.SURFACE["card"], 0.30)))
                painter.drawRoundedRect(QRectF(42, y + 5, max(3.0, (name_right - 50) * bar), h - 10), 4, 4)
            draw_icon(painter, QRectF(9, y + (h - 26) / 2, 26, 26), row.get("icon", ""), row.get("name", ""))
            painter.setFont(font("ui"))
            metrics = painter.fontMetrics()
            share = row.get("shareText", "")
            room = name_right - 62 - (52 if share else 0)
            painter.setPen(QColor(tokens.TEXT["primary"]))
            painter.drawText(QRectF(52, y, room, h), int(Qt.AlignLeft | Qt.AlignVCenter),
                             metrics.elidedText(row.get("name", ""), Qt.ElideRight, int(room)))
            painter.setFont(font("mono"))
            if share:
                painter.setPen(QColor(tokens.TEXT["secondary"]))
                painter.drawText(QRectF(name_right - 66, y, 54, h), int(Qt.AlignRight | Qt.AlignVCenter), share)
            for col, ((x, w), text) in enumerate(zip(edges, row.get("cells") or [])):
                painter.setPen(QColor(tokens.TEXT["primary" if col == 0 else "secondary"]))
                painter.drawText(QRectF(x, y, w, h), int(Qt.AlignRight | Qt.AlignVCenter), text)
