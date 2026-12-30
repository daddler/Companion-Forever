"""
Ansicht „Taschen“ der Sim-Seite (1.12.0): Teile aus Taschen und Bank
anklicken, vergleichen lassen, die beste Zusammenstellung sehen.

Zeichnet nur; gerechnet wird in core/sim/topgear_run.py.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.sim import enchant_run, topgear
from core.sim.history import SLOT_LABELS
from gui.pages.professions import muted_label, style_tree
from gui.theme import tokens
from gui.theme.fonts import font
from gui.theme.theme_manager import theme
from gui.theme.wow_colors import QUALITY_COLORS, QUALITY_TEXT
from gui.widgets.card import Card
from gui.widgets.enchant_view import METRIC_TEXT, percent
from gui.widgets.eyebrow import eyebrow_label
from gui.widgets.flow_layout import FlowLayout
from gui.widgets.icon_store import draw_icon, icon_store

INTRO = ("Klick an, was du vergleichen willst. Gerechnet wird jede Kombination mit dem, was du trägst – mit deinen "
         "Talenten und dem Kampf von oben, samt Effekten und Setboni.")

OLD_ADDON = ("Was in deinen Taschen liegt, weiß die Companion noch nicht. Dafür brauchst du WeintCodex 1.1.49.0 oder "
             "neuer: Log dich mit dem Charakter ein und klick im Spiel auf der Seite „Charakter“ auf „Sim bereitlegen“.")

NO_PIECES = "In Taschen und Bank liegt nichts, was dieser Charakter anlegen kann."

NO_BANK = "Die Bank fehlt: Öffne sie im Spiel einmal und leg den Sim neu bereit, dann stehen auch diese Teile hier."

TILE = QSize(232, 46)


def _thousands(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def plural(count: int, one: str, many: str) -> str:
    return f"{_thousands(count)} {one if count == 1 else many}"


class PieceTile(QAbstractButton):
    """Ein Teil: Symbol, Name in Qualitätsfarbe, Stufe und Ort. Das Getragene lässt sich nicht abwählen."""

    def __init__(self, piece, parent=None):
        super().__init__(parent)
        self.piece = piece
        self.worn = piece.where == "worn"
        self.setCheckable(not self.worn)
        self.setFixedSize(TILE)
        self.setFocusPolicy(Qt.NoFocus if self.worn else Qt.StrongFocus)
        if not self.worn:
            self.setCursor(Qt.PointingHandCursor)
        where = {"worn": "angelegt", "bank": "Bank", "bags": "Taschen"}.get(piece.where, "")
        parts = [f"Stufe {piece.ilvl}" if piece.ilvl else "", where, f"{piece.count}×" if piece.count > 1 else ""]
        self.sub = " · ".join(p for p in parts if p)
        self.setText(piece.label)
        self.setAccessibleName(f"{piece.label}, {self.sub}")
        self.setToolTip(f"{piece.label}\n{self.sub}")
        icon_store().changed.connect(self.update)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        accent, on = theme().accent_base(), self.isChecked()
        base = tokens.SURFACE["sunken" if self.worn else "raised"]
        if on:
            base = tokens.mix(accent, base, tokens.TINT_SURFACE)
        painter.setBrush(QColor(base))
        edge = accent if on or (self.isEnabled() and (self.underMouse() or self.hasFocus()) and not self.worn) \
            else tokens.BORDER["base"]
        painter.setPen(QPen(QColor(edge), 1.5 if on else 1.0))
        painter.drawRoundedRect(rect, tokens.RADIUS["md"], tokens.RADIUS["md"])
        quality = self.piece.quality
        draw_icon(painter, QRectF(7, 7, 32, 32), self.piece.icon, self.piece.label, QUALITY_COLORS.get(quality))
        room = self.width() - 48 - (28 if on else 10)
        painter.setFont(font("ui"))
        painter.setPen(QColor(QUALITY_TEXT.get(quality, tokens.TEXT["primary"])))
        painter.drawText(QRectF(48, 5, room, 19), Qt.AlignVCenter | Qt.AlignLeft,
                         painter.fontMetrics().elidedText(self.piece.label, Qt.ElideRight, int(room)))
        painter.setFont(font("small"))
        painter.setPen(QColor(tokens.TEXT["muted"]))
        painter.drawText(QRectF(48, 23, room, 17), Qt.AlignVCenter | Qt.AlignLeft,
                         painter.fontMetrics().elidedText(self.sub, Qt.ElideRight, int(room)))
        if on:
            x, y = self.width() - 23.0, self.height() / 2 - 7
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(accent))
            painter.drawEllipse(QRectF(x, y, 14, 14))
            painter.setPen(QPen(QColor(theme().accent_on_base()), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline([QRectF(x + dx, y + dy, 0, 0).topLeft() for dx, dy in ((3.8, 7.2), (6.2, 9.6), (10.4, 4.8))])


def _tree(columns: list) -> QTreeWidget:
    tree = QTreeWidget()
    tree.setColumnCount(len(columns))
    tree.setHeaderLabels(columns)
    style_tree(tree)
    bar = tree.header()
    bar.setStretchLastSection(False)
    for i in range(len(columns)):
        bar.setSectionResizeMode(i, QHeaderView.Stretch if i == 1 else QHeaderView.ResizeToContents)
    tree.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return tree


def _fit(tree: QTreeWidget):
    """So hoch wie die sichtbaren Zeilen - die Seite rollt, nicht der Baum."""

    rows = tree.topLevelItemCount()
    for i in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(i)
        rows += item.childCount() if item.isExpanded() else 0
    tree.ensurePolished()
    height = tree.sizeHintForRow(0) if rows else 0
    height = height if height > 0 else tree.fontMetrics().height() + 8
    tree.setFixedHeight(tree.header().sizeHint().height() + height * max(rows, 1) + 8)


def _text(rec: dict, item: str | None) -> str:
    return rec["pieces"].get(item, {}).get("name", "?") if item else "leer"


def row_text(rec: dict, group: str, row: dict) -> str:
    """Was mit dieser Zeile an der Stelle liegt: „Ring A + Ring B“; eine leere Schildhand bleibt weg."""

    now = topgear.full(rec, group, row)
    return " + ".join(_text(rec, text) for text in now.values() if text) or "leer"


def changes(rec: dict, row: dict) -> list[tuple[str, str, str | None]]:
    """[(Platz, was dort liegen soll, Itemstring)] in der Reihenfolge der Plätze."""

    return [(SLOT_LABELS[s], _text(rec, row["parts"][s]), row["parts"][s]) for s in SLOT_LABELS if s in row["parts"]]


def rank_text(rec: dict, row: dict, first: dict) -> str:
    """Ab Platz 2 zählt, was anders ist als bei Platz 1 - sonst beginnen alle Zeilen gleich."""

    def lies(of, slot):
        return of["parts"][slot] if slot in of["parts"] else rec["worn"].get(slot)

    if row is first:
        return "Die Zusammenstellung von oben" if topgear.winner(rec) is first else \
            " · ".join(f"{s}: {n}" for s, n, _t in changes(rec, row))
    other = [f"{name}: {_text(rec, lies(row, slot))}" for slot, name in SLOT_LABELS.items() if lies(row, slot) != lies(first, slot)]
    return "Wie Platz 1, aber " + " · ".join(other)


class GearResult(Card):
    """Das letzte Ergebnis: die beste Zusammenstellung, die Rangliste und die Rangliste je Platz."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.addWidget(eyebrow_label("DEINE BESTE AUSRÜSTUNG"))
        self.headline = QLabel()
        self.headline.setFont(font("title"))
        self.headline.setWordWrap(True)
        self.addWidget(self.headline)
        self.summary = muted_label()
        self.summary.setWordWrap(True)
        self.addWidget(self.summary)
        self.swap_box = QWidget()
        self.swaps = FlowLayout(self.swap_box, 6)
        self.addWidget(self.swap_box)
        self.rank_title = eyebrow_label("RANGLISTE DER ZUSAMMENSTELLUNGEN")
        self.addWidget(self.rank_title)
        self.ranks = _tree(["", "Zusammenstellung", "Unterschied"])
        self.ranks.setRootIsDecorated(False)
        self.addWidget(self.ranks)
        self.addWidget(eyebrow_label("RANGLISTE JE PLATZ"))
        self.tree = _tree(["Platz", "Teil", "Unterschied"])
        self.tree.setRootIsDecorated(True)
        self.tree.itemExpanded.connect(self._on_fold)
        self.tree.itemCollapsed.connect(self._on_fold)
        self.addWidget(self.tree)
        self.note = muted_label()
        self.note.setWordWrap(True)
        self.addWidget(self.note)

    def _on_fold(self, _item=None):
        _fit(self.tree)
        self.updateGeometry()

    def show_record(self, rec: dict | None, request=None):
        self.setVisible(bool(rec))
        self.ranks.clear()
        self.tree.clear()
        while (item := self.swaps.takeAt(0)) is not None:
            item.widget().hide()
            item.widget().deleteLater()
        if not rec:
            return
        what = METRIC_TEXT.get(rec.get("metric"), "Schaden")
        best, level = topgear.winner(rec), topgear.level_with(rec)
        changed = enchant_run.changed_slots(rec, request) if request is not None else []
        if best is None:
            self.headline.setText("Was du trägst, ist die beste Wahl.")
        elif rec.get("metric") == "dtps":
            self.headline.setText(f"{percent(best['pct']).lstrip('+')} weniger erlittener Schaden")
        else:
            self.headline.setText(f"{percent(best['pct'])} {what}")
        when = time.strftime("%d.%m. %H:%M", time.localtime(rec.get("at") or 0))
        lines = [f"Gemessen am {when} · {rec.get('fightText') or rec.get('title') or ''} · "
                 f"{plural(rec.get('measured') or 0, 'Zusammenstellung', 'Zusammenstellungen')} gerechnet."]
        if best is None:
            lines.append("Keine Kombination aus deiner Auswahl ist messbar besser.")
        elif level:
            lines.append(f"{plural(len(level), 'andere ist', 'andere sind')} praktisch gleich gut – "
                         "oben steht unter den besten die mit den wenigsten Wechseln.")
        if changed:
            lines.append("Du trägst inzwischen etwas anderes an ("
                         + ", ".join(SLOT_LABELS.get(s, s) for s in changed) + "): Die Messung gilt nicht mehr, bitte neu simmen.")
        self.summary.setText(" ".join(lines))

        if best is not None:
            for slot, name, text in changes(rec, best):
                info = rec["pieces"].get(text) or {}
                self.swaps.addWidget(SwapTile(slot, name if text else "bleibt leer", info))
        self.swap_box.setVisible(best is not None)

        muted = QColor(tokens.TEXT["muted"])
        rows = [r for r in rec["best"] if r["pct"] > 0][:10] if len(rec["groups"]) > 1 else []
        for index, row in enumerate(rows, 1):
            item = QTreeWidgetItem([f"{index}.", rank_text(rec, row, rec["best"][0]), percent(row["pct"])])
            item.setToolTip(1, "\n".join(f"{s}: {n}" for s, n, _t in changes(rec, row)))
            item.setToolTip(2, f"Unsicherheit ± {row['se']:.1f} %".replace(".", ","))
            item.setForeground(2, QColor(tokens.STATE_TEXT["ok"]) if topgear.clear(row) else muted)
            self.ranks.addTopLevelItem(item)
        self.ranks.setVisible(bool(rows))
        self.rank_title.setVisible(bool(rows))

        for group, name in topgear.GROUPS.items():
            if group in rec["groups"]:
                self.tree.addTopLevelItem(self._group_item(rec, group, name))

        notes = ["Je Platz zählt nur dieser eine Wechsel; zusammen bringt es nicht genau die Summe."]
        if rec.get("metric") == "dtps":
            notes.insert(0, "Plus heißt hier: weniger erlittener Schaden.")
        elif rec.get("metric") == "tps":
            notes.insert(0, "Gemessen ist nur Bedrohung – was dich länger leben lässt, zählt hier nicht.")
        if rec.get("dropped"):
            notes.append(f"Möglich waren {_thousands(rec.get('possible') or 0)} Zusammenstellungen. Damit es nicht ewig dauert, "
                         f"{'fiel' if rec['dropped'] == 1 else 'fielen'} vorher {rec['dropped']} einzeln schwache "
                         f"{'Möglichkeit' if rec['dropped'] == 1 else 'Möglichkeiten'} weg; Teile eines Sets zuletzt.")
        if rec.get("carried"):
            notes.append("Teile ohne Verzauberung wurden mit der gerechnet, die du an dem Platz jetzt hast.")
        notes += list(rec.get("warnings") or [])
        self.note.setText(" ".join(notes))
        _fit(self.ranks)
        _fit(self.tree)

    def _group_item(self, rec: dict, group: str, name: str) -> QTreeWidgetItem:
        rows = rec["groups"][group]
        ok, bad, muted = (QColor(c) for c in (tokens.STATE_TEXT["ok"], tokens.STATE_TEXT["error"], tokens.TEXT["muted"]))
        top = next((r for r in rows if not r.get("now")), None)
        now = next(r for r in rows if r.get("now"))
        if top and top["pct"] > 0 and topgear.clear(top):
            item = QTreeWidgetItem([name, row_text(rec, group, top), percent(top["pct"])])
            item.setForeground(2, ok)
        else:
            item = QTreeWidgetItem([name, row_text(rec, group, now) + " – nichts messbar Besseres", ""])
            item.setForeground(1, QColor(tokens.TEXT["secondary"]))
        for row in rows:
            child = QTreeWidgetItem(["jetzt" if row.get("now") else "", row_text(rec, group, row),
                                     "–" if row.get("now") else percent(row["pct"])])
            if row.get("now"):
                child.setForeground(0, muted)
            else:
                child.setToolTip(2, f"Unsicherheit ± {row['se']:.1f} %".replace(".", ","))
                child.setForeground(2, muted if not topgear.clear(row) else ok if row["pct"] > 0 else bad)
            item.addChild(child)
        return item


class SwapTile(QWidget):
    """Ein Wechsel der besten Zusammenstellung: Platz, neues Teil."""

    def __init__(self, slot: str, name: str, info: dict, parent=None):
        super().__init__(parent)
        self._slot, self._name, self._info = slot, name, info
        self.setFixedSize(TILE)
        where = {"worn": "schon angelegt, anderer Platz", "bank": "liegt in der Bank", "bags": "in den Taschen"}
        self.setToolTip("\n".join(x for x in (f"{slot}: {name}", where.get(info.get("where"), "")) if x))
        icon_store().changed.connect(self.update)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        quality = self._info.get("quality")
        painter.setBrush(QColor(tokens.SURFACE["raised"]))
        painter.setPen(QColor(tokens.BORDER["base"]))
        painter.drawRoundedRect(rect, tokens.RADIUS["md"], tokens.RADIUS["md"])
        draw_icon(painter, QRectF(7, 7, 32, 32), self._info.get("icon", ""), self._name, QUALITY_COLORS.get(quality),
                  dim=not self._info)
        room = self.width() - 58
        slot = self._slot + {"bank": " · Bank", "worn": " · schon angelegt"}.get(self._info.get("where"), "")
        painter.setFont(font("small"))
        painter.setPen(QColor(tokens.TEXT["muted"]))
        painter.drawText(QRectF(48, 5, room, 17), Qt.AlignVCenter | Qt.AlignLeft, slot)
        painter.setFont(font("ui"))
        painter.setPen(QColor(QUALITY_TEXT.get(quality, tokens.TEXT["primary" if self._info else "muted"])))
        painter.drawText(QRectF(48, 21, room, 19), Qt.AlignVCenter | Qt.AlignLeft,
                         painter.fontMetrics().elidedText(self._name, Qt.ElideRight, int(room)))


class GearView(QWidget):

    # Teile, Verzauberung übernehmen, Kennzahl ("" = nach Vorlage)
    measureRequested = Signal(object, bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        self.result = GearResult()
        column.addWidget(self.result)
        self.card = Card()
        column.addWidget(self.card)

        self._request, self._built, self._enabled, self._tank = None, None, False, False
        self._chosen: dict[str, set] = {}           # Charakter -> Itemstrings
        self.tiles: list[PieceTile] = []

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(eyebrow_label("WAS LIEGT IN DEINEN TASCHEN?"), 1)
        self.all_button, self.none_button = QPushButton("Alle"), QPushButton("Keine")
        for button, slot in ((self.all_button, self._on_all), (self.none_button, self._on_none)):
            button.setObjectName("secondary")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(slot)
            head.addWidget(button)
        self.card.root.addLayout(head)

        self.intro = QLabel()
        self.intro.setWordWrap(True)
        self.intro.setTextFormat(Qt.PlainText)
        self.intro.setStyleSheet(f"color:{tokens.TEXT['secondary']};background:transparent;")
        self.card.addWidget(self.intro)

        self.groups = QWidget()
        self.group_column = QVBoxLayout(self.groups)
        self.group_column.setContentsMargins(0, 0, 0, 0)
        self.group_column.setSpacing(10)
        self.card.addWidget(self.groups)

        self.foot = QWidget()
        foot = QHBoxLayout(self.foot)
        foot.setContentsMargins(0, 4, 0, 0)
        foot.setSpacing(10)
        self.carry = QCheckBox("Verzauberung übernehmen")
        self.carry.setChecked(True)
        self.carry.setToolTip("Ein Teil ohne Verzauberung bekommt die des angelegten.\n"
                              "Sonst schneidet ein Teil schlechter ab, nur weil es noch nicht verzaubert ist.\n"
                              "Teile mit eigener Verzauberung behalten ihre.")
        foot.addWidget(self.carry)
        foot.addStretch(1)
        self.metric_box = QComboBox()
        self.metric_box.addItem("nach Bedrohung", "tps")
        self.metric_box.addItem("nach erlittenem Schaden", "dtps")
        self.metric_box.setToolTip("Als Tank zählt beides – gemessen wird immer eins.")
        self.metric_box.currentIndexChanged.connect(self._update)
        foot.addWidget(self.metric_box)
        self.button = QPushButton("Auswahl simmen")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self._on_measure)
        foot.addWidget(self.button)
        self.card.addWidget(self.foot)

        self.count = muted_label()
        self.count.setWordWrap(True)
        self.card.addWidget(self.count)
        self.show_request(None, None)

    # -------------------------------------------------- Auswahl

    def show_request(self, request, rec: dict | None):
        self._request = request
        self.result.show_record(rec, request)
        key = getattr(request, "key", "")
        if key and key not in self._chosen and rec:
            self._chosen[key] = set(rec.get("chosen") or [])
        self._build()
        self._update()

    def _build(self):
        """Kacheln nur neu bauen, wenn sich etwas geändert hat - die Seite zeichnet oft."""

        req = self._request
        worn = topgear.worn_of(req) if req is not None else {}
        stock = topgear.stock_of(req) if req is not None else []
        state = (getattr(req, "key", ""), tuple(sorted((s, p.text) for s, p in worn.items())), tuple(stock))
        if state == self._built:
            return
        self._built = state
        while (item := self.group_column.takeAt(0)) is not None:
            item.widget().hide()
            item.widget().deleteLater()
        self.tiles = []
        chosen = self._chosen.get(state[0], set())
        for group, pieces in topgear.grouped([p for p in stock if not p.unusable]).items():
            if not pieces:
                continue
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(12)
            name = QLabel(topgear.GROUPS[group])
            name.setFont(font("ui"))
            name.setFixedSize(92, TILE.height())
            name.setStyleSheet(f"color:{tokens.TEXT['secondary']};background:transparent;")
            line.addWidget(name, 0, Qt.AlignTop)
            box = QWidget()
            flow = FlowLayout(box, 6)
            for piece in [worn[s] for s in topgear.slots_of(group) if s in worn] + pieces:
                tile = PieceTile(piece)
                if not tile.worn:
                    tile.setChecked(piece.text in chosen)
                    tile.toggled.connect(self._on_toggled)
                    self.tiles.append(tile)
                flow.addWidget(tile)
            line.addWidget(box, 1)
            self.group_column.addWidget(row)

    def chosen(self) -> list:
        return [t.piece for t in self.tiles if t.isChecked()]

    def _remember(self):
        if self._request is not None:
            self._chosen[self._request.key] = {p.text for p in self.chosen()}

    def _on_toggled(self, _on: bool = False):
        self._remember()
        self._update()

    def _set_all(self, wanted):
        for tile in self.tiles:
            tile.blockSignals(True)
            tile.setChecked(wanted(tile.piece))
            tile.blockSignals(False)
            tile.update()
        self._on_toggled()

    def _on_none(self, _checked: bool = False):
        self._set_all(lambda _piece: False)

    def _on_all(self, _checked: bool = False):
        """So viele, wie auf einmal gehen - die höchsten zuerst, reihum je Platz."""

        texts = {p.text for p in topgear.most([t.piece for t in self.tiles])}
        self._set_all(lambda piece: piece.text in texts)

    # -------------------------------------------------- Zustand

    def set_state(self, enabled: bool, tank: bool):
        self._enabled, self._tank = enabled, tank
        self._update()

    def chosen_metric(self) -> str:
        return self.metric_box.currentData() if self._tank else ""

    def _update(self, *_args):
        req = self._request
        stock = getattr(req, "stock", None)
        pieces, chosen = bool(self.tiles), self.chosen()
        self.groups.setVisible(pieces)
        self.foot.setVisible(pieces)
        self.all_button.setVisible(pieces)
        self.none_button.setVisible(pieces)
        self.none_button.setEnabled(bool(chosen))
        self.metric_box.setVisible(self._tank)
        for w in (self.groups, self.carry, self.metric_box, self.all_button):
            w.setEnabled(self._enabled or not chosen)
        self.intro.setText(INTRO if pieces else OLD_ADDON if stock is None else NO_PIECES)

        notes = []
        why = topgear.too_many(chosen)
        if chosen and why:
            notes.append(why + " Nimm ein paar weg.")
        elif chosen:
            total = topgear.combinations(req, chosen)
            limit = topgear.LIMITS[self.chosen_metric() or "dps"]
            text = f"{plural(len(chosen), 'Teil', 'Teile')} gewählt – {plural(total, 'Zusammenstellung', 'Zusammenstellungen')}."
            if total > limit:
                text += (" Das sind zu viele auf einmal: Erst wird jedes Teil einzeln gerechnet, die schwächsten fallen weg, "
                         f"und aus dem Rest entstehen höchstens {_thousands(limit)}.")
            notes.append(text)
        if stock is not None:
            hidden = len([p for p in topgear.stock_of(req) if p.unusable])
            if hidden:
                notes.append(f"{plural(hidden, 'Teil fehlt', 'Teile fehlen')} hier, weil dein Charakter "
                             f"{'es' if hidden == 1 else 'sie'} nicht benutzen kann.")
            if stock.get("bank") is None:
                notes.append(NO_BANK)
        self.count.setText(" ".join(notes))
        self.count.setVisible(bool(notes))
        self.button.setEnabled(self._enabled and bool(chosen) and not why)

    def _on_measure(self, _checked: bool = False):
        chosen = self.chosen()
        if chosen and not topgear.too_many(chosen):
            self.measureRequested.emit(chosen, self.carry.isChecked(), self.chosen_metric())
