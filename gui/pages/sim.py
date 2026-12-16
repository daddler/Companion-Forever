"""
Sim - Statgewichte für die angelegte Ausrüstung, gerechnet mit wowsims.

Neu in 1.0.12, Phase 2 von docs/sim-bridge.md. WeintCodex legt je
Charakter eine Anfrage in den Spielstand (Ausrüstung, Talente, Berufe,
Stufe 60); diese Seite liest sie, rechnet auf Klick mit wowsims/forever
(MIT, lokal, kein Netz außer dem einmaligen Herunterladen) und schreibt
das Ergebnis nach `data/companion_sim.lua` des Addons. Im Spiel ist es
nach dem nächsten /reload da.

Erst ab Stufe 60 nutzbar (Wunsch des Besitzers, Dezember 2026): die Liste
zeigt nur Charaktere, deren Stufe bekannt und mindestens 60 ist; ohne einen
solchen ist die Seite gesperrt und sagt, warum. Unbekannt ist nicht 60.

Gelesen wird im Thread des Laders aus `on_enter()`, gerechnet in einem
Thread von `SimRun`; `refresh()` zeichnet nur. In den Spielstand
schreibt diese Seite nie.
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.sim import catalog, service, wowsims
from core.sim.requests import SIM_LEVEL
from gui.controllers.saved_loader import SavedDataLoader
from gui.pages._page import Page
from gui.pages.professions import muted_label, style_tree
from gui.widgets.card import Card
from gui.widgets.empty_state import EmptyState
from gui.widgets.eyebrow import eyebrow_label


#
# Deutsche Namen der Werte. Was hier fehlt, steht so da, wie wowsims es
# nennt - lieber ein englisches Wort als ein erfundenes deutsches.
#

STAT_LABELS = {
    "Strength": "Stärke",
    "Agility": "Beweglichkeit",
    "Stamina": "Ausdauer",
    "Intellect": "Intelligenz",
    "Spirit": "Willenskraft",
    "SpellPower": "Zaubermacht",
    "SpellDamage": "Zauberschaden",
    "HealingPower": "Heilung",
    "ArcaneDamage": "Arkanschaden",
    "FireDamage": "Feuerschaden",
    "FrostDamage": "Frostschaden",
    "HolyDamage": "Heiligschaden",
    "NatureDamage": "Naturschaden",
    "ShadowDamage": "Schattenschaden",
    "SpellPiercing": "Zauberdurchschlag",
    "AttackPower": "Angriffskraft",
    "RangedAttackPower": "Distanzangriffskraft",
    "FeralAttackPower": "Angriffskraft in Tiergestalt",
    "ArmorPenetration": "Rüstungsdurchschlag",
    "HitRating": "Trefferwertung",
    "CritRating": "Kritische Trefferwertung",
    "HasteRating": "Tempowertung",
    "ExpertiseRating": "Waffenkunde",
    "SpellHitRating": "Zaubertrefferwertung",
    "SpellCritRating": "Kritische Zaubertrefferwertung",
    "SpellHasteRating": "Zaubertempowertung",
    "MP5": "Mana alle 5 s",
    "Armor": "Rüstung",
    "BonusArmor": "Zusätzliche Rüstung",
    "Defense": "Verteidigung",
    "DefenseRating": "Verteidigungswertung",
    "DodgeRating": "Ausweichwertung",
    "ParryRating": "Parierwertung",
    "BlockRating": "Blockwertung",
    "BlockValue": "Blockwert",
    "Health": "Gesundheit",
    "Mana": "Mana",
    "ArmorNoMods": "Rüstung (ohne Boni)",
    "PhysicalDamage": "Körperlicher Schaden",
    "HP5": "Gesundheit alle 5 s",
    "MainHandDps": "DPS Waffenhand (je 1 DPS)",
    "OffHandDps": "DPS Schildhand (je 1 DPS)",
    "RangedDps": "DPS Distanzwaffe (je 1 DPS)",
    #
    # Pseudowerte in Prozent: ihr Gewicht gilt je 1 %, nicht je Punkt -
    # ohne den Zusatz sähe 4,5 für Zaubertreffer wie ein Wertungspunkt aus.
    #
    "RangedHitPercent": "Distanztreffer (je 1 %)",
    "RangedCritPercent": "Distanzkrit (je 1 %)",
    "SchoolHitPercentArcane": "Zaubertreffer Arkan (je 1 %)",
    "SchoolHitPercentFire": "Zaubertreffer Feuer (je 1 %)",
    "SchoolHitPercentFrost": "Zaubertreffer Frost (je 1 %)",
    "SchoolHitPercentHoly": "Zaubertreffer Heilig (je 1 %)",
    "SchoolHitPercentShadow": "Zaubertreffer Schatten (je 1 %)",
    "FeralCombatSkill": "Waffenfertigkeit Tiergestalt (je Punkt)",
}

METRIC_LABELS = {
    "dps": "Schaden",
    "hps": "Heilung",
    "tps": "Bedrohung",
    "dtps": "erlittener Schaden",
    "tmi": "Tankgefahr (TMI)",
    "p_death": "Todeswahrscheinlichkeit",
}


def stat_label(name: str) -> str:
    return STAT_LABELS.get(name, name)


def ratio_text(ratios) -> str:
    """Woraus die Gewichte gemischt sind, in Worten."""

    if not isinstance(ratios, (list, tuple)):
        return ""
    parts = []
    for metric, value in zip(service.results.METRICS, ratios):
        if value:
            parts.append(f"{METRIC_LABELS.get(metric, metric)} × {value:g}")
    return " + ".join(parts)


def _loader(manager) -> SavedDataLoader:

    loader = getattr(manager, "_sim_loader", None)

    if loader is None:

        loader = SavedDataLoader(manager, service.overview, service.SimOverview, "SimLoad")

        try:
            manager._sim_loader = loader

        except AttributeError:
            pass

    return loader


class SimPage(Page):

    # Aus dem Rechenthread in den Hauptthread.
    simStatus = Signal(str)
    simProgress = Signal(int, int)
    simFinished = Signal(object, str)

    def __init__(self, manager, parent=None):

        super().__init__(manager, "SIM", "Statgewichte für deine Ausrüstung.", parent)

        self.loader = _loader(manager)

        self.data = self.loader.result

        self.run = None

        self._run_key = None

        self.reload_button = QPushButton("Neu einlesen")

        self.reload_button.setObjectName("secondary")

        self.reload_button.setCursor(Qt.PointingHandCursor)

        self.reload_button.clicked.connect(self._reload)

        self.header.addAction(self.reload_button)

        self.loader.changed.connect(self._on_loaded)

        self.loader.busy.connect(self.reload_button.setDisabled)

        self.simStatus.connect(self._on_status)

        self.simProgress.connect(self._on_progress)

        self.simFinished.connect(self._on_finished)

        self.stack = QStackedWidget()

        self.empty = EmptyState("SIM", "Noch keine Sim-Anfrage", "", icon="academy")

        self.stack.addWidget(self.empty)

        content = QWidget()

        column = QVBoxLayout(content)

        column.setContentsMargins(0, 0, 0, 0)

        #
        # Charaktere
        #

        chars = Card()

        chars.addWidget(eyebrow_label("CHARAKTERE MIT SIM-ANFRAGE"))

        self.tree = QTreeWidget()

        self.tree.setColumnCount(4)

        self.tree.setHeaderLabels(["Charakter", "Klasse", "Anfrage", "Ergebnis"])

        self.tree.setRootIsDecorated(False)

        self.tree.setMinimumHeight(140)

        style_tree(self.tree)

        head = self.tree.header()

        head.setSectionResizeMode(0, QHeaderView.Stretch)

        for i in (1, 2, 3):
            head.setSectionResizeMode(i, QHeaderView.ResizeToContents)

        self.tree.currentItemChanged.connect(lambda *_: self._on_selected())

        chars.addWidget(self.tree, 1)

        column.addWidget(chars, 2)

        #
        # Rechnen
        #

        controls = Card()

        controls.addWidget(eyebrow_label("RECHNEN"))

        row = QWidget()

        line = QHBoxLayout(row)

        line.setContentsMargins(0, 0, 0, 0)

        self.template_box = QComboBox()

        self.template_box.setToolTip(
            "Die Vorlage von wowsims: Begegnung, Buffs, Rotation. Die Talente "
            "kommen aus dem Spiel; die Vorlage mit den ähnlichsten ist vorgewählt."
        )

        line.addWidget(self.template_box, 1)

        self.solo_box = QCheckBox("Allein statt Schlachtzug")

        self.solo_box.setToolTip("Ein Ziel, 60 Sekunden, ohne Buffs der Gruppe - fürs Leveln und Farmen.")

        self.solo_box.toggled.connect(lambda *_: self._fill_templates())

        line.addWidget(self.solo_box)

        self.iterations_box = QComboBox()

        for n in service.ITERATIONS:
            self.iterations_box.addItem(f"{n:,} Durchläufe".replace(",", "."), n)

        self.iterations_box.setCurrentIndex(service.ITERATIONS.index(service.DEFAULT_ITERATIONS))

        self.iterations_box.setToolTip("Mehr Durchläufe: genauer, dauert länger.")

        line.addWidget(self.iterations_box)

        self.start_button = QPushButton("Sim starten")

        self.start_button.setCursor(Qt.PointingHandCursor)

        self.start_button.clicked.connect(self._start)

        line.addWidget(self.start_button)

        self.cancel_button = QPushButton("Abbrechen")

        self.cancel_button.setObjectName("secondary")

        self.cancel_button.setCursor(Qt.PointingHandCursor)

        self.cancel_button.clicked.connect(self._cancel)

        self.cancel_button.setVisible(False)

        line.addWidget(self.cancel_button)

        controls.addWidget(row)

        self.progress = QProgressBar()

        self.progress.setTextVisible(False)

        self.progress.setFixedHeight(6)

        self.progress.setVisible(False)

        controls.addWidget(self.progress)

        self.status = muted_label()

        controls.addWidget(self.status)

        column.addWidget(controls)

        #
        # Ergebnis
        #

        result = Card()

        result.addWidget(eyebrow_label("STATGEWICHTE"))

        self.result_head = muted_label()

        result.addWidget(self.result_head)

        self.weights = QTreeWidget()

        self.weights.setColumnCount(3)

        self.weights.setHeaderLabels(["Wert", "Gewicht", "± Unsicherheit"])

        self.weights.setRootIsDecorated(False)

        self.weights.setMinimumHeight(200)

        style_tree(self.weights)

        whead = self.weights.header()

        whead.setSectionResizeMode(0, QHeaderView.Stretch)

        for i in (1, 2):
            whead.setSectionResizeMode(i, QHeaderView.ResizeToContents)

        result.addWidget(self.weights, 1)

        self.result_foot = muted_label()

        result.addWidget(self.result_foot)

        column.addWidget(result, 3)

        self.stack.addWidget(content)

        self.addWidget(self.stack, 1)

        self._show_empty()

    # --------------------------------------------------

    def on_enter(self):

        self.loader.request()

    def _reload(self):

        self.loader.request(force=True)

    def _on_loaded(self, data):

        self.data = data

        self.refresh()

    # --------------------------------------------------

    def _show_empty(self):

        if not wowsims.supported():

            title, text = (
                "Auf diesem System nicht verfügbar",
                "wowsims gibt es für Windows, Linux und macOS auf 64 Bit (x86 und ARM).",
            )

        elif not getattr(self.manager.state, "wow_path", None):

            title, text = (
                "Kein Spielordner gefunden",
                "Die Sim-Anfragen stehen im Spielstand von WeintCodex. Lege unter "
                "Einstellungen den Ordner von World of Warcraft: Forever fest.",
            )

        elif self.data.error and not self.data.characters:

            title, text = (
                "Spielstand nicht lesbar",
                f"WeintCodex.lua konnte nicht gelesen werden. ({self.data.error})",
            )

        elif self.data.characters and not self._eligible():

            title, text = (
                f"Sim ab Stufe {SIM_LEVEL}",
                f"wowsims rechnet nur Stufe {SIM_LEVEL}, darum ist diese Seite erst dann "
                f"nutzbar. Sobald ein Charakter Stufe {SIM_LEVEL} erreicht, fragt WeintCodex "
                "beim zweiten Einloggen, ob es für ihn Sims anfragen soll - danach steht er "
                "hier.",
            )

        else:

            title, text = (
                "Noch keine Sim-Anfrage",
                "Auf Stufe 60 fragt WeintCodex beim zweiten Einloggen, ob es für diesen "
                "Charakter Sims anfragen soll - oder im Spiel: /wc sim an. Die Anfrage "
                "steht nach dem nächsten Ausloggen oder /reload hier.",
            )

        self.empty.title.setText(title)

        self.empty.explanation.setText(text)

        self.stack.setCurrentIndex(0)

    def _eligible(self) -> list:
        """Nur Charaktere mit bekannter Stufe ab SIM_LEVEL."""

        return [req for req in self.data.characters if req.at_level]

    def refresh(self):

        if not wowsims.supported() or not self._eligible():

            self._show_empty()

            return

        self.stack.setCurrentIndex(1)

        selected = self._selected_key()

        self.tree.blockSignals(True)

        self.tree.clear()

        current = None

        for req in self._eligible():

            record = self.data.store.get(req.key)

            if req.enabled is False:
                state = "ausgeschaltet"
            elif not req.has_request:
                state = "noch keine"
            elif req.problems():
                state = "unvollständig"
            else:
                state = time.strftime("%d.%m. %H:%M", time.localtime(req.updated)) if req.updated else "da"

            if not record:
                done = "-"
            elif service.stale(req, record):
                done = "veraltet"
            else:
                done = time.strftime("%d.%m. %H:%M", time.localtime(record.get("at") or 0))

            item = QTreeWidgetItem([req.name + " – " + req.realm, catalog.class_label(req.class_token), state, done])

            item.setData(0, Qt.UserRole, req.key)

            self.tree.addTopLevelItem(item)

            if req.key == selected:
                current = item

        if current is None and self.tree.topLevelItemCount():
            current = self.tree.topLevelItem(0)

        self.tree.setCurrentItem(current)

        self.tree.blockSignals(False)

        self.header.setTitle(self._title())

        self._on_selected()

    def _title(self) -> str:

        n = sum(1 for c in self._eligible() if c.has_request)

        if n == 0:
            return "Noch keine Anfrage aus dem Spiel."

        return "Ein Charakter wartet auf einen Sim." if n == 1 else f"{n} Charaktere mit Sim-Anfrage."

    # --------------------------------------------------

    def _selected_key(self):

        item = self.tree.currentItem()

        return item.data(0, Qt.UserRole) if item is not None else None

    def _selected(self):

        key = self._selected_key()

        return self.data.get(key) if key else None

    def _on_selected(self):

        self._fill_templates()

        self._show_result()

        self._update_buttons()

    def _fill_templates(self):

        req = self._selected()

        self.template_box.clear()

        if req is None or not req.class_token:
            return

        cls = catalog.CLASS_FILES.get(req.class_token.upper(), "")

        tal = catalog.talent_string(cls, req.talents or {}) if cls else None

        solo = self.solo_box.isChecked()

        best, why = catalog.choose(req.class_token, tal, solo=solo) if tal else (None, "")

        if best is not None:
            self.template_box.addItem(f"Automatisch: {best.title}", None)

        for t in catalog.candidates(req.class_token, "solo" if solo else None):

            if not solo and t.variant == "solo":
                continue

            self.template_box.addItem(t.title, t.id)

        if best is None and why:
            self.status.setText(why)

    def _show_result(self):

        req = self._selected()

        record = self.data.store.get(req.key) if req else None

        self.weights.clear()

        if not record:

            self.result_head.setText("Für diesen Charakter wurde noch nicht gerechnet.")

            self.result_foot.setText("")

            return

        when = time.strftime("%d.%m.%Y %H:%M", time.localtime(record.get("at") or 0))

        head = f"{record.get('title', '?')} · {record.get('iterations', '?')} Durchläufe · {when}"

        if service.stale(req, record):
            head += " · Ausrüstung oder Talente haben sich seitdem geändert – neu rechnen."

        self.result_head.setText(head)

        ep = record.get("ep") or {}

        se = record.get("se") or {}

        ref = record.get("ref") or ""

        for name, value in sorted(ep.items(), key=lambda kv: -abs(kv[1])):

            err = se.get(name)

            item = QTreeWidgetItem([
                stat_label(name) + (" (Bezug = 1)" if name == ref else ""),
                f"{value:.2f}",
                f"{err:.2f}" if isinstance(err, (int, float)) else "?",
            ])

            item.setToolTip(0, name)

            self.weights.addTopLevelItem(item)

        foot = []

        mix = ratio_text(record.get("ratios"))

        if mix:
            foot.append(f"Gewichtet nach {mix}.")

        foot.append(
            f"Gewicht = Gewinn je Punkt im Verhältnis zu 1 Punkt {stat_label(ref)}. "
            "Die Unsicherheit ist eine Standardabweichung; liegen zwei Werte näher "
            "beieinander, sagt der Sim nicht, welcher besser ist."
        )

        bulk = record.get("bulk") or {}

        if bulk:
            clear = sum(1 for b in bulk.values()
                        if isinstance(b.get("se"), (int, float)) and abs(b.get("pct", 0)) > 2 * b["se"])
            foot.append(
                f"Bulk-Sim: {len(bulk)} Gegenstände aus Taschen und Auktionshaus gemessen, "
                f"{clear} davon mit messbarem Unterschied – mit Effekten und Setboni. "
                "Das Ergebnis steht im Spiel im Tooltip."
            )
        elif req and req.candidates:
            foot.append(f"Das Addon hat {len(req.candidates)} Gegenstände zum Messen vorgeschlagen – "
                        "beim nächsten Sim misst die Companion sie mit.")

        for warning in record.get("warnings") or []:
            foot.append("Hinweis: " + warning)

        foot.append(f"Gerechnet mit wowsims/forever {record.get('wowsims', '')} (MIT).")

        self.result_foot.setText("\n".join(foot))

    # --------------------------------------------------

    def _update_buttons(self):

        running = self.run is not None

        req = self._selected()

        self.start_button.setVisible(not running)

        self.cancel_button.setVisible(running)

        self.progress.setVisible(running)

        ok = req is not None and req.has_request and not req.problems()

        self.start_button.setEnabled(ok and self.template_box.count() > 0)

        for w in (self.template_box, self.solo_box, self.iterations_box, self.tree):
            w.setEnabled(not running)

        if not running and req is not None and not ok:

            problems = req.problems()

            if req.enabled is False:
                self.status.setText("Für diesen Charakter sind Sims im Spiel ausgeschaltet (/wc sim an).")
            elif problems:
                self.status.setText(" ".join(problems))

    def _start(self):

        req = self._selected()

        if req is None or self.run is not None:
            return

        self.progress.setRange(0, 0)

        self.status.setText("")

        self._run_key = req.key

        self.run = service.SimRun(
            req,
            self.template_box.currentData(),
            self.solo_box.isChecked(),
            int(self.iterations_box.currentData()),
            getattr(self.manager.state, "addon_path", None),
            status=self.simStatus.emit,
            progress=self.simProgress.emit,
            finished=self.simFinished.emit,
        )

        self._update_buttons()

        self.run.start()

    def _cancel(self):

        if self.run is not None:

            self.run.cancel()

            self.status.setText("Wird abgebrochen …")

    def _on_status(self, text: str):

        self.status.setText(text)

    def _on_progress(self, done: int, total: int):

        if total > 0:

            self.progress.setRange(0, total)

            self.progress.setValue(done)

    def _on_finished(self, record, error: str):

        self.run = None

        if error:

            self.status.setText(error)

        else:

            self.data.store[self._run_key] = record

            self.status.setText(
                "Fertig. Im Spiel nach /reload unter WeintCodex sichtbar."
                if not any("nicht geschrieben" in w for w in record.get("warnings") or [])
                else "Fertig, aber die Datei fürs Addon konnte nicht geschrieben werden."
            )

        self._update_buttons()

        self.refresh()
