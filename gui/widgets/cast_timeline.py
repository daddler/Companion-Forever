"""
Der Beispielkampf eines Sims als Zeitstrahl (1.8.0), wie ihn Kampflogs
unter „Zauber“ zeigen: oben der Schadensverlauf, darunter der Ablauf aller
Zauber, dann je Fähigkeit eine Zeile mit Wirkzeit und Treffern, danach
Buffs, Wirkungen am Ziel und die Ressource.

Ziehen oder Bildlaufleiste verschiebt, Strg + Mausrad oder die Knöpfe
ändern den Ausschnitt. Das Widget zeichnet `core.sim.casts.lanes()`;
gerechnet wird hier nichts.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QScrollBar, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from gui.theme import tokens
from gui.theme.fonts import font
from gui.theme.theme_manager import theme
from gui.widgets.icon_store import draw_icon, icon_store


LABEL = 236
RULER, CURVE, SEQUENCE, LANE, AURA, HEAD, POOL = 26, 64, 42, 30, 24, 30, 58
WHERE = {"du": "Buffs", "ziel": "Wirkungen am Ziel", "tier": "Buffs des Begleiters"}
STEPS = (1, 2, 5, 10, 15, 30, 60)


def clock(seconds: float) -> str:
    sign = "−" if seconds < 0 else ""
    whole = abs(seconds)
    return f"{sign}{int(whole // 60)}:{int(whole % 60):02d}"


def _number(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".")


class _Canvas(QWidget):

    def __init__(self, owner: "CastTimeline"):
        super().__init__(owner)
        self.owner = owner
        self.bands: list[tuple] = []      # (Art, Inhalt, y, Höhe)
        self._drag = None
        self._hits: list[tuple] = []      # (QRectF, Text) - für die Maus
        self._cursor = None
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        theme().accent_changed.connect(self.update)
        icon_store().changed.connect(self.update)

    # --------------------------------------------------
    # Achse
    # --------------------------------------------------

    def _scale(self) -> float:
        return max(1.0, self.width() - LABEL - 12) / max(0.1, self.owner.span())

    def _x(self, t: float) -> float:
        return LABEL + (t - self.owner.start()) * self._scale()

    def _t(self, x: float) -> float:
        return self.owner.start() + (x - LABEL) / self._scale()

    # --------------------------------------------------
    # Maus
    # --------------------------------------------------

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and event.position().x() > LABEL:
            self._drag = (event.position().x(), self.owner.start())
            self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, event):
        self._drag = None
        self.unsetCursor()

    def mouseMoveEvent(self, event):
        x, y = event.position().x(), event.position().y()
        if self._drag is not None:
            self.owner.set_start(self._drag[1] - (x - self._drag[0]) / self._scale())
            return
        self._cursor = x if x > LABEL else None
        text = next((t for rect, t in reversed(self._hits) if rect.contains(x, y)), "")
        if text:
            QToolTip.showText(event.globalPosition().toPoint(), text, self)
        else:
            QToolTip.hideText()
        self.update()

    def leaveEvent(self, event):
        self._cursor = None
        self.update()

    def wheelEvent(self, event):
        # Ohne Strg rollt die Seite - sonst bliebe sie hier hängen.
        if event.modifiers() & Qt.ControlModifier and event.position().x() > LABEL:
            at = self._t(event.position().x())
            self.owner.zoom(0.8 if event.angleDelta().y() > 0 else 1.25, at)
            event.accept()
        elif event.angleDelta().x():
            self.owner.set_start(self.owner.start() - event.angleDelta().x() / 4 / self._scale())
            event.accept()
        else:
            event.ignore()

    # --------------------------------------------------
    # Zeichnen
    # --------------------------------------------------

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        self._hits = []
        width = self.width()
        left, right = self.owner.start(), self.owner.start() + self.owner.span()

        # Zeitgitter über die ganze Höhe, Beschriftung nur oben.
        step = next((s for s in STEPS if s * self._scale() >= 64), 60)
        tick = int(left // step) * step
        painter.setFont(font("mono"))
        while tick <= right:
            x = self._x(tick)
            if x >= LABEL:
                painter.setPen(QPen(QColor(tokens.BORDER["strong" if tick == 0 else "faint"]), 1))
                painter.drawLine(QPointF(x, RULER - 6), QPointF(x, self.height()))
                painter.setPen(QColor(tokens.TEXT["muted"]))
                painter.drawText(QRectF(x - 40, 0, 80, RULER - 6), int(Qt.AlignCenter), clock(tick))
            tick += step

        clip = QRectF(LABEL, 0, width - LABEL, self.height())
        for kind, content, y, h in self.bands:
            if kind == "head":
                painter.setFont(font("micro"))
                painter.setPen(QColor(tokens.TEXT["faint"]))
                painter.drawText(QRectF(4, y + 6, width, h - 8), int(Qt.AlignLeft | Qt.AlignVCenter), content.upper())
                continue
            painter.setPen(QPen(QColor(tokens.BORDER["faint"]), 1))
            painter.drawLine(QPointF(0, y + h - 0.5), QPointF(width, y + h - 0.5))
            getattr(self, "_label_" + kind)(painter, content, y, h)
            painter.save()
            painter.setClipRect(clip)
            getattr(self, "_draw_" + kind)(painter, content, y, h, left, right)
            painter.restore()

        if self._cursor is not None:
            painter.setPen(QPen(QColor(tokens.TEXT["muted"]), 1, Qt.DashLine))
            painter.drawLine(QPointF(self._cursor, RULER - 6), QPointF(self._cursor, self.height()))
            t = self._t(self._cursor)
            text = f"{clock(t)},{int(abs(t) * 10 % 10)}"
            box = QRectF(min(self._cursor + 4, width - 58), 0, 54, RULER - 7)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(tokens.SURFACE["raised"]))
            painter.drawRoundedRect(box, 4, 4)
            painter.setFont(font("mono"))
            painter.setPen(QColor(tokens.TEXT["primary"]))
            painter.drawText(box, int(Qt.AlignCenter), text)

    def _caption(self, painter, y, h, title, note="", icon=None):
        x = 4
        if icon is not None:
            size = min(22.0, h - 6)
            draw_icon(painter, QRectF(4, y + (h - size) / 2, size, size), icon, title)
            x = 34
        painter.setFont(font("small"))
        painter.setPen(QColor(tokens.TEXT["faint"]))
        metrics = painter.fontMetrics()
        used = metrics.horizontalAdvance(note) + 8 if note else 0
        if note:
            painter.drawText(QRectF(x, y, LABEL - x - 12, h), int(Qt.AlignRight | Qt.AlignVCenter), note)
        painter.setPen(QColor(tokens.TEXT["secondary"]))
        room = int(LABEL - x - 12 - used)
        painter.drawText(QRectF(x, y, room, h), int(Qt.AlignLeft | Qt.AlignVCenter),
                         metrics.elidedText(title, Qt.ElideRight, room))

    # Schadensverlauf

    def _label_curve(self, painter, curve, y, h):
        top = max((v for _, v in curve), default=0)
        self._caption(painter, y, h, f"{self.owner.measured} je Sekunde", f"max {_number(top)}")

    def _draw_curve(self, painter, curve, y, h, left, right):
        top = max((v for _, v in curve), default=0)
        if top <= 0:
            return
        base = y + h - 4
        points = [QPointF(self._x(t), base - (h - 12) * v / top) for t, v in curve]
        area = QPolygonF([QPointF(points[0].x(), base)] + points + [QPointF(points[-1].x(), base)])
        accent = QColor(theme().accent_base())
        fill = QColor(accent)
        fill.setAlphaF(0.16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(fill)
        painter.drawPolygon(area)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(accent, 2))
        painter.drawPolyline(QPolygonF(points))
        half = (curve[1][0] - curve[0][0]) / 2 if len(curve) > 1 else 1.0
        for t, v in curve:
            self._hits.append((QRectF(self._x(t - half), y, 2 * half * self._scale(), h),
                               f"{clock(t - half)} bis {clock(t + half)}\n{_number(v)} {self.owner.measured} je Sekunde"))

    # Ablauf

    def _label_sequence(self, painter, sequence, y, h):
        self._caption(painter, y, h, "Reihenfolge", f"{len(sequence)} Zauber")

    def _draw_sequence(self, painter, sequence, y, h, left, right):
        # Die übliche globale Abklingzeit bestimmt, ob ein Symbol Platz hat.
        size = min(26.0, 1.5 * self._scale() - 4)
        last = -1e9
        names, symbols = self.owner.names, self.owner.icons
        for t, cast, gcd, key in sequence:
            busy = max(cast, gcd, 0.0)
            if t + busy < left - 2 or t > right:
                continue
            if not busy:      # neben der globalen Abklingzeit: Trank, nächster Schlag
                x = self._x(t)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(tokens.TEXT["secondary"]))
                painter.drawPolygon(QPolygonF([QPointF(x - 3.5, y), QPointF(x + 3.5, y), QPointF(x, y + 5)]))
                self._hits.append((QRectF(x - 5, y, 10, 8), f"{clock(t)}  {names(key)}"))
                continue
            x = self._x(t)
            extent = max(3.0, busy * self._scale() - 2)
            box = QRectF(x, y + 6, extent, h - 13)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(tokens.mix(theme().accent_base(), tokens.SURFACE["card"], 0.34 if busy else 0.55)))
            painter.drawRoundedRect(box, 3, 3)
            if size >= 14 and x - last >= size * 0.8:          # sonst lägen die Symbole übereinander
                draw_icon(painter, QRectF(x, y + (h - 1 - size) / 2, size, size), symbols(key), names(key))
                last = x
            tip = f"{clock(t)}  {names(key)}"
            if cast:
                tip += f"\nWirkzeit {cast:.1f} s".replace(".", ",")
            self._hits.append((QRectF(x, y, max(extent, 8), h), tip))

    # Eine Fähigkeit

    def _label_lane(self, painter, lane, y, h):
        self._caption(painter, y, h, lane["name"], f"{lane['count']}×" if lane["count"] else "", self.owner.icons(lane["key"]))

    def _draw_lane(self, painter, lane, y, h, left, right):
        accent = theme().accent_base()
        middle = y + h / 2
        scale = self._scale()
        if lane["kind"] != "auto":
            painter.setPen(Qt.NoPen)
            for t, cast, gcd in lane["casts"]:
                if t + max(cast, gcd) < left or t > right:
                    continue
                x = self._x(t)
                if cast > 0:
                    painter.setBrush(QColor(accent))
                    box = QRectF(x, y + 8, max(4.0, cast * scale), h - 17)
                else:
                    box = QRectF(x, y + 8, max(4.0, min(gcd, 0.5) * scale), h - 17)
                    painter.setBrush(QColor(accent))
                painter.drawRoundedRect(box, 2.5, 2.5)
                wait = gcd - max(cast, 0.5 if not cast else cast)
                if wait > 0 and wait * scale > 4:      # Rest der globalen Abklingzeit
                    painter.setBrush(QColor(tokens.mix(accent, tokens.SURFACE["card"], 0.22)))
                    painter.drawRoundedRect(QRectF(box.right() + 1, y + 11, wait * scale - 2, h - 23), 2, 2)
                tip = f"{clock(t)}  {lane['name']}" + (f"\nWirkzeit {cast:.1f} s".replace(".", ",") if cast else "")
                self._hits.append((QRectF(x - 2, y, max(box.width() + 4, 8), h), tip))
        for t, amount, art, tick, healed in lane["hits"]:
            if t < left or t > right:
                continue
            x = self._x(t)
            size = 1.8 if tick else (4.2 if art == 1 else 3.0)
            if art == 2:
                painter.setPen(QPen(QColor(tokens.STATE_TEXT["error"]), 1.4))
                painter.drawLine(QPointF(x - 2.5, middle - 2.5), QPointF(x + 2.5, middle + 2.5))
                painter.drawLine(QPointF(x - 2.5, middle + 2.5), QPointF(x + 2.5, middle - 2.5))
            else:
                painter.setPen(QPen(QColor(tokens.SURFACE["card"]), 1) if not tick else Qt.NoPen)
                painter.setBrush(QColor(tokens.STATE["warn"] if art == 1 else tokens.TEXT["primary"]))
                painter.drawEllipse(QPointF(x, middle), size, size)
            what = "verfehlt" if art == 2 else \
                f"{_number(amount)} {'Heilung' if healed else 'Schaden'}" + (" – kritisch" if art == 1 else "")
            self._hits.append((QRectF(x - 5, middle - 7, 10, 14),
                               f"{clock(t)}  {lane['name']}\n{what}" + (" (über Zeit)" if tick else "")))

    # Buffs und Wirkungen am Ziel

    def _label_aura(self, painter, aura, y, h):
        self._caption(painter, y, h, aura["name"], f"{aura['up']:.0f} %", self.owner.icons(aura["key"]))

    def _draw_aura(self, painter, aura, y, h, left, right):
        base = tokens.STATE["info"] if aura["where"] != "ziel" else tokens.STATE["warn"]
        painter.setPen(Qt.NoPen)
        for a, b in aura["spans"]:
            if b < left or a > right:
                continue
            painter.setBrush(QColor(tokens.mix(base, tokens.SURFACE["card"], 0.55)))
            box = QRectF(self._x(a), y + 7, max(2.0, (b - a) * self._scale() - 1), h - 15)
            painter.drawRoundedRect(box, 2.5, 2.5)
            self._hits.append((box.adjusted(-2, -4, 2, 4),
                               f"{aura['name']}\n{clock(a)} bis {clock(b)} ({b - a:.1f} s)".replace(".", ",")))

    # Ressource

    def _label_pool(self, painter, pool, y, h):
        self._caption(painter, y, h, pool["title"], f"max {_number(pool['max'])}")

    def _draw_pool(self, painter, pool, y, h, left, right):
        if not pool["max"] or not pool["points"]:
            return
        base, tall = y + h - 5, h - 12
        points = [QPointF(self._x(t), base - tall * v / pool["max"]) for t, v in pool["points"]]
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(tokens.TEXT["secondary"]), 2))
        painter.drawPolyline(QPolygonF(points))
        for (t, v), p in zip(pool["points"], points):
            self._hits.append((QRectF(p.x() - 5, y, 10, h), f"{clock(t)}\n{_number(v)} von {_number(pool['max'])} {pool['title']}"))


class CastTimeline(QWidget):

    spanChanged = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._from, self._to = 0.0, 1.0
        self._start, self._span = 0.0, 1.0
        self.measured = "Schaden"        # woran der Lauf gemessen wird, bei Heilern "Heilung"
        self.names = str
        self.icons = lambda key: ""
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        self.canvas = _Canvas(self)
        col.addWidget(self.canvas)
        self.bar = QScrollBar(Qt.Horizontal)
        self.bar.valueChanged.connect(self._on_bar)
        col.addWidget(self.bar)
        self.set_data(None, [], None, str, None)

    # --------------------------------------------------

    def set_data(self, lanes: dict | None, curve: list, pool: dict | None, names, icons,
                 end: float = 0.0, unit_names: list | None = None):
        self.names = names
        self.icons = icons or (lambda key: "")
        bands: list[tuple] = []
        y = RULER

        def add(kind, content, h):
            nonlocal y
            bands.append((kind, content, y, h))
            y += h

        if lanes:
            if curve:
                add("curve", curve, CURVE)
            if lanes["sequence"]:
                add("sequence", lanes["sequence"], SEQUENCE)
            unit = None
            for row in lanes["rows"]:
                group = (row["unit"], row["kind"] == "proc")
                if group != unit:
                    unit = group
                    who = (unit_names or [""])[row["unit"]] if row["unit"] < len(unit_names or [""]) else ""
                    title = who or ("Von allein ausgelöst" if group[1] else "Fähigkeiten")
                    if who and group[1]:
                        title += " – ausgelöst"
                    add("head", title, HEAD)
                add("lane", row, LANE)
            for where, title in WHERE.items():
                rows = [a for a in lanes["auras"] if a["where"] == where]
                if rows:
                    add("head", title, HEAD)
                    for a in rows:
                        add("aura", a, AURA)
            if pool and pool.get("points"):
                add("head", "Ressource", HEAD)
                add("pool", pool, POOL)
        self.canvas.bands = bands
        self.canvas.setFixedHeight(int(y) + 4)
        first = min((c[0] for c in (lanes or {}).get("sequence", [])), default=0.0)
        self._from = max(-5.0, min(0.0, first)) - 0.5
        self._to = max(end, self._from + 1.0) + 0.5
        self.show_span(self._span if self._span > 5 else 60.0, self._from)

    def bands(self) -> list[tuple]:
        return list(self.canvas.bands)

    # --------------------------------------------------

    def start(self) -> float:
        return self._start

    def span(self) -> float:
        return self._span

    def full(self) -> float:
        return self._to - self._from

    def set_start(self, start: float):
        self._start = max(self._from, min(start, self._to - self._span))
        self._sync()

    def show_span(self, span: float, start: float | None = None):
        self._span = max(5.0, min(span, self.full())) if self.full() > 5 else self.full()
        self.set_start(self._start if start is None else start)
        self.spanChanged.emit(self._span)

    def zoom(self, factor: float, at: float | None = None):
        at = self._start + self._span / 2 if at is None else at
        before = self._span
        ratio = (at - self._start) / before if before else 0
        self.show_span(before * factor)
        self.set_start(at - ratio * self._span)

    def _sync(self):
        self.bar.blockSignals(True)
        self.bar.setRange(0, max(0, int((self.full() - self._span) * 100)))
        self.bar.setPageStep(max(1, int(self._span * 100)))
        self.bar.setSingleStep(100)
        self.bar.setValue(int((self._start - self._from) * 100))
        self.bar.blockSignals(False)
        self.bar.setVisible(self._span < self.full() - 0.01)
        self.canvas.update()

    def _on_bar(self, value: int):
        self._start = self._from + value / 100
        self.canvas.update()
