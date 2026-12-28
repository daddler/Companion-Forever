"""
Die Charakteransicht der Sim-Seite (1.5.0, neu gestaltet in 1.8.0): die
Ausrüstungsplätze um den Charakter - links Kopf bis Hände, rechts Taille
bis Schmuck, darunter die Waffen, daneben die Werte.

In der Mitte steht das Foto des Charakters, wenn es eines gibt: WeintCodex
nimmt es im Spiel mit der Bildschirmfoto-Funktion des Spiels auf, so wie
der Charakter gerade aussieht, also samt Transmogrifikation
(core/sim/portrait.py). Die Companion liefert selbst weder 3D-Modelle noch
Symbole aus; ohne Foto steht dort das Klassenwappen und wie man eines macht.
Hemd und Wappenrock fehlen: sie tragen keine Werte und stehen nicht in
der Sim-Anfrage.

Das Widget zeichnet nur, was ihm gegeben wird (`set_data`); was ein Platz
zeigt, rechnet die Seite. Ein Platz ohne Angabe ist „leer“, ein Wert
ohne Messung steht nicht da - nie eine 0.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPixmap, QRadialGradient
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from gui.theme import tokens
from gui.theme.fonts import font
from gui.theme.icons import tinted_pixmap
from gui.theme.restyle import restyle
from gui.theme.wow_colors import class_color, class_icon
from gui.widgets.icon_store import draw_icon, icon_store


LEFT = ["HeadSlot", "NeckSlot", "ShoulderSlot", "BackSlot", "ChestSlot", "WristSlot", "HandsSlot"]
RIGHT = ["WaistSlot", "LegsSlot", "FeetSlot", "Finger0Slot", "Finger1Slot", "Trinket0Slot", "Trinket1Slot"]
BOTTOM = ["MainHandSlot", "SecondaryHandSlot", "RangedSlot"]

TILE_MIN, TILE_HEIGHT, ICON = 176, 64, 44
STATS_WIDTH = 330
BAR = 46
WIDE = 1180          # ab dieser Breite stehen die Werte neben dem Charakter


def _label(role: str, color: str, wrap: bool = False) -> QLabel:
    label = QLabel("")
    label.setFont(font(role))
    label.setWordWrap(wrap)
    restyle(label, f"color:{color};background:transparent;border:none;")
    return label


class ElidedLabel(QLabel):
    """Zeigt „…“ beim Zeichnen; `text()` bleibt vollständig."""

    def __init__(self, role: str, color: str):
        super().__init__("")
        self.setFont(font(role))
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._color = color

    def set_color(self, color: str):
        if color != self._color:
            self._color = color
            self.update()

    def minimumSizeHint(self) -> QSize:
        return QSize(20, self.fontMetrics().height())

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 2, self.fontMetrics().height())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(QColor(self._color))
        text = self.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.width())
        painter.drawText(self.rect(), int(self.alignment() | Qt.AlignVCenter), text)


class SlotTile(QFrame):
    """Ein Platz: Symbol, Name in Qualitätsfarbe, Stufe und Verzauberung, rechts der Wert mit Balken."""

    def __init__(self, slot: str, parent=None):
        super().__init__(parent)
        self.slot = slot
        self._info: dict = {}
        self.setMinimumWidth(TILE_MIN)
        self.setFixedHeight(TILE_HEIGHT)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        col = QVBoxLayout(self)
        col.setContentsMargins(ICON + 20, 7, 12, 7)
        col.setSpacing(0)
        self.caption = ElidedLabel("small", tokens.TEXT["faint"])
        self.name = ElidedLabel("ui", tokens.TEXT["primary"])
        self.sub = ElidedLabel("small", tokens.TEXT["muted"])
        self.value = _label("mono", tokens.TEXT["primary"])
        self.value.setAlignment(Qt.AlignRight | Qt.AlignTop)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self.caption, 1)
        top.addWidget(self.value)
        col.addLayout(top)
        col.addWidget(self.name)
        low = QHBoxLayout()
        low.setSpacing(8)
        low.addWidget(self.sub, 1)
        self._bar = QWidget()          # hält den Platz für den Balken frei
        self._bar.setFixedSize(BAR, 4)
        low.addWidget(self._bar)
        col.addLayout(low)
        col.addStretch(1)
        icon_store().changed.connect(self.update)
        self.set_info({})

    def set_info(self, info: dict):
        self._info = dict(info)
        self.caption.setText(info.get("caption", ""))
        empty = not info.get("name")
        self.name.setText(info.get("name") or "leer")
        self.name.set_color(info.get("text") or info.get("color")
                            or (tokens.TEXT["faint"] if empty else tokens.TEXT["primary"]))
        self.caption.set_color(info.get("captionColor") or tokens.TEXT["faint"])
        self.sub.setText(info.get("sub", ""))
        self.sub.set_color(info.get("subColor") or tokens.TEXT["muted"])
        self.value.setText(info.get("value", ""))
        self.value.setVisible(bool(info.get("value")))
        self.setToolTip(info.get("tip", ""))
        self._fit()
        self.update()

    def _fit(self):
        # Schmal gehört der Platz dem Text; die Zahl steht ja daneben.
        self._bar.setVisible(bool(self._info.get("share")) and self.width() >= 250)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        color = self._info.get("color")
        radius = tokens.RADIUS["md"]
        fill = QLinearGradient(rect.topLeft(), rect.topRight())
        base = tokens.SURFACE["raised"]
        fill.setColorAt(0.0, QColor(tokens.mix(color, base, 0.16) if color else base))
        fill.setColorAt(0.55, QColor(base))
        if self._info.get("name"):
            painter.setBrush(fill)
        else:
            painter.setBrush(QColor(tokens.SURFACE["sunken"]))
        painter.setPen(QColor(tokens.BORDER["base"]))
        painter.drawRoundedRect(rect, radius, radius)
        draw_icon(painter, QRectF(10, (self.height() - ICON) / 2, ICON, ICON), self._info.get("icon", ""),
                  self._info.get("caption", ""), color, dim=not self._info.get("name"))
        share = self._info.get("share")
        if isinstance(share, (int, float)) and share > 0 and not self._bar.isHidden():
            # Anteil am Wert der ganzen Ausrüstung, im Verhältnis zum stärksten Teil.
            width, y = float(BAR), self.height() - 18.0
            x = self.width() - 12 - width
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(tokens.SURFACE["sunken"]))
            painter.drawRoundedRect(QRectF(x, y, width, 4), 2, 2)
            painter.setBrush(QColor(color or tokens.TEXT["secondary"]))
            painter.drawRoundedRect(QRectF(x, y, max(4.0, width * min(share, 1.0)), 4), 2, 2)


class Portrait(QWidget):
    """Die Mitte: das Foto des Charakters oder sein Klassenwappen, auf einem Schein in Klassenfarbe."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 380)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._class = ""
        self._image: QPixmap | None = None
        self._hint = ""

    def set_state(self, class_name: str, image: QImage | None, hint: str = ""):
        self._class = class_name
        self._image = None if image is None or image.isNull() else QPixmap.fromImage(image)
        self._hint = hint
        self.update()

    def has_photo(self) -> bool:
        return self._image is not None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, tokens.RADIUS["lg"], tokens.RADIUS["lg"])
        painter.setClipPath(path)
        painter.fillRect(rect, QColor(tokens.SURFACE["sunken"]))
        icon = class_icon(self._class)
        color = class_color(self._class) if icon else tokens.TEXT["muted"]
        glow = QRadialGradient(rect.center().x(), rect.top() + rect.height() * 0.46, rect.height() * 0.62)
        glow.setColorAt(0.0, QColor(tokens.mix(color, tokens.SURFACE["sunken"], 0.30)))
        glow.setColorAt(0.55, QColor(tokens.mix(color, tokens.SURFACE["sunken"], 0.10)))
        glow.setColorAt(1.0, QColor(tokens.SURFACE["sunken"]))
        painter.fillRect(rect, glow)

        if self._image is not None:
            area = rect.adjusted(8, 12, -8, -6)
            size = self._image.size()
            scale = min(area.width() / size.width(), area.height() / size.height())
            w, h = size.width() * scale, size.height() * scale
            # Der Boden, auf dem die Figur steht.
            floor = QRadialGradient(area.center().x(), area.bottom() - 10, w * 0.6)
            floor.setColorAt(0.0, QColor(tokens.mix(tokens.BLACK, color, 0.72)))
            floor.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(floor)
            painter.drawEllipse(QRectF(area.center().x() - w * 0.5, area.bottom() - 26, w, 28))
            painter.drawPixmap(QRectF(area.center().x() - w / 2, area.bottom() - h, w, h), self._image,
                               QRectF(self._image.rect()))
        else:
            glyph = int(min(rect.width(), rect.height()) * 0.36)
            image = tinted_pixmap(icon or "charaktere", tokens.mix(color, tokens.SURFACE["sunken"], 0.75), glyph)
            painter.drawPixmap(int(rect.center().x() - glyph / 2), int(rect.top() + rect.height() * 0.42 - glyph / 2),
                               image)
            if self._hint:
                painter.setFont(font("small"))
                painter.setPen(QColor(tokens.TEXT["muted"]))
                painter.drawText(rect.adjusted(24, rect.height() * 0.70, -24, -16),
                                 int(Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap), self._hint)
        painter.setClipping(False)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QColor(tokens.BORDER["base"]))
        painter.drawPath(path)


class PaperDoll(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tiles: dict[str, SlotTile] = {}
        self._wide: bool | None = None
        self.outer = QGridLayout(self)
        self.outer.setContentsMargins(0, 0, 0, 0)
        self.outer.setHorizontalSpacing(16)
        self.outer.setVerticalSpacing(16)

        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        for column, slots in ((0, LEFT), (2, RIGHT)):
            for row, slot in enumerate(slots):
                self.tiles[slot] = SlotTile(slot)
                grid.addWidget(self.tiles[slot], row, column)
        self.portrait = Portrait()
        grid.addWidget(self.portrait, 0, 1, len(LEFT), 1)
        weapons = QHBoxLayout()
        weapons.setSpacing(12)
        for slot in BOTTOM:
            self.tiles[slot] = SlotTile(slot)
            weapons.addWidget(self.tiles[slot], 1)
        grid.addLayout(weapons, len(LEFT), 0, 1, 3)
        for column, stretch in ((0, 10), (1, 11), (2, 10)):
            grid.setColumnStretch(column, stretch)
        self.body = body

        self.center = QFrame()
        self.center.setObjectName("dollCenter")
        restyle(self.center, (
            f"QFrame#dollCenter{{background:{tokens.SURFACE['card']};"
            f"border:1px solid {tokens.BORDER['faint']};border-radius:{tokens.RADIUS['lg']}px;}}"
        ))
        ccol = QVBoxLayout(self.center)
        ccol.setContentsMargins(18, 16, 18, 16)
        ccol.setSpacing(6)
        self.title = _label("card", tokens.TEXT["primary"])
        self.subtitle = _label("small", tokens.TEXT["muted"], wrap=True)
        ccol.addWidget(self.title)
        ccol.addWidget(self.subtitle)
        self.lines = _label("body", tokens.TEXT["secondary"], wrap=True)
        ccol.addWidget(self.lines)
        self.stats = QGridLayout()
        self.stats.setHorizontalSpacing(12)
        self.stats.setVerticalSpacing(3)
        self.stats.setColumnStretch(0, 1)
        ccol.addSpacing(4)
        ccol.addLayout(self.stats)
        ccol.addStretch(1)
        self.foot = _label("small", tokens.TEXT["muted"], wrap=True)
        ccol.addWidget(self.foot)
        self._stat_labels: list[QLabel] = []
        self._arrange(True)

    # --------------------------------------------------

    def _arrange(self, wide: bool):
        if wide == self._wide:
            return
        self._wide = wide
        self.outer.removeWidget(self.body)
        self.outer.removeWidget(self.center)
        self.outer.addWidget(self.body, 0, 0)
        if wide:
            self.center.setMinimumWidth(STATS_WIDTH)
            self.center.setMaximumWidth(STATS_WIDTH + 40)
            self.outer.addWidget(self.center, 0, 1)
        else:
            self.center.setMinimumWidth(0)
            self.center.setMaximumWidth(16777215)
            self.outer.addWidget(self.center, 1, 0)
        self.outer.setColumnStretch(0, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange(event.size().width() >= WIDE)

    # --------------------------------------------------

    def set_data(self, slots: dict, center: dict):
        """
        slots: {Platz: {"caption", "name", "color", "text", "captionColor", "icon", "sub", "subColor", "value", "share", "tip"}}
        center: {"class", "title", "subtitle", "lines", "stats": [(Gruppe, [(Name, ohne, mit)])],
                 "foot", "photo": QImage|None, "hint"}
        """

        for slot, tile in self.tiles.items():
            tile.set_info(slots.get(slot) or {"caption": center.get("captions", {}).get(slot, slot)})
        self.portrait.set_state(center.get("class", ""), center.get("photo"), center.get("hint", ""))
        self.title.setText(center.get("title", ""))
        self.subtitle.setText(center.get("subtitle", ""))
        self.subtitle.setVisible(bool(center.get("subtitle")))
        self.lines.setText("\n".join(center.get("lines") or []))
        self.lines.setVisible(bool(center.get("lines")))

        for label in self._stat_labels:
            self.stats.removeWidget(label)
            label.deleteLater()
        self._stat_labels = []
        row = 0
        for group, rows in center.get("stats") or []:
            if not rows:
                continue
            head = self._add_stat(group, row, 0, tokens.TEXT["faint"], role="micro")
            head.setContentsMargins(0, 8 if row else 0, 0, 2)
            if any(plain for _, plain, _ in rows):
                for col, text in ((1, "ohne"), (2, "im Kampf")):
                    self._add_stat(text, row, col, tokens.TEXT["faint"], right=True)
            row += 1
            for name, plain, final in rows:
                self._add_stat(name, row, 0, tokens.TEXT["secondary"])
                self._add_stat(plain, row, 1, tokens.TEXT["muted"], right=True)
                self._add_stat(final, row, 2, tokens.TEXT["primary"], right=True)
                row += 1
        self.foot.setText(center.get("foot", ""))
        self.foot.setVisible(bool(center.get("foot")))

    def _add_stat(self, text: str, row: int, col: int, color: str, right: bool = False, role: str = "small") -> QLabel:
        label = _label(role, color)
        label.setText(text)
        label.setAlignment((Qt.AlignRight if right else Qt.AlignLeft) | Qt.AlignBottom)
        self.stats.addWidget(label, row, col)
        self._stat_labels.append(label)
        return label
