"""
Behälter für Seiten, die auf einer rollenden Seite liegen (1.8.0).

`FittedStack` ist ein Stapel, der so hoch ist wie seine sichtbare Seite.
`QStackedWidget` nimmt die Höhe der höchsten: unter jeder kurzen Ansicht
stünde die Leere der längsten.

`SideBySide` stellt zwei Flächen nebeneinander, solange die Breite reicht,
sonst untereinander.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QBoxLayout, QVBoxLayout, QWidget


class FittedStack(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pages: list[QWidget] = []
        self._index = -1
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)

    def addWidget(self, page: QWidget) -> int:
        self._pages.append(page)
        self._layout.addWidget(page)
        page.setVisible(len(self._pages) == 1)
        self._index = max(self._index, 0)
        return len(self._pages) - 1

    def count(self) -> int:
        return len(self._pages)

    def widget(self, index: int) -> QWidget:
        return self._pages[index]

    def currentIndex(self) -> int:
        return self._index

    def currentWidget(self) -> QWidget | None:
        return self._pages[self._index] if self._pages else None

    def setCurrentIndex(self, index: int):
        if not 0 <= index < len(self._pages) or index == self._index:
            return
        self._pages[self._index].hide()
        self._index = index
        self._pages[index].show()


class SideBySide(QWidget):

    def __init__(self, left: QWidget, right: QWidget, stretch: tuple[int, int] = (3, 2), wide: int = 1180, parent=None):
        super().__init__(parent)
        self._wide = wide
        self._parts = (left, right)
        self._layout = QBoxLayout(QBoxLayout.LeftToRight, self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(16)
        self._layout.addWidget(left, stretch[0], Qt.AlignTop)
        self._layout.addWidget(right, stretch[1], Qt.AlignTop)

    def minimumSizeHint(self) -> QSize:
        # Nicht die Summe der beiden: sonst käme es nie zum Untereinander.
        hint = super().minimumSizeHint()
        return QSize(max((p.minimumSizeHint().width() for p in self._parts if not p.isHidden()), default=0), hint.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        direction = QBoxLayout.LeftToRight if event.size().width() >= self._wide else QBoxLayout.TopToBottom
        if direction != self._layout.direction():
            self._layout.setDirection(direction)
