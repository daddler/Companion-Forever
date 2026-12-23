"""
Symbole von Gegenständen und Zaubern in der Oberfläche (1.8.0).

`pixmap()` antwortet sofort: das Bild aus dem Speicher oder None. Was
fehlt, lädt ein einziger Thread nach (core/sim/icons.py) und meldet es
über `changed`; gezeichnet wird also nie auf das Netz gewartet. Ohne Bild
malt `draw_icon` ein eigenes Zeichen.
"""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap

from core.sim import icons
from gui.theme import tokens
from gui.theme.fonts import font


PAUSE = 60.0      # Sekunden bis zum nächsten Versuch, wenn der Server nicht antwortet


class IconStore(QObject):

    changed = Signal()
    _arrived = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.enabled = True
        self._images: dict[str, QPixmap | None] = {}
        self._wanted: list[str] = []
        self._lock = threading.Lock()
        self._thread = None
        self._pause_until = 0.0
        # Viele Symbole kommen kurz nacheinander: gesammelt neu zeichnen.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.changed)
        self._arrived.connect(self._on_arrived)

    def set_enabled(self, on: bool):
        if on != self.enabled:
            self.enabled = on
            self._pause_until = 0.0
            self.changed.emit()

    def pixmap(self, name: str) -> QPixmap | None:
        if not self.enabled or not icons.valid(name):
            return None
        if self._images.get(name) is not None:
            return self._images[name]
        path = icons.cached(name)
        if path is not None:
            image = QPixmap(str(path))
            self._images[name] = None if image.isNull() else image
            return self._images[name]
        if name not in self._images and time.monotonic() >= self._pause_until:
            self._images[name] = None
            if not icons.missing(name):
                self._request(name)
        return None

    def _request(self, name: str):
        with self._lock:
            self._wanted.append(name)
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, name="SimIcons", daemon=True)
                self._thread.start()

    def _work(self):
        import httpx

        name = ""
        try:
            with httpx.Client(timeout=8.0) as client:
                while True:
                    with self._lock:
                        if not self._wanted:
                            self._thread = None
                            return
                        name = self._wanted.pop(0)
                    if icons.fetch(name, client) is not None:
                        self._arrived.emit()
        except Exception:  # kein Netz: eigene Zeichen, nach der Pause fragt das nächste Zeichnen wieder
            with self._lock:
                self._pause_until = time.monotonic() + PAUSE
                for missed in [name, *self._wanted]:
                    self._images.pop(missed, None)
                self._wanted.clear()
                self._thread = None

    def _on_arrived(self):
        if not self._timer.isActive():
            self._timer.start()


_store: IconStore | None = None


def icon_store() -> IconStore:
    global _store
    if _store is None:
        _store = IconStore()
    return _store


def draw_icon(painter: QPainter, rect: QRectF, name: str, title: str, color: str | None = None, dim: bool = False):
    """Symbol mit Rand in `color`; ohne Bild der Anfangsbuchstabe von `title` auf getönter Fläche."""

    edge = color or tokens.BORDER["strong"]
    radius = max(3.0, rect.width() * 0.16)
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    image = icon_store().pixmap(name)
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    if image is not None:
        painter.setClipPath(path)
        if dim:
            painter.setOpacity(0.5)
        # Der helle Rand der Symbole fällt weg, wie im Spiel üblich.
        inset = image.width() * 0.07
        painter.drawPixmap(rect, image, QRectF(image.rect()).adjusted(inset, inset, -inset, -inset))
        painter.setOpacity(1.0)
        painter.setClipping(False)
    else:
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(tokens.mix(edge, tokens.SURFACE["sunken"], 0.20)))
        painter.drawPath(path)
        letter = next((c for c in title if c.isalpha()), "")
        if letter and rect.width() >= 12:
            f = font("card")
            f.setPixelSize(max(9, int(rect.width() * 0.46)))
            painter.setFont(f)
            painter.setPen(QColor(tokens.mix(edge, tokens.TEXT["primary"], 0.45)))
            painter.drawText(rect, Qt.AlignCenter, letter)
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(edge), 1.4 if rect.width() >= 30 else 1.0))
    painter.drawPath(path)
    painter.restore()
