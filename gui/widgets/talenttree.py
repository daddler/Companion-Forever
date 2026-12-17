"""
Talentansicht der Sim-Seite (1.0.16): drei Bäume nebeneinander, wie das
Talentfenster des Spiels - vier Spalten, sieben Reihen, Pfeile zu den
Voraussetzungen. Linksklick setzt einen Punkt, Rechtsklick nimmt einen.

Keine Symbole aus dem Spiel (Material von Blizzard, siehe `ClassAvatar`):
jedes Talent ist eine Kachel mit Namen und Rang. Farben wie im Spiel:
Gold = Höchstrang, Grün = teilweise, hell = lernbar, dunkel = gesperrt.

Das Widget hält nur Punkte und fragt die Regeln bei `core.sim.talents`;
gerechnet wird auf der Seite. Farben werden in `paintEvent` gelesen,
nie beim Bau (docs/architecture/theming.md).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QSizePolicy, QToolTip, QVBoxLayout,
                               QWidget)

from core.sim import talents as T
from gui.theme import tokens
from gui.theme.colors import Colors
from gui.theme.fonts import font
from gui.theme.restyle import restyle


ROWS = 7
COLS = 4
GAP = 6
CELL_H = 60
MIN_CELL_W = 64


class TalentTreeView(QWidget):
    """Ein Baum. `changed(tree, index, delta)` bei Klick."""

    changed = Signal(int, int, int)

    def __init__(self, index: int, parent=None):
        super().__init__(parent)
        self.index = index
        self.talents: list = []
        self.names: list = []
        self.points: list = []
        self.base: list = []
        self.broken: list = []
        self.addable: list = []
        self.tips: list = []
        self.editable = True
        self.setMouseTracking(True)
        self.setMinimumWidth(COLS * MIN_CELL_W + (COLS - 1) * GAP)
        self.setFixedHeight(ROWS * CELL_H + (ROWS - 1) * GAP + 2)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_state(self, talents, names, points, base, broken, addable, tips, editable):
        self.talents, self.names, self.points, self.base = talents, names, points, base
        self.broken, self.addable, self.tips, self.editable = broken, addable, tips, editable
        self.update()

    # --------------------------------------------------

    def _cell(self, t) -> QRectF:
        w = (self.width() - (COLS - 1) * GAP - 1) / COLS
        return QRectF(0.5 + t.col * (w + GAP), 0.5 + t.row * (CELL_H + GAP), w, CELL_H)

    def _at(self, pos) -> int:
        for i, t in enumerate(self.talents):
            if self._cell(t).contains(QPointF(pos)):
                return i
        return -1

    def mousePressEvent(self, event):
        i = self._at(event.position())
        if i < 0 or not self.editable:
            return super().mousePressEvent(event)
        if event.button() == Qt.LeftButton:
            self.changed.emit(self.index, i, 1)
        elif event.button() == Qt.RightButton:
            self.changed.emit(self.index, i, -1)

    def mouseMoveEvent(self, event):
        i = self._at(event.position())
        self.setCursor(Qt.PointingHandCursor if i >= 0 and self.editable else Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def event(self, event):
        if event.type() == QEvent.ToolTip:
            i = self._at(event.position() if hasattr(event, "position") else event.pos())
            if 0 <= i < len(self.tips):
                QToolTip.showText(event.globalPos(), self.tips[i], self)
            else:
                QToolTip.hideText()
                event.ignore()
            return True
        return super().event(event)

    # --------------------------------------------------

    def _state_color(self, i) -> str:
        t, p = self.talents[i], self.points[i]
        if self.broken and self.broken[i]:
            return tokens.STATE["error"]
        if p >= t.max_rank:
            return tokens.STATE["warn"]
        if p > 0:
            return tokens.STATE["ok"]
        if self.addable and self.addable[i]:
            return tokens.TEXT["secondary"]
        return tokens.BORDER["strong"]

    def paintEvent(self, event):
        if not self.talents:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        # Pfeile zu den Voraussetzungen, unter den Kacheln.
        for i, t in enumerate(self.talents):
            if t.prereq < 0:
                continue
            pre = self.talents[t.prereq]
            a, b = self._cell(pre), self._cell(t)
            ok = self.points[t.prereq] >= pre.max_rank
            color = QColor(tokens.STATE["ok"] if ok else tokens.BORDER["strong"])
            painter.setPen(QPen(color, 3))
            if pre.row == t.row:
                y = a.center().y()
                x1, x2 = (a.right(), b.left()) if pre.col < t.col else (a.left(), b.right())
                painter.drawLine(QPointF(x1, y), QPointF(x2, y))
                tip = QPointF(x2, y)
                d = 1 if x2 > x1 else -1
                painter.setBrush(color)
                painter.drawPolygon([tip, QPointF(x2 - 7 * d, y - 5), QPointF(x2 - 7 * d, y + 5)])
            else:
                x = a.center().x()
                if pre.col != t.col:
                    painter.drawLine(QPointF(a.right() if t.col > pre.col else a.left(), a.center().y()),
                                     QPointF(b.center().x(), a.center().y()))
                    x = b.center().x()
                    painter.drawLine(QPointF(x, a.center().y()), QPointF(x, b.top()))
                else:
                    painter.drawLine(QPointF(x, a.bottom()), QPointF(x, b.top()))
                painter.setBrush(color)
                painter.drawPolygon([QPointF(x, b.top()), QPointF(x - 5, b.top() - 7), QPointF(x + 5, b.top() - 7)])

        # "micro" ist gesperrt in Großbuchstaben (Augenbraue) - für Namen
        # die kleine Schrift, etwas enger.
        name_font = font("small")
        if name_font.pixelSize() > 0:
            name_font.setPixelSize(max(9, round(name_font.pixelSize() * 0.92)))
        elif name_font.pointSizeF() > 0:
            name_font.setPointSizeF(name_font.pointSizeF() * 0.92)
        name_font.setLetterSpacing(name_font.letterSpacingType(), 0)
        rank_font = font("micro")
        for i, t in enumerate(self.talents):
            rect = self._cell(t)
            edge = self._state_color(i)
            p = self.points[i]
            fill = tokens.mix(edge, tokens.SURFACE["raised"], 0.16 if p > 0 else 0.0)
            painter.setPen(QPen(QColor(edge), 1.5 if p > 0 else 1))
            painter.setBrush(QColor(fill))
            painter.drawRoundedRect(rect, tokens.RADIUS["sm"], tokens.RADIUS["sm"])

            lit = p > 0 or (self.addable and self.addable[i])
            text_rect = rect.adjusted(5, 4, -4, -14)
            name = self.names[i] if i < len(self.names) else t.english
            cell_font, lines = _fit(name_font, name, int(text_rect.width()), 3)
            painter.setFont(cell_font)
            painter.setPen(QColor(tokens.TEXT["primary"] if lit else tokens.TEXT["faint"]))
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignTop, "\n".join(lines))

            painter.setFont(rank_font)
            painter.setPen(QColor(edge if p > 0 else (tokens.TEXT["muted"] if lit else tokens.TEXT["faint"])))
            painter.drawText(rect.adjusted(5, 0, -5, -2), Qt.AlignRight | Qt.AlignBottom, f"{p}/{t.max_rank}")

            # Geändert gegenüber dem Lauf: Punkt im Akzent (nur Hinweis, keine Wertung).
            if self.base and i < len(self.base) and self.base[i] != p:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(Colors.PRIMARY))
                painter.drawEllipse(QPointF(rect.left() + 7, rect.bottom() - 7), 3.5, 3.5)
        painter.end()


def _fit(base: QFont, text: str, width: int, most: int):
    """
    Erst kleiner setzen, dann trennen: lange deutsche Wörter passen meist
    mit etwas kleinerer Schrift ganz in die Kachel, und ein Trennstrich an
    beliebiger Stelle liest sich schlechter.
    """

    size = base.pixelSize()
    f = QFont(base)
    for scale in (1.0, 0.9, 0.82):
        f = QFont(base)
        if size > 0:
            f.setPixelSize(max(8, round(size * scale)))
        metrics = QFontMetrics(f)
        if all(metrics.horizontalAdvance(w) <= width for w in text.split()):
            lines = _lines(metrics, text, width, most)
            if len(lines) <= most and not any(x.endswith("…") for x in lines):
                return f, lines
    return f, _lines(QFontMetrics(f), text, width, most)


def _lines(metrics: QFontMetrics, text: str, width: int, most: int) -> list[str]:
    """
    Umbruch nach Wörtern; ein Wort, das allein nicht passt, wird mit
    Trennstrich geteilt (deutsche Namen sind lang). Höchstens `most`
    Zeilen, die letzte notfalls mit „…“. Der volle Name steht im Tooltip.
    """

    pieces = []
    for word in text.split():
        while metrics.horizontalAdvance(word) > width and len(word) > 3:
            cut = len(word) - 1
            while cut > 2 and metrics.horizontalAdvance(word[:cut] + "-") > width:
                cut -= 1
            pieces.append((word[:cut] + "-", True))
            word = word[cut:]
        pieces.append((word, False))
    lines, line = [], ""
    for word, hyphen in pieces:
        trial = f"{line} {word}".strip() if line and not line.endswith("-") else (line + word if line else word)
        if line and line.endswith("-"):
            lines.append(line)
            line = word
        elif metrics.horizontalAdvance(trial) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    if len(lines) > most:
        lines = lines[:most - 1] + [" ".join(lines[most - 1:])]
    return [metrics.elidedText(x, Qt.ElideRight, width) for x in lines]


class TalentEditor(QWidget):
    """Drei Bäume, Punktestand, Knöpfe. `simulate(ranks)` beim Klick auf Simmen."""

    simulate = Signal(object)

    pointsChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cls = ""
        self.info: dict = {}
        self.base: list = []
        self.points: list = []
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)

        self.head = QLabel("")
        self.head.setFont(font("ui"))
        self.head.setWordWrap(True)
        restyle(self.head, f"color:{tokens.TEXT['primary']};background:transparent;border:none;")
        col.addWidget(self.head)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.titles: list[QLabel] = []
        self.views: list[TalentTreeView] = []
        for ti in range(3):
            box = QVBoxLayout()
            box.setSpacing(6)
            title = QLabel("")
            title.setFont(font("eyebrow"))
            restyle(title, f"color:{tokens.TEXT['secondary']};background:transparent;border:none;")
            view = TalentTreeView(ti)
            view.changed.connect(self._on_change)
            box.addWidget(title)
            box.addWidget(view)
            row.addLayout(box, 1)
            self.titles.append(title)
            self.views.append(view)
        col.addLayout(row)

        self.note = QLabel("")
        self.note.setFont(font("small"))
        self.note.setWordWrap(True)
        restyle(self.note, f"color:{tokens.TEXT['muted']};background:transparent;border:none;")
        col.addWidget(self.note)

        buttons = QHBoxLayout()
        self.reset_button = QPushButton("Wie in diesem Lauf")
        self.clear_button = QPushButton("Alle Punkte entfernen")
        self.sim_button = QPushButton("Mit diesen Talenten simmen")
        for b in (self.reset_button, self.clear_button):
            b.setObjectName("secondary")
        self.sim_button.setObjectName("primary")
        for b in (self.reset_button, self.clear_button, self.sim_button):
            b.setCursor(Qt.PointingHandCursor)
        self.reset_button.clicked.connect(self.reset)
        self.clear_button.clicked.connect(self.clear)
        self.sim_button.clicked.connect(lambda: self.simulate.emit(self.ranks()))
        buttons.addWidget(self.reset_button)
        buttons.addWidget(self.clear_button)
        buttons.addStretch(1)
        buttons.addWidget(self.sim_button)
        col.addLayout(buttons)
        col.addStretch(1)

        self._sim_why = ""
        self._sim_allowed = False
        self._extra_head = ""

    # --------------------------------------------------

    def load(self, cls: str, ranks: dict | None, info: dict | None, keep: bool = False):
        """Bäume der Klasse mit den Rängen eines Laufs. `keep`: Änderungen behalten."""

        same = keep and cls == self.cls and self.points
        self.cls = cls
        self.info = info or {}
        self.base = T.points_of(cls, ranks) if cls else []
        if not same:
            self.points = [list(t) for t in self.base]
        self._draw()

    def ranks(self) -> dict:
        return T.ranks_of(self.cls, self.points) if self.cls else {}

    def is_changed(self) -> bool:
        return bool(self.cls) and self.points != self.base

    def reset(self):
        self.points = [list(t) for t in self.base]
        self._draw()
        self.pointsChanged.emit()

    def clear(self):
        self.points = [[0] * len(t) for t in self.base]
        self._draw()
        self.pointsChanged.emit()

    def set_sim(self, allowed: bool, why: str, head: str = ""):
        self._sim_allowed, self._sim_why, self._extra_head = allowed, why, head
        self._draw()

    def _on_change(self, ti, i, delta):
        before = self.points
        if delta > 0:
            self.points = T.add(self.cls, self.points, ti, i)
        else:
            self.points = T.remove(self.cls, self.points, ti, i)
        if self.points is before:
            ok, why = (T.can_add if delta > 0 else T.can_remove)(self.cls, before, ti, i)
            self.note.setText(why or self.note.text())
            return
        self._draw()
        self.pointsChanged.emit()

    # --------------------------------------------------

    def _draw(self):
        trees = T.trees(self.cls) if self.cls else []
        if not trees:
            self.head.setText("Für diese Klasse gibt es keine Talentbäume." if self.cls else "Kein Charakter gewählt.")
            for title, view in zip(self.titles, self.views):
                title.setText("")
                view.set_state([], [], [], [], [], [], [], False)
            for b in (self.reset_button, self.clear_button, self.sim_button):
                b.setEnabled(False)
            self.note.setText("")
            return
        names, german = T.names(self.cls, self.info)
        broken = T.broken(self.cls, self.points)
        labels = T.tree_names(self.cls)
        spent = T.total(self.points)
        for ti, (tree, title, view) in enumerate(zip(trees, self.titles, self.views)):
            pts = self.points[ti]
            title.setText(f"{labels[ti].upper()} · {sum(pts)}")
            addable, tips = [], []
            for i, t in enumerate(tree):
                ok_add, why_add = T.can_add(self.cls, self.points, ti, i)
                ok_rem, why_rem = T.can_remove(self.cls, self.points, ti, i)
                addable.append(ok_add)
                tips.append(self._tip(t, names[ti][i], pts[i], self.base[ti][i], german, broken[ti][i],
                                      why_add if not ok_add else "", why_rem if pts[i] and not ok_rem else ""))
            view.set_state(tree, names[ti], pts, self.base[ti], broken[ti], addable, tips, True)

        more, less = T.diff(self.cls, self.base, self.points)
        head = f"{spent} von {T.MAX_POINTS} Punkten verteilt · {T.summary(self.cls, self.points)}"
        if more or less:
            head += f" · geändert: {more} mehr, {less} weniger als im Lauf"
        if self._extra_head:
            head += "\n" + self._extra_head
        self.head.setText(head)

        notes = ["Linksklick setzt einen Punkt, Rechtsklick nimmt einen. Es gelten die Regeln des Spiels: "
                 f"je Reihe 5 Punkte mehr im Baum, Pfeil = Voraussetzung auf Höchstrang, {T.MAX_POINTS} Punkte "
                 "auf Stufe 60. Gold = Höchstrang, Grün = teilweise, ● = geändert."]
        if not german:
            notes.append("Namen auf Englisch aus wowsims: die deutschen Namen nennt das Spiel ab WeintCodex "
                         "1.1.23.0 mit der nächsten Sim-Anfrage.")
        if any(any(b) for b in broken):
            notes.append("Rot: Punkte, die das Spiel so nicht zuließe – wowsims rechnet sie nicht.")
        if self._sim_why:
            notes.append(self._sim_why)
        self.note.setText("\n".join(notes))

        self.reset_button.setEnabled(self.points != self.base)
        self.clear_button.setEnabled(spent > 0)
        self.sim_button.setEnabled(self._sim_allowed and spent > 0 and T.is_valid(self.cls, self.points))

    def _tip(self, t, name, p, base, german, broken, why_add, why_rem) -> str:
        lines = [f"<b>{_html(name)}</b>", f"Rang {p}/{t.max_rank}" + (f" (im Lauf {base})" if base != p else "")]
        text = T.description(self.info, t)
        if text:
            lines.append(f"<span>{_html(text)}</span>")
            lines.append("<i>Beschreibung aus dem Spiel, für Rang 1.</i>")
        elif not german or not self.info:
            lines.append("<i>Keine Beschreibung: die nennt nur das Spiel (WeintCodex ab 1.1.23.0).</i>")
        if broken:
            lines.append("Diese Punkte ließe das Spiel so nicht zu.")
        if why_add and p < t.max_rank:
            lines.append(f"Gesperrt: {_html(why_add)}")
        if why_rem:
            lines.append(_html(why_rem))
        return "<br>".join(lines)


def _html(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
