"""
Balken in einer Baumspalte (1.8.0) und ein Baum ohne eigene Bildlaufleiste.

`BarDelegate` malt hinter den Text der Spalte einen Balken; die Länge
(0..1) steht unter `BAR_ROLE` am Eintrag. Ohne Angabe kein Balken.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QStyledItemDelegate, QTreeWidget

from gui.theme import tokens
from gui.theme.fonts import font
from gui.theme.theme_manager import theme


BAR_ROLE = Qt.UserRole + 7
VALUE_WIDTH = 64


class BarDelegate(QStyledItemDelegate):

    def paint(self, painter, option, index):
        share = index.data(BAR_ROLE)
        if not isinstance(share, (int, float)):
            super().paint(painter, option, index)
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(option.rect)
        room = rect.width() - VALUE_WIDTH - 12
        painter.setPen(Qt.NoPen)
        if share > 0:
            painter.setBrush(QColor(theme().accent_base()))
            painter.drawRoundedRect(QRectF(rect.left(), rect.center().y() - 5, max(3.0, room * min(share, 1.0)), 10), 3, 3)
        painter.setFont(font("mono"))
        painter.setPen(QColor(tokens.TEXT["primary"]))
        painter.drawText(QRectF(rect.right() - VALUE_WIDTH - 8, rect.top(), VALUE_WIDTH, rect.height()),
                         int(Qt.AlignRight | Qt.AlignVCenter), str(index.data(Qt.DisplayRole) or ""))
        painter.restore()


def fit_tree(tree: QTreeWidget, most: int = 0):
    """Den Baum so hoch machen wie seine Zeilen (höchstens `most`) - die Seite rollt, nicht der Baum."""

    count = tree.topLevelItemCount()
    tree.ensurePolished()
    row = tree.sizeHintForRow(0) if count else 0
    if row <= 0:
        row = tree.fontMetrics().height() + 8
    shown = min(count, most) if most else count
    tree.setFixedHeight(tree.header().sizeHint().height() + row * max(shown, 1) + 8)
    tree.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if most and count > most else Qt.ScrollBarAlwaysOff)
