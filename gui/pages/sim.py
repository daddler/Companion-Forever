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

import os
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QHeaderView,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.sim import catalog, enchant_run, history, service, topgear_run, wowsims
from core.sim import fight as sim_fight
from core.sim import fights as sim_fights
from core.sim import hunter as sim_hunter
from core.sim import change as sim_change
from core.sim import watch as sim_watch
from core.sim import profiles as sim_profiles
from core.sim import results as sim_results
from core.sim.requests import SIM_LEVEL
from gui.controllers.saved_loader import SavedDataLoader
from gui.pages._page import Page
from gui.pages.professions import muted_label, style_tree
from gui.widgets.card import Card
from gui.widgets.empty_state import EmptyState
from gui.widgets.eyebrow import eyebrow_label
from core.sim import casts as sim_casts
from core.sim import icons as sim_icons
from core.sim import names as sim_names
from gui.theme import tokens
from gui.widgets.ability_table import AbilityTable
from gui.widgets.bar_delegate import BAR_ROLE, BarDelegate, fit_tree
from gui.widgets.cast_timeline import CastTimeline
from gui.widgets.enchant_view import EnchantView
from gui.widgets.gear_view import GearView
from gui.widgets.fight_editor import FightEditor
from gui.widgets.fitted_stack import FittedStack, SideBySide
from gui.widgets.icon_store import icon_store
from gui.widgets.paperdoll import PaperDoll
from gui.widgets.sim_hero import SimHero
from gui.widgets.talenttree import TalentEditor
from gui.widgets.segmented_control import SegmentedControl
from gui.theme.fonts import font
from gui.theme.restyle import restyle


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
    "ArcaneResistance": "Arkanwiderstand",
    "FireResistance": "Feuerwiderstand",
    "FrostResistance": "Frostwiderstand",
    "NatureResistance": "Naturwiderstand",
    "ShadowResistance": "Schattenwiderstand",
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


# Plätze, für die es Verzauberungen gibt, die fast jeder nutzen kann. Kopf,
# Schultern und Beine brauchen Ruf oder seltene Funde: dort fehlt nichts.
ENCHANT_SLOTS = {"BackSlot", "ChestSlot", "WristSlot", "HandsSlot", "FeetSlot", "MainHandSlot"}

STAT_GROUPS = (
    ("Grundwerte", ("Strength", "Agility", "Stamina", "Intellect", "Spirit", "Health", "Mana", "Armor")),
    ("Angriff und Zauber", tuple(n for n in history.STAT_ROWS if n not in (
        "Strength", "Agility", "Stamina", "Intellect", "Spirit", "Health", "Mana", "Armor"))),
)

POOL_LABELS = {"mana": "Mana", "energy": "Energie", "rage": "Wut", "focus": "Fokus"}


# Ansichten im Stapel - in dieser Reihenfolge angelegt.
WEIGHTS, ABILITIES, TALENTS, DETAILS, DOLL, TIMELINE, HISTORY, ENCHANTS, GEAR = range(9)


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


def _number(value: float) -> str:
    """1234.5 -> "1.234,5" (deutsch)."""

    return f"{value:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _amount(value) -> str:
    """Menge ohne unnötige Nachkommastellen: 12 -> "12", 34.52 -> "34,52"."""

    if not isinstance(value, (int, float)):
        return ""
    if float(value).is_integer():
        return f"{int(value):,}".replace(",", ".")
    return f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")


# Prozentwerte in der Charakteransicht (Namen der Pseudowerte von wowsims).
PCT_LABELS = {
    "MeleeHitPercent": "Treffer Nahkampf", "MeleeCritPercent": "Krit Nahkampf",
    "RangedHitPercent": "Treffer Distanz", "RangedCritPercent": "Krit Distanz",
    "SpellHitPercent": "Treffer Zauber", "SpellCritPercent": "Krit Zauber",
    "DodgePercent": "Ausweichen", "ParryPercent": "Parieren", "BlockPercent": "Blocken",
}


def metric_text(metrics, key: str, short: bool = False) -> str:
    """"686,7 ± 0,6" - oder "" wenn nicht gemessen (nie 0)."""

    m = (metrics or {}).get(key)
    if not isinstance(m, dict) or not isinstance(m.get("avg"), (int, float)):
        return ""
    if short:
        return _number(m["avg"])
    se = m.get("se")
    return _number(m["avg"]) + (f" ± {_number(se)}" if isinstance(se, (int, float)) else "")


def metrics_line(metrics) -> str:
    """Alle gemessenen Mittelwerte in einer Zeile."""

    parts = []
    for key, label in history.METRIC_LABELS.items():
        text = metric_text(metrics, key)
        if text:
            parts.append(f"{label}: {text}")
    return " · ".join(parts)


def heals(run: dict | None) -> bool:
    """Wird dieser Lauf an der Heilung gemessen (Heiler) statt am Schaden?"""

    ratios = list((run or {}).get("ratios") or []) + [0, 0]
    return bool(ratios[1]) and not ratios[0]


def measured_by(run: dict | None) -> tuple[str, str]:
    """(Schlüssel der Mittelwerte, deutsches Wort): woran der Lauf gemessen wird."""

    return ("hps", "Heilung") if heals(run) else ("dps", "Schaden")


def compare_line(run: dict, other: dict | None) -> str:
    """
    Schaden (bei Heilern Heilung) gegenüber dem Lauf, von dem eine Wiederholung ausging. Unter
    zwei Standardfehlern der Differenz: kein messbarer Unterschied - wie
    im Tooltip von WeintCodex, damit Rauschen nicht als Gewinn erscheint.
    """

    key, what = measured_by(run)
    a = ((run or {}).get("metrics") or {}).get(key) or {}
    b = ((other or {}).get("metrics") or {}).get(key) or {}
    if "avg" not in a or "avg" not in b:
        return ""
    diff = float(a["avg"]) - float(b["avg"])
    se = (float(a.get("se") or 0) ** 2 + float(b.get("se") or 0) ** 2) ** 0.5
    sign = "+" if diff >= 0 else "−"
    text = f"Gegenüber dem Ausgangslauf: {sign}{_number(abs(diff))} ± {_number(se)} {what} pro Sekunde"
    if abs(diff) < 2 * se or diff == 0:
        return text + " – kein messbarer Unterschied (unter zwei Standardfehlern)."
    return text + (f" – mehr {what}." if diff > 0 else f" – weniger {what}.")


def _loader(manager) -> SavedDataLoader:

    loader = getattr(manager, "_sim_loader", None)

    if loader is None:

        loader = SavedDataLoader(manager, service.overview, service.SimOverview, "SimLoad")

        try:
            manager._sim_loader = loader

        except AttributeError:
            pass

    return loader


def text_label() -> QLabel:
    """Wie `muted_label`, aber zum Lesen statt als Randnotiz (1.8.0)."""

    label = muted_label()

    label.setFont(font("body"))

    restyle(label, f"color:{tokens.TEXT['secondary']};background:transparent;")

    return label


class StatusLabel(QLabel):
    """Eine Meldung, die ohne Text keinen Platz nimmt."""

    def __init__(self):

        super().__init__("")

        self.setFont(font("body"))

        self.setWordWrap(True)

        restyle(self, f"color:{tokens.TEXT['secondary']};background:transparent;")

        self.setVisible(False)

    def setText(self, text: str):

        super().setText(text)

        self.setVisible(bool(text))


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

        # 1.9.0: die bebilderte Anleitung (core/sim_guide.py), jederzeit.
        self.guide_button = QPushButton("So geht's")

        self.guide_button.setObjectName("secondary")

        self.guide_button.setCursor(Qt.PointingHandCursor)

        self.guide_button.setToolTip("Anleitung mit Bildern: vom Bereitlegen im Spiel bis zum Vergleich am Gegenstand.")

        self.guide_button.clicked.connect(self._open_guide)

        self.header.addAction(self.guide_button)

        self.header.addAction(self.reload_button)

        self.loader.changed.connect(self._on_loaded)

        self.loader.busy.connect(self.reload_button.setDisabled)

        self.simStatus.connect(self._on_status)

        self.simProgress.connect(self._on_progress)

        self.simFinished.connect(self._on_finished)

        self.stack = QStackedWidget()

        self.empty = EmptyState("SIM", "Noch keine Sim-Anfrage", "", icon="academy",
                                secondary_action="Anleitung ansehen")

        self.empty.secondaryTriggered.connect(self._open_guide)

        self.stack.addWidget(self.empty)

        content = QWidget()

        column = QVBoxLayout(content)

        column.setContentsMargins(0, 0, 14, 24)

        column.setSpacing(16)

        #
        # 1.8.0: von oben nach unten gelesen - wer und was dabei herauskam,
        # einen neuen Sim starten, dann das Ergebnis in Ansichten über die
        # ganze Breite. Die Liste der Charaktere steht nur da, wenn es
        # mehrere gibt; Verlauf und Profile sind eine eigene Ansicht.
        #
        self.tree = self._build_characters()

        self.char_card = Card()

        self.char_card.addWidget(self.tree)

        column.addWidget(self.char_card)

        self.hero = SimHero()

        column.addWidget(self.hero)

        column.addWidget(self._build_controls(manager))

        #
        # Ansichten. Der Wert ist der Index im Stapel.
        #
        bar = QHBoxLayout()

        self.view_switch = SegmentedControl([
            ("Charakter", DOLL), ("Fähigkeiten", ABILITIES), ("Ablauf", TIMELINE), ("Gewichte", WEIGHTS),
            ("Taschen", GEAR), ("Verzauberungen", ENCHANTS), ("Talente", TALENTS), ("Verlauf", HISTORY), ("Details", DETAILS),
        ], min_padding=1)

        self.view_switch.valueChanged.connect(self._on_view)

        bar.addWidget(self.view_switch, 0, Qt.AlignLeft)

        bar.addStretch(1)

        column.addLayout(bar)

        self.views = FittedStack()

        self.doll = PaperDoll()

        for build in (self._build_weights, self._build_abilities, self._build_talents, self._build_details,
                      lambda: self.doll, self._build_timeline, self._build_history, self._build_enchants,
                      self._build_gear):
            self.views.addWidget(build())

        self.views.setCurrentIndex(DOLL)

        self.view_switch.setValue(DOLL)

        column.addWidget(self.views)

        column.addStretch(1)

        scroll = QScrollArea()

        scroll.setWidgetResizable(True)

        scroll.setFrameShape(QScrollArea.NoFrame)

        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        # Mit Auswahl: ein bloßes "background:transparent" erbt jedes Kind,
        # auch der Akzentknopf "Sim starten" - der stand dann unsichtbar da.
        restyle(scroll, "QScrollArea{background:transparent;border:none;}")

        scroll.viewport().setAutoFillBackground(False)

        content.setAutoFillBackground(False)

        scroll.setWidget(content)

        self.stack.addWidget(scroll)

        self.addWidget(self.stack, 1)

        icon_store().set_enabled(sim_icons.enabled(getattr(manager, "config", None)))

        self._photo_image, self._photo_stamp = None, None

        self._suggested = None

        self._comparing = ""

        self._show_empty()

    # --------------------------------------------------
    # Aufbau (1.8.0 in Abschnitte zerlegt)
    # --------------------------------------------------

    def _build_characters(self) -> QTreeWidget:

        self.tree = QTreeWidget()

        self.tree.setColumnCount(4)

        self.tree.setHeaderLabels(["Charakter", "Klasse", "Anfrage", "Ergebnis"])

        self.tree.setRootIsDecorated(False)

        style_tree(self.tree)

        head = self.tree.header()

        head.setSectionResizeMode(0, QHeaderView.Stretch)

        for i in (1, 2, 3):
            head.setSectionResizeMode(i, QHeaderView.ResizeToContents)

        self.tree.currentItemChanged.connect(lambda *_: self._on_selected())

        return self.tree

    def _build_controls(self, manager) -> QWidget:
        """Eine Zeile zum Rechnen; alles Seltenere steht hinter „Einstellungen“."""

        controls = Card()

        row = QWidget()

        line = QHBoxLayout(row)

        line.setContentsMargins(0, 0, 0, 0)

        self.template_box = QComboBox()

        self.template_box.setToolTip(
            "Die Vorlage von wowsims gibt Rotation und Kampf vor, beim Hexenmeister auch den Dämon; "
            "den Begleiter des Jägers wählst du daneben. "
            "Gerechnet wird immer mit deinen Talenten aus dem Spiel – die Zahlen nennen die "
            "Talente, für die die Vorlage gebaut ist; die ähnlichste ist vorgewählt."
        )

        self.template_box.currentIndexChanged.connect(lambda *_: self._on_template())

        line.addWidget(self.template_box, 1)

        #
        # 1.5.0: Art des Kampfes. wowsims hat Vorlagen für Schlachtzug und
        # "allein", keine für Dungeons - dessen Startwerte sind seit 1.9.0
        # gemessen, und jeder Buff ist einzeln wählbar (core/sim/fight.py).
        #
        self.kind_box = QComboBox()

        self._fill_kinds()

        self.kind_box.setToolTip(
            "Schlachtzug: Boss Stufe 63, 3 Minuten, alle Buffs des Schlachtzugs.\n"
            "Schlachtzugboss: Onyxias Hort, Barrow Deeps oder Hyjal Summit, mit der üblichen Kampfdauer dort.\n"
            "Allein: Stufe 60, 1 Minute, ohne Gruppe – fürs Leveln und Farmen.\n"
            "Dungeon: kurzer Bosskampf, Stufe 62 – du wählst, wer in deiner Gruppe ist.\n"
            "Eigener Kampf: wie der Schlachtzug, aber jeder Buff und jedes Verbrauchsgut einzeln.\n"
            "Darunter: Kämpfe, die du unter eigenem Namen gespeichert hast."
        )

        self.kind_box.currentIndexChanged.connect(lambda *_: self._on_kind())

        line.addWidget(self.kind_box)

        self.iterations_box = QComboBox()

        for n in service.ITERATIONS:
            self.iterations_box.addItem(f"{n:,} Durchläufe".replace(",", "."), n)

        self.iterations_box.setCurrentIndex(service.ITERATIONS.index(service.DEFAULT_ITERATIONS))

        self.iterations_box.setToolTip("Mehr Durchläufe: genauer, dauert länger.")

        line.addWidget(self.iterations_box)

        controls.addWidget(row)

        for box, letters in ((self.template_box, 14), (self.kind_box, 14), (self.iterations_box, 10)):

            # Sonst ist jede Liste so breit wie ihr längster Eintrag.
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)

            box.setMinimumContentsLength(letters)

        # Zweite Zeile: womit gerechnet würde (ohne die Einstellungen zu
        # öffnen), rechts die Knöpfe.
        row = QWidget()

        line = QHBoxLayout(row)

        line.setContentsMargins(0, 2, 0, 0)

        self.fight_short = text_label()

        line.addWidget(self.fight_short, 1)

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

        self.more_button = QPushButton("Einstellungen")

        self.more_button.setObjectName("secondary")

        self.more_button.setCheckable(True)

        self.more_button.setCursor(Qt.PointingHandCursor)

        self.more_button.toggled.connect(self._on_more)

        line.insertWidget(line.indexOf(self.start_button), self.more_button)

        # 1.9.0: klappt den Kampf auf - offen schöbe er das Ergebnis weit nach unten.
        self.fight_button = QPushButton("Kampf anpassen")

        self.fight_button.setObjectName("secondary")

        self.fight_button.setCheckable(True)

        self.fight_button.setCursor(Qt.PointingHandCursor)

        self.fight_button.setVisible(False)

        self.fight_button.toggled.connect(self._show_editor)

        line.insertWidget(line.indexOf(self.more_button), self.fight_button)

        controls.addWidget(row)

        # 1.9.0: kann wowsims diese Skillung überhaupt (und wie gut)?
        # core/sim/catalog.support - aus den Daten, nie von Hand.
        self.support_note = muted_label()

        self.support_note.setWordWrap(True)

        self.support_note.setVisible(False)

        controls.addWidget(self.support_note)

        self.more = QWidget()

        extra = QVBoxLayout(self.more)

        extra.setContentsMargins(0, 6, 0, 0)

        extra.setSpacing(8)

        #
        # 1.6.0: Name des Profils (core/sim/profiles.py). Vorgeschlagen:
        # das Profil mit denselben Talenten, sonst der Hauptbaum.
        #
        prow = QWidget()

        pline = QHBoxLayout(prow)

        pline.setContentsMargins(0, 0, 0, 0)

        plabel = muted_label()

        plabel.setText("Speichern als Profil")

        pline.addWidget(plabel)

        self.profile_box = QComboBox()

        self.profile_box.setEditable(True)

        self.profile_box.setInsertPolicy(QComboBox.NoInsert)

        self.profile_box.setToolTip(
            "Unter diesem Namen steht der Sim im Spiel. Ein gleichnamiges Profil wird ersetzt.\n"
            "Mehrere Profile, etwa für zwei Skillungen: WeintCodex nimmt im Spiel von selbst das "
            "Profil, das zu deinen gerade gelernten Talenten passt."
        )

        pline.addWidget(self.profile_box, 1)

        self.pet_box = QComboBox()

        for label, key in sim_hunter.pet_choices():
            self.pet_box.addItem(label, key)

        self.pet_box.setToolTip(
            "Wie im Spiel: das Tier, das WeintCodex zuletzt draußen gesehen hat. Ist keines draußen "
            "und „Einsamer Wolf“ geskillt, ohne Tier.\nOder ein Tier zum Ausprobieren – Tempo und "
            "Fähigkeiten des Tieres kommen dann aus der Begleiter-Vorlage von wowsims."
        )

        self.pet_box.currentIndexChanged.connect(lambda *_: self._show_fight())

        self.pet_box.setVisible(False)

        pline.addWidget(self.pet_box)

        extra.addWidget(prow)

        #
        # 1.6.0: „Bereitlegen & neu laden“ im Spiel (Codex ab 1.1.24.0) -
        # die Companion meldet die Anfrage von selbst (core/sim/watch.py);
        # mit diesem Haken rechnet sie gleich mit den Einstellungen hier.
        #
        self.auto_box = QCheckBox("Im Spiel bereitgelegte Sims sofort rechnen")

        self.auto_box.setToolTip(
            "Drückst du in WeintCodex „Bereitlegen & neu laden“, startet die Companion den Sim "
            "von selbst – mit der Vorlage, dem Kampf und den Durchläufen, die hier eingestellt "
            "sind. Ohne Haken fragt sie erst."
        )

        self.auto_box.setChecked(sim_watch.auto_run(getattr(manager, "config", None)))

        self.auto_box.toggled.connect(self._on_auto)

        extra.addWidget(self.auto_box)

        # 1.7.0: was WeintCodex (ab 1.1.29.0) ohne Knopf für fällig hält.
        self.auto_due_box = QCheckBox("Fällige Sims auch ohne Knopf im Spiel rechnen")

        self.auto_due_box.setToolTip(
            "WeintCodex merkt sich beim Neuladen und Abmelden, ob ein neuer Sim fällig ist – etwa "
            "weil du neue Teile eine halbe Stunde getragen hast. Mit diesem Haken rechnet die "
            "Companion dann gleich, und beim nächsten Einloggen stimmen die Vergleiche wieder. "
            "Der Sim lastet den Rechner einen Moment aus."
        )

        self.auto_due_box.setChecked(sim_watch.auto_due(getattr(manager, "config", None)))

        self.auto_due_box.toggled.connect(self._on_auto_due)

        extra.addWidget(self.auto_due_box)

        self.icons_box = QCheckBox("Symbole der Gegenstände und Zauber von Blizzards Bilderserver laden")

        self.icons_box.setToolTip(
            "Die Companion liefert keine Bilder aus dem Spiel mit. Mit diesem Haken holt sie jedes Symbol "
            "einmal von render.worldofwarcraft.com und behält es. Übertragen wird nur der Name des Symbols. "
            "Ohne Haken stehen eigene Zeichen da."
        )

        self.icons_box.setChecked(sim_icons.enabled(getattr(manager, "config", None)))

        self.icons_box.toggled.connect(self._on_icons)

        extra.addWidget(self.icons_box)

        self.fight_line = muted_label()

        self.fight_line.setWordWrap(True)

        extra.addWidget(self.fight_line)

        # 1.9.0: Gegner, Gruppe, Buffs und Verbrauchsgüter einzeln.
        self.custom = FightEditor()

        self.custom.setVisible(False)

        self.custom.changed.connect(self._on_fight)

        self.custom.resetRequested.connect(self._reset_fight)

        self.custom.saveRequested.connect(self._save_fight)

        self.custom.deleteRequested.connect(self._delete_fight)

        controls.addWidget(self.custom)

        controls.root.insertWidget(controls.root.indexOf(self.custom), self.more)

        self.more.setVisible(False)

        self.progress = QProgressBar()

        self.progress.setTextVisible(False)

        self.progress.setFixedHeight(6)

        self.progress.setVisible(False)

        controls.addWidget(self.progress)

        self.status = StatusLabel()

        controls.addWidget(self.status)

        # 1.7.0: was sich seit dem Sim geändert hat, und ob WeintCodex einen neuen empfiehlt.
        self.change_note = muted_label()

        self.change_note.setWordWrap(True)

        self.change_note.setVisible(False)

        controls.addWidget(self.change_note)

        return controls

    def _on_more(self, on: bool):

        self.more.setVisible(on)

    def _on_icons(self, on: bool):

        self._save_switch(sim_icons.CONFIG_KEY, on)

        icon_store().set_enabled(on)

    def _build_enchants(self) -> QWidget:

        self.enchant_view = EnchantView()

        self.enchant_view.measureRequested.connect(self._measure_enchants)

        return self.enchant_view

    def _build_gear(self) -> QWidget:

        self.gear_view = GearView()

        self.gear_view.measureRequested.connect(self._measure_gear)

        return self.gear_view

    def _build_weights(self) -> QWidget:

        card = Card()

        wcol = card.root

        self.weights = QTreeWidget()

        self.weights.setColumnCount(3)

        self.weights.setHeaderLabels(["Wert", "Gewicht", "± Unsicherheit"])

        self.weights.setRootIsDecorated(False)

        style_tree(self.weights)

        whead = self.weights.header()

        whead.setSectionResizeMode(0, QHeaderView.Stretch)

        for i in (1, 2):
            whead.setSectionResizeMode(i, QHeaderView.ResizeToContents)

        wcol.addWidget(self.weights)

        self.weights.setItemDelegateForColumn(1, BarDelegate(self.weights))

        whead.setStretchLastSection(False)

        whead.setSectionResizeMode(0, QHeaderView.ResizeToContents)

        whead.setSectionResizeMode(1, QHeaderView.Stretch)

        side = Card()

        side.addWidget(eyebrow_label("WAS DAS HEISST"))

        self.weights_note = text_label()

        side.addWidget(self.weights_note)

        return SideBySide(card, side)

    def _build_abilities(self) -> QWidget:

        box = QWidget()

        col = QVBoxLayout(box)

        col.setContentsMargins(0, 0, 0, 0)

        col.setSpacing(16)

        self.ability_empty = self._note_card()

        col.addWidget(self.ability_empty)

        self.ability_card = Card()

        self.ability_card.addWidget(eyebrow_label("FÄHIGKEITEN IM MITTEL"))

        self.ability_note = muted_label()

        self.ability_card.addWidget(self.ability_note)

        self.abilities = AbilityTable([("Schaden/s", 84), ("je Kampf", 72), ("Ø Treffer", 80), ("kritisch", 70),
                                       ("verfehlt", 70)])

        self.ability_card.addWidget(self.abilities)

        self.aura_card = Card()

        self.aura_card.addWidget(eyebrow_label("BUFFS UND WIRKUNGEN"))

        note = muted_label()

        note.setText("Wie viel vom Kampf sie im Mittel an waren. Was immer an ist, steht nicht da.")

        self.aura_card.addWidget(note)

        self.aura_table = AbilityTable([("aktiv", 70), ("je Kampf", 80)], first="Wirkung")

        self.aura_card.addWidget(self.aura_table)

        col.addWidget(SideBySide(self.ability_card, self.aura_card, (8, 5)))

        return box

    def _build_timeline(self) -> QWidget:

        box = QWidget()

        col = QVBoxLayout(box)

        col.setContentsMargins(0, 0, 0, 0)

        self.timeline_empty = self._note_card()

        col.addWidget(self.timeline_empty)

        self.timeline_card = Card()

        head = QHBoxLayout()

        head.addWidget(eyebrow_label("EIN BEISPIELKAMPF"))

        head.addStretch(1)

        self.span_switch = SegmentedControl([("30 s", 30.0), ("1 min", 60.0), ("2 min", 120.0), ("Ganz", 1e9)])

        self.span_switch.setValue(60.0)

        head.addWidget(self.span_switch)

        self.timeline_card.addLayout(head)

        self.timeline_note = muted_label()

        self.timeline_card.addWidget(self.timeline_note)

        self.timeline = CastTimeline()

        self.span_switch.valueChanged.connect(self._on_span)

        self.timeline_card.addWidget(self.timeline)

        legend = muted_label()

        legend.setTextFormat(Qt.RichText)

        legend.setText(
            f"<span style='color:{tokens.TEXT['primary']}'>●</span> Treffer &nbsp; "
            f"<span style='color:{tokens.STATE['warn']}'>●</span> kritisch &nbsp; "
            f"<span style='color:{tokens.STATE_TEXT['error']}'>✕</span> verfehlt &nbsp; · kleine Punkte: Wirkung über "
            "Zeit &nbsp;·&nbsp; Balken: Wirkzeit, blass dahinter die globale Abklingzeit &nbsp;·&nbsp; "
            "Ziehen verschiebt, Strg + Mausrad vergrößert, Drüberfahren nennt die Zahlen."
        )

        self.timeline_card.addWidget(legend)

        col.addWidget(self.timeline_card)

        return box

    def _on_span(self, span):

        self.timeline.show_span(float(span))

    def _note_card(self) -> Card:
        """Statt einer leeren Ansicht: warum nichts da ist und was hilft."""

        card = Card()

        label = muted_label()

        card.addWidget(label)

        card.label = label

        return card

    def _build_talents(self) -> QWidget:

        tbox = QWidget()
        tcol = QVBoxLayout(tbox)
        tcol.setContentsMargins(0, 4, 0, 0)
        tcol.setSpacing(6)
        self.talents_text = QLabel("")
        self.talents_text.setWordWrap(True)
        self.talents_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        tcol.addWidget(self.talents_text)
        self.talent_editor = TalentEditor()
        self.talent_editor.pointsChanged.connect(self._update_talent_sim)
        self.talent_editor.simulate.connect(self._sim_talents)
        tcol.addWidget(self.talent_editor, 1)
        return tbox

    def _build_details(self) -> QWidget:

        box = QWidget()

        col = QVBoxLayout(box)

        col.setContentsMargins(0, 0, 0, 0)

        col.setSpacing(16)

        top = Card()

        top.addWidget(eyebrow_label("DIESER LAUF"))

        self.result_head = text_label()

        top.addWidget(self.result_head)

        self.fight_text = QLabel("")

        self.fight_text.setWordWrap(True)

        self.fight_text.setTextInteractionFlags(Qt.TextSelectableByMouse)

        top.addWidget(self.fight_text)

        self.result_foot = muted_label()

        top.addWidget(self.result_foot)

        col.addWidget(top)

        list_card = Card()

        list_card.addWidget(eyebrow_label("AUSRÜSTUNG ALS LISTE"))

        self.gear = QTreeWidget()

        self.gear.setColumnCount(4)

        self.gear.setHeaderLabels(["Platz", "Gegenstand", "Stufe", "Verzauberung"])

        self.gear.setRootIsDecorated(False)

        style_tree(self.gear)

        ghead = self.gear.header()

        ghead.setSectionResizeMode(0, QHeaderView.ResizeToContents)

        ghead.setSectionResizeMode(1, QHeaderView.Stretch)

        ghead.setSectionResizeMode(2, QHeaderView.ResizeToContents)

        ghead.setSectionResizeMode(3, QHeaderView.Stretch)

        list_card.addWidget(self.gear)

        col.addWidget(list_card)

        return box

    def _build_history(self) -> QWidget:

        box = QWidget()

        across = QVBoxLayout(box)

        across.setContentsMargins(0, 0, 0, 0)

        across.setSpacing(16)

        rcard = Card()

        rcard.addWidget(eyebrow_label("ALLE LÄUFE"))

        left = rcard.root

        self.runs = QTreeWidget()

        self.runs.setColumnCount(3)

        self.runs.setHeaderLabels(["Gerechnet", "Vorlage", "pro Sekunde"])

        self.runs.setRootIsDecorated(False)

        style_tree(self.runs)

        rhead = self.runs.header()

        rhead.setSectionResizeMode(0, QHeaderView.ResizeToContents)

        rhead.setSectionResizeMode(1, QHeaderView.Stretch)

        rhead.setSectionResizeMode(2, QHeaderView.ResizeToContents)

        self.runs.currentItemChanged.connect(lambda *_: self._show_run())

        left.addWidget(self.runs)

        self.runs_note = muted_label()

        self.runs_note.setText(
            f"Jeder Sim bleibt hier stehen, höchstens {history.LIMIT} je Charakter. "
            "Fett: das Ergebnis, das im Spiel steht."
        )

        left.addWidget(self.runs_note)

        self.replay_button = QPushButton("Mit dieser Ausrüstung neu rechnen")

        self.replay_button.setObjectName("secondary")

        self.replay_button.setCursor(Qt.PointingHandCursor)

        self.replay_button.clicked.connect(self._replay)

        actions = QHBoxLayout()

        actions.addWidget(self.replay_button)

        actions.addStretch(1)

        rcard.addLayout(actions)

        across.addWidget(rcard)

        pcard = Card()

        pcard.addWidget(eyebrow_label("PROFILE IM SPIEL"))

        self.profile_tree = QTreeWidget()

        self.profile_tree.setColumnCount(4)

        self.profile_tree.setHeaderLabels(["Profil", "Talente", "Gerechnet", "Im Spiel"])

        self.profile_tree.setRootIsDecorated(False)


        style_tree(self.profile_tree)

        phead = self.profile_tree.header()

        phead.setSectionResizeMode(0, QHeaderView.ResizeToContents)

        phead.setSectionResizeMode(1, QHeaderView.Stretch)

        for i in (2, 3):
            phead.setSectionResizeMode(i, QHeaderView.ResizeToContents)

        self.profile_tree.currentItemChanged.connect(lambda *_: self._update_profile_buttons())

        pcard.addWidget(self.profile_tree)

        brow = QWidget()

        bline = QHBoxLayout(brow)

        bline.setContentsMargins(0, 0, 0, 0)

        self.profile_default = QPushButton("Als Standard")

        self.profile_default.setToolTip(
            "Der Standard gilt im Spiel, wenn kein Profil zu deinen Talenten passt – oder mehrere."
        )

        self.profile_default.clicked.connect(self._profile_make_default)

        self.profile_rename = QPushButton("Umbenennen")

        self.profile_rename.clicked.connect(self._profile_rename)

        self.profile_delete = QPushButton("Löschen")

        self.profile_delete.clicked.connect(self._profile_delete)

        for b in (self.profile_default, self.profile_rename, self.profile_delete):
            b.setObjectName("secondary")
            b.setCursor(Qt.PointingHandCursor)
            bline.addWidget(b)

        bline.addStretch(1)

        pcard.addWidget(brow)

        self.profile_note = muted_label()

        self.profile_note.setWordWrap(True)

        self.profile_note.setText(
            "WeintCodex nimmt im Spiel das Profil, dessen Talente zu deinen gerade gelernten passen – "
            "umskillen genügt, umschalten musst du nichts. Der Standard gilt nur, wenn keines oder "
            "mehrere passen. Im Spiel sichtbar nach /reload."
        )

        pcard.addWidget(self.profile_note)

        self.profile_card = pcard

        across.addWidget(pcard)

        return box

    # --------------------------------------------------

    def _kind(self) -> str:

        return self.kind_box.currentData() or "raid"

    def _current_template(self):
        """Die gewählte Vorlage; bei "Automatisch" die vorgeschlagene."""

        tid = self.template_box.currentData()

        if tid:
            return catalog.template(tid)

        return getattr(self, "_auto", None)

    def _show_editor(self, _checked: bool = False):

        self.fight_button.setVisible(self._editable())

        self.custom.setVisible(self._editable() and self.fight_button.isChecked())

    def _editable(self) -> bool:

        return self._kind() not in (sim_fight.RAID, sim_fight.SOLO)

    def _fill_kinds(self, req=None):
        """Arten von Kampf, darunter die gespeicherten dieses Charakters."""

        self.kind_box.blockSignals(True)

        self.kind_box.clear()

        for label, key in (("Schlachtzug (Vorlage)", sim_fight.RAID), ("Schlachtzugboss", sim_fight.BOSS),
                           ("Dungeon", sim_fight.DUNGEON), ("Allein (Vorlage)", sim_fight.SOLO),
                           ("Eigener Kampf", sim_fight.CUSTOM)):
            self.kind_box.addItem(label, key)

        if req is not None:

            names = sim_fights.names(self._config(), req.key)

            if names:
                self.kind_box.insertSeparator(self.kind_box.count())

            for name in names:
                self.kind_box.addItem(name, sim_fights.SAVED + name)

            self.kind_box.setCurrentIndex(max(0, self.kind_box.findData(sim_fights.kind_of(self._config(), req.key))))

        self.kind_box.blockSignals(False)

    def _save_fight(self, _checked: bool = False, name: str | None = None):
        """Den eingestellten Kampf unter eigenem Namen merken und auswählen."""

        req, f = self._selected(), self.custom_fight()

        if req is None or f is None:
            return

        if name is None:

            from PySide6.QtWidgets import QInputDialog

            name, ok = QInputDialog.getText(
                self, "Kampf speichern", "Name für diesen Kampf (gleichnamiger wird ersetzt):",
                text=f.name or sim_fight.special_of(f) or "Mein Kampf")

            if not ok:
                return

        if sim_fights.save_as(self._config(), req.key, name, self._current_template(), f):

            self._fill_kinds(req)

            self._load_fight()

            self._show_fight()

            self._suggest_profile()

    def _delete_fight(self, _checked: bool = False):
        """Den gespeicherten Kampf löschen; fertige Sims und Profile bleiben."""

        req, f = self._selected(), self.custom_fight()

        if req is None or f is None or not f.name:
            return

        sim_fights.delete(self._config(), req.key, f.name)

        self._fill_kinds(req)

        self._on_kind()

    def custom_fight(self):
        """Der Kampf aus den Feldern; None heißt: genau wie die Vorlage."""

        return self.custom.fight() if self._editable() and self._current_template() is not None else None

    def _config(self):

        return getattr(self.manager, "config", None)

    def _load_fight(self):
        """Die gemerkten Einstellungen dieses Charakters in die Felder - sonst die Startwerte."""

        req, base = self._selected(), self._current_template()

        if req is None or base is None or not self._editable():
            return

        kind = self._kind()

        own = req.class_token.upper()

        self.custom.load(sim_fights.fight_of(self._config(), req.key, kind, base, own)
                         or sim_fight.start_of(base, kind, own), base, own)

    def _on_fight(self):

        req = self._selected()

        if req is not None:
            sim_fights.remember(self._config(), req.key, self._kind(), self._current_template(), self.custom.fight())

        self._show_fight()

        self._suggest_profile()

    def _reset_fight(self):

        req = self._selected()

        if req is not None:
            sim_fights.forget(self._config(), req.key, self._kind(), self._current_template())

        self._load_fight()

        self._show_fight()

        self._suggest_profile()

    def _on_kind(self):

        req = self._selected()

        if req is not None:
            sim_fights.remember(self._config(), req.key, self._kind())

        # Wer die Art des Kampfes wählt, will ihn sehen; beim Laden bleibt er zu.
        self.fight_button.setChecked(self._editable())

        self._show_editor()

        self._fill_templates()

        self._suggest_profile()

        self._update_talent_sim()

    def _on_template(self):

        # Andere Vorlage, vielleicht andere Rolle: deren Einstellungen.
        self._load_fight()

        self._show_fight()

        self._suggest_profile()

        self._update_buttons()

    def _show_fight(self):
        """Eine Zeile: womit gerechnet wird."""

        t = self._current_template()

        if t is None:
            self.fight_line.setText("")
            self.fight_short.setText("")
            return

        f = self.custom_fight() or sim_fight.defaults_of(t)

        # Die Liste schneidet lange Namen ab – die ganze Vorlage steht darunter,
        # und was sie vorgibt und was nicht: gerechnet wird mit deinen Talenten.
        req = self._selected()
        lines = ["Kampf: " + sim_fight.describe(f), "Vorlage: " + t.title]
        self.fight_short.setText(sim_fight.describe(f))
        if req is not None and req.talents is not None:
            mine = catalog.tree_summary(t.cls, catalog.talent_string(t.cls, req.talents).string)
            gives = "Drehung und Kampf" if t.cls == "hunter" else "Drehung, Begleiter und Kampf"
            lines.append(f"Gerechnet wird mit deinen Talenten ({mine}); die Vorlage gibt nur {gives} "
                         f"vor – gebaut ist sie für {t.built_for}.")
        support = getattr(self, "_support", None)
        if support is not None and support.level == catalog.EARLY:
            lines.append(support.text)
        if req is not None and t.cls == "hunter":
            lines.append(self._hunter_preview(t, req))
        self.fight_line.setText("\n".join(lines))

    def _pet_choice(self) -> str:

        return self.pet_box.currentData() or sim_hunter.GAME

    def _hunter_preview(self, t, req) -> str:
        """Was beim Jäger statt der Vorlage aus dem Spiel kommt - ohne etwas zu rechnen."""

        from google.protobuf import json_format

        from core.sim.pb import hunter_pb2

        opts = hunter_pb2.HunterOptions()

        json_format.ParseDict(catalog._class_options(t.request), opts, ignore_unknown_fields=True)

        applied = sim_hunter.apply(opts, req.hunter, req.talents, self._pet_choice())

        return " · ".join(applied.lines)

    # --------------------------------------------------

    def on_enter(self):

        self.loader.request()

    def _open_guide(self, _checked: bool = False):

        from gui.dialogs.sim_guide import open_sim_guide

        open_sim_guide(self.manager, self.window())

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

            record = sim_profiles.for_request(self.data.profiles, self.data.store, req.key, req)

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
            elif sim_change.due_of(req, record):
                done = "neuer empfohlen"
            elif service.stale(req, record):
                n = sum(1 for c in self._changes(req, record) if c["kind"] == "item")
                done = f"veraltet ({sim_change.count_text(n)})" if n else "veraltet"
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

        fit_tree(self.tree, most=6)

        self.char_card.setVisible(self.tree.topLevelItemCount() > 1)

        self.header.setTitle(self._title())

        self._on_selected()

    def _title(self) -> str:

        n = sum(1 for c in self._eligible() if c.has_request)

        if n == 0:
            return "Noch keine Anfrage aus dem Spiel."

        #
        # Bis 1.6.0 hieß es bei jedem Charakter mit Anfrage "wartet auf
        # einen Sim" - auch, wenn der Sim gerade gerechnet war.
        #
        due = len(sim_change.open_due(self.data))

        if due:
            return "Für einen Charakter ist ein neuer Sim fällig." if due == 1 \
                else f"Für {due} Charaktere ist ein neuer Sim fällig."

        return "Ein Charakter mit Sim-Anfrage." if n == 1 else f"{n} Charaktere mit Sim-Anfrage."

    def _changes(self, req, record) -> list:
        """Was sich gegenüber diesem Ergebnis geändert hat (core/sim/change.py)."""

        return sim_change.gear_changes(req, record, sim_change.run_of(self.data.runs.get(req.key), record),
                                       self.data.names)

    def change_text(self, req) -> str:
        """Der Satz unter den Knöpfen - leer, wenn der Sim noch passt."""

        record = sim_profiles.for_request(self.data.profiles, self.data.store, req.key, req) if req else None

        if not record:
            return ""

        due = sim_change.due_of(req, record)

        if not due and not service.stale(req, record):
            return ""

        changes = self._changes(req, record)

        talents = sim_change.talents_changed(req, record,
                                             sim_change.run_of(self.data.runs.get(req.key), record))

        bits = [sim_change.describe(changes)] if changes else []

        if talents:
            bits.append("Talente geändert")

        if due:
            bits += [sim_change.WHY[w] for w in due["why"] if w in ("hunter", "wowsims")]

        head = "Neuer Sim empfohlen." if due else "Seit dem letzten Sim geändert."

        return head + (" " + " · ".join(bits) if bits else "")

    # --------------------------------------------------

    def _selected_key(self):

        item = self.tree.currentItem()

        return item.data(0, Qt.UserRole) if item is not None else None

    def _selected(self):

        key = self._selected_key()

        return self.data.get(key) if key else None

    def _on_selected(self):

        #
        # 1.9.0: Schlachtzug, Dungeon ... merkt sich die Companion je
        # Charakter - auch im Spiel bereitgelegte Sims rechnen damit.
        #
        req = self._selected()

        if req is not None:

            self._fill_kinds(req)

            if not self._editable():
                self.fight_button.setChecked(False)

            self._show_editor()

        self._fill_templates()

        self._fill_profiles()

        self._show_result()

        self._show_enchants()

        self._show_gear()

        self._update_buttons()

    def _fill_templates(self):

        req = self._selected()

        self.template_box.clear()

        self._support = None

        self.support_note.setVisible(False)

        if req is None or not req.class_token:
            return

        cls = catalog.CLASS_FILES.get(req.class_token.upper(), "")

        tal = catalog.talent_string(cls, req.talents or {}) if cls else None

        solo = self._kind() == "solo"

        self.template_box.blockSignals(True)

        best, why = catalog.choose(req.class_token, tal, solo=solo) if tal else (None, "")

        self._auto = best

        if best is not None:
            self.template_box.addItem(f"Automatisch: {best.title}", None)

        for t in catalog.candidates(req.class_token, "solo" if solo else None):

            if not solo and t.variant == "solo":
                continue

            self.template_box.addItem(t.title, t.id)

            self.template_box.setItemData(self.template_box.count() - 1,
                                          f"Gebaut für {t.built_for} – gerechnet wird mit deinen Talenten.",
                                          Qt.ToolTipRole)

        self.template_box.blockSignals(False)

        self._support = catalog.support_of(req.class_token, req.talents)

        note = self._support.text if self._support is not None and self._support.notable else ""

        if not note and best is None and why:
            note = why

        self.support_note.setText(note)

        self.support_note.setVisible(bool(note))

        blocked = self._support is not None and not self._support.ok

        restyle(self.support_note, f"color:{tokens.STATE_TEXT['warn' if blocked else 'info']};background:transparent;")

        self._load_fight()

        self._show_fight()

    def _text_view(self) -> QLabel:
        """Eine Ansicht aus Text (Talente, Kampf) im Stapel rechts."""

        box = QWidget()

        col = QVBoxLayout(box)

        col.setContentsMargins(0, 4, 0, 0)

        label = QLabel("")

        label.setWordWrap(True)

        label.setTextInteractionFlags(Qt.TextSelectableByMouse)

        label.setAlignment(Qt.AlignLeft | Qt.AlignTop)

        col.addWidget(label)

        col.addStretch(1)

        self.views.addWidget(box)

        return label

    def _on_view(self, index):

        self.views.setCurrentIndex(int(index))

        # Zeilenhöhen stimmen erst, wenn der Baum einmal gezeichnet ist.
        for tree in (self.weights, self.gear, self.profile_tree):
            fit_tree(tree)

        fit_tree(self.runs, most=12)

    def _runs(self) -> list:

        req = self._selected()

        return list(self.data.runs.get(req.key, [])) if req else []

    def _current_run(self):

        item = self.runs.currentItem()

        if item is None:
            return None

        wanted = item.data(0, Qt.UserRole)

        for run in self._runs():
            if run.get("id") == wanted:
                return run

        return None

    def _show_result(self):
        """Die Läufe des gewählten Charakters, neuester zuerst."""

        req = self._selected()

        store_rec = self.data.store.get(req.key) if req else None

        profs = self._profile_recs(req)

        keep = getattr(self, "_select_run", None)

        if keep is None and self.runs.currentItem() is not None:
            keep = self.runs.currentItem().data(0, Qt.UserRole)

        self._select_run = None

        self.runs.blockSignals(True)

        self.runs.clear()

        current = None

        for run in self._runs():

            when = time.strftime("%d.%m. %H:%M", time.localtime(run.get("at") or 0))

            title = run.get("title") or "?"

            if run.get("label"):
                # Die Vorlage nennt ihre eigenen Talente - hier zählen die eigenen.
                title = f"{run['label']}: {run.get('talentText') or title}"
            elif run.get("replayOf"):
                title = "Wiederholung: " + title

            key, what = measured_by(run)

            dps = metric_text(run.get("metrics"), key, short=True)

            item = QTreeWidgetItem([when, title, dps or "–"])

            item.setToolTip(2, f"{what} pro Sekunde")

            item.setData(0, Qt.UserRole, run.get("id"))

            tip = [title]

            if run.get("fightText"):
                tip.append("Kampf: " + run["fightText"])

            if not dps:
                tip.append(f"{what} im Mittel nicht gemessen" +
                           (" (vor 1.5.0 gerechnet)." if run.get("legacy") else "."))

            shown = next((p for p in profs if history.is_current(run, p)), None)

            if shown is not None:

                tip.append(f"Steht im Spiel als Profil „{sim_profiles.name_of(shown)}“.")

                for col in range(3):
                    f = item.font(col)
                    f.setBold(True)
                    item.setFont(col, f)

            item.setToolTip(1, "\n".join(tip))

            self.runs.addTopLevelItem(item)

            if run.get("id") == keep:
                current = item

        if current is None and self.runs.topLevelItemCount():
            current = self.runs.topLevelItem(0)

        self.runs.setCurrentItem(current)

        self.runs.blockSignals(False)

        fit_tree(self.runs, most=12)

        self._show_run()

    def _show_run(self):

        req = self._selected()

        run = self._current_run()

        store_rec = self.data.store.get(req.key) if req else None

        self.weights.clear()

        self.gear.clear()

        if not run:

            self.result_head.setText("Für diesen Charakter wurde noch nicht gerechnet.")

            for label in (self.result_foot, self.weights_note, self.talents_text, self.fight_text):
                label.setText("")

            for tree in (self.weights, self.gear):
                fit_tree(tree)

            self._fill_doll(None, req)

            self._fill_talents(None)

            self._fill_abilities(None)

            self._fill_timeline(None)

            self._fill_hero(None, req)

            self._update_buttons()

            return

        when = time.strftime("%d.%m.%Y %H:%M", time.localtime(run.get("at") or 0))

        head = [f"{run.get('title', '?')} · {run.get('iterations', '?')} Durchläufe · {when}"]

        measured = metrics_line(run.get("metrics"))

        if measured:
            head.append(measured)
        else:
            head.append(f"{measured_by(run)[1]} im Mittel: nicht gemessen" +
                        (" – vor Companion 1.5.0 gerechnet." if run.get("legacy") else "."))

        if run.get("fightText"):
            head.append("Kampf: " + run["fightText"])

        if run.get("replayOf"):
            origin = next((r for r in self._runs() if r.get("id") == run["replayOf"]), None)
            line = compare_line(run, origin)
            if line:
                head.append(line)

        if run.get("label"):
            head.append(f"{run['label']}: {run.get('talentText') or '?'} – die Vorlage gibt nur Drehung und "
                        "Kampf vor. Steht nur hier, nicht im Spiel.")
        elif run.get("replayOf"):
            head.append("Wiederholung mit einer früheren Ausrüstung – steht nur hier, nicht im Spiel.")
        elif any(history.is_current(run, p) for p in self._profile_recs(req)):
            shown = next(p for p in self._profile_recs(req) if history.is_current(run, p))
            name = sim_profiles.name_of(shown)
            if service.stale(req, run):
                head.append(f"Dieses Ergebnis steht im Spiel als Profil „{name}“. Ausrüstung oder Talente "
                            "haben sich seitdem geändert – neu rechnen.")
            else:
                head.append(f"Dieses Ergebnis steht im Spiel als Profil „{name}“.")
        else:
            head.append("Älterer Lauf – im Spiel steht ein neuerer.")

        self.result_head.setText("\n".join(head))

        self._fill_weights(run, req)

        self._fill_gear(run)

        self._fill_doll(run, req)

        self._fill_talents(run)

        self._fill_fight(run)

        self._fill_abilities(run)

        self._fill_timeline(run)

        self._fill_hero(run, req)

        foot = ["Hinweis: " + w for w in dict.fromkeys(run.get("warnings") or [])]

        foot += self._gear_notes

        foot.append(f"Gerechnet mit wowsims/forever {run.get('wowsims', '')} (MIT).")

        self.result_foot.setText("\n".join(foot))

        self._update_buttons()

    def _fill_weights(self, run: dict, req):

        ep = run.get("ep") or {}

        se = run.get("se") or {}

        ref = run.get("ref") or ""

        top = max((abs(v) for v in ep.values()), default=0)

        for name, value in sorted(ep.items(), key=lambda kv: -abs(kv[1])):

            err = se.get(name)

            item = QTreeWidgetItem([
                stat_label(name) + (" (Bezug = 1)" if name == ref else ""),
                f"{value:.2f}".replace(".", ","),
                f"{err:.2f}".replace(".", ",") if isinstance(err, (int, float)) else "?",
            ])

            item.setToolTip(0, name)

            item.setData(1, BAR_ROLE, value / top if top and value >= 0.005 else 0.0)

            self.weights.addTopLevelItem(item)

        fit_tree(self.weights)

        note = []

        mix = ratio_text(run.get("ratios"))

        if mix:
            note.append(f"Gewichtet nach {mix}.")

        note.append(
            f"Gewicht = Gewinn je Punkt im Verhältnis zu 1 Punkt {stat_label(ref)}. "
            "Die Unsicherheit ist eine Standardabweichung; liegen zwei Werte näher "
            "beieinander, sagt der Sim nicht, welcher besser ist."
        )

        bulk = run.get("bulk") or {}

        if bulk:
            clear = sum(1 for b in bulk.values()
                        if isinstance(b.get("se"), (int, float)) and abs(b.get("pct", 0)) > 2 * b["se"])
            note.append(
                f"Bulk-Sim: {len(bulk)} Gegenstände aus Taschen und Auktionshaus gemessen, "
                f"{clear} davon mit messbarem Unterschied – mit Effekten und Setboni. "
                "Das Ergebnis steht im Spiel im Tooltip."
            )
        elif req and req.candidates and not run.get("replayOf"):
            note.append(f"Das Addon hat {len(req.candidates)} Gegenstände zum Messen vorgeschlagen – "
                        "beim nächsten Sim misst die Companion sie mit.")

        self.weights_note.setText("\n\n".join(note))

    def _describe(self, row: dict, run: dict | None) -> dict:
        """
        Was über einen Platz bekannt ist, in der Rangfolge der Quellen:
        das Spiel (Addon ab 1.1.22.0) vor dem Bestand von WeintCodex vor
        wowsims (englisch). `english` sagt, ob ein englischer Name dasteht.
        """

        game = row.get("game") or {}

        item_id = row.get("id")

        german = game.get("name") or (self.data.names.get(item_id) if isinstance(item_id, int) else None)

        if not german and isinstance(item_id, int):
            # 1.8.0: aus den Datentabellen des Clients (core/sim/names.py) -
            # dort ohne den Zusatz der Zufallswerte ("des Falken").
            german = sim_names.item(item_id) if not row.get("suffix") else ""

        english = False

        if german:
            name = german
        elif row.get("name"):
            name = row["name"] + (f" {row['suffixName']}" if row.get("suffixName") else "")
            english = True
        else:
            name = f"Gegenstand {item_id}"

        if row.get("known") is False:
            name += " – kennt wowsims nicht, fehlte im Sim"

        enchant_english = False

        if game.get("enchant"):
            enchant = game["enchant"]
        elif row.get("enchant") and sim_names.enchant(row["enchant"]):
            enchant = sim_names.enchant(row["enchant"])
        elif row.get("enchantName"):
            enchant, enchant_english = row["enchantName"], True
        elif row.get("enchant"):
            enchant = f"Nummer {row['enchant']} – kennt wowsims nicht"
        elif run and run.get("legacy"):
            enchant = "nicht gemerkt"
        else:
            enchant = ""

        quality = game.get("quality") if isinstance(game.get("quality"), int) else row.get("quality")

        ilvl = game.get("ilvl") if isinstance(game.get("ilvl"), int) else row.get("ilvl")

        return {"name": name, "english": english, "enchant": enchant, "enchantEnglish": enchant_english,
                "quality": quality if isinstance(quality, int) else None,
                "ilvl": ilvl if isinstance(ilvl, int) else None}

    def _fill_gear(self, run: dict):

        english = enchant_english = 0

        for row in run.get("gearRows") or []:

            d = self._describe(row, run)

            english += d["english"]

            enchant_english += d["enchantEnglish"]

            item = QTreeWidgetItem([
                history.SLOT_LABELS.get(row.get("slot"), row.get("slot") or "?"),
                d["name"],
                str(d["ilvl"]) if d["ilvl"] else "",
                d["enchant"] or "–",
            ])

            tip = [row.get("item") or f"Gegenstand {row.get('id')}"]

            if d["quality"] is not None:
                tip.append("Qualität: " + history.QUALITY.get(d["quality"], str(d["quality"])))

            if not d["english"] and row.get("name"):
                tip.append("In wowsims: " + row["name"])

            item.setToolTip(1, "\n".join(tip))

            self.gear.addTopLevelItem(item)

        if not self.gear.topLevelItemCount():
            self.gear.addTopLevelItem(QTreeWidgetItem(["", "Keine Ausrüstung gemerkt.", "", ""]))

        fit_tree(self.gear)

        notes = []

        if english:
            notes.append(
                f"{english} Name(n) auf Englisch aus der Datenbank von wowsims – deutsche Namen "
                "schickt WeintCodex ab 1.1.22.0 mit der Sim-Anfrage, sonst kommen sie aus dem "
                "Bestand, sobald der Gegenstand dort gesehen wurde."
            )

        if enchant_english:
            notes.append(f"{enchant_english} Verzauberung(en) heißen wie in wowsims (Englisch).")

        if run.get("legacy"):
            notes.append("Vor Companion 1.5.0 gerechnet: nur die Gegenstandsnummern sind gemerkt.")

        self._gear_notes = notes

    def _shows_worn(self, run: dict | None, req) -> bool:
        """
        Zeigt die Charakteransicht die angelegte Ausrüstung statt der des
        Laufs? Ja, solange der neueste Lauf (oder der, der im Spiel steht)
        gewählt ist: bis 1.8.1 stand dort nach einer neuen Bereitstellung
        bis zum nächsten Sim das alte Teil, als wäre sie nicht angekommen.
        Wer im Verlauf einen älteren Lauf wählt, sieht dessen Ausrüstung.
        """

        if req is None or not req.gear:
            return False

        if run is None:
            return True

        if run.get("replayOf"):
            return False

        newest = next((r for r in self._runs() if not r.get("replayOf")), None)

        return (newest is not None and newest.get("id") == run.get("id")) \
            or any(history.is_current(run, p) for p in self._profile_recs(req))

    def _fill_doll(self, run: dict | None, req):
        """Die Charakteransicht: Plätze ringsum, Werte in der Mitte."""

        from core.sim import value as sim_value
        from gui.theme.wow_colors import QUALITY_COLORS, QUALITY_TEXT

        rows = run.get("gearRows") if run else None

        worn = self._shows_worn(run, req)

        changed = {}

        if worn and (run is None or service.stale(req, run)):

            # Noch kein Lauf, oder seitdem umgezogen: die Ausrüstung aus der Anfrage.
            rows = history.worn_rows(req, run)

            if run is not None:
                record = run if run.get("gearStrings") else self.data.store.get(req.key)
                changed = {c["slot"]: c for c in sim_change.gear_changes(req, record, run, self.data.names)}

        self._worn_state = {"worn": worn, "changed": len(changed)}

        ep = (run or {}).get("ep") or {}

        se = (run or {}).get("se") or {}

        ref = (run or {}).get("ref") or ""

        slots = {}

        total, counted, bare, levels = 0.0, 0, 0, []

        for row in rows or []:

            slot = row.get("slot")

            d = self._describe(row, run)

            sub = " · ".join(x for x in (f"Stufe {d['ilvl']}" if d["ilvl"] else "", d["enchant"]) if x)

            info = {
                "caption": history.SLOT_LABELS.get(slot, slot),
                "name": d["name"],
                "color": QUALITY_COLORS.get(d["quality"]) if d["quality"] is not None else None,
                "text": QUALITY_TEXT.get(d["quality"]) if d["quality"] is not None else None,
                "icon": sim_names.item_icon(row.get("id")),
                "sub": sub,
            }

            if d["ilvl"]:
                levels.append(d["ilvl"])

            if not d["enchant"] and slot in ENCHANT_SLOTS:

                bare += 1

                info["sub"] = " · ".join(x for x in (sub, "nicht verzaubert") if x)

                info["subColor"] = tokens.STATE_TEXT["warn"]

            tip = [d["name"]]

            if d["quality"] is not None:
                tip.append("Qualität: " + history.QUALITY.get(d["quality"], str(d["quality"])))

            if d["enchant"]:
                tip.append("Verzauberung: " + d["enchant"] + (" (wowsims, englisch)" if d["enchantEnglish"] else ""))

            worth = sim_value.item_value(self.data.items, row.get("id"), row.get("suffix") or 0, slot, ep, se) \
                if ep and isinstance(row.get("id"), int) else None

            if worth is not None and worth["parts"]:

                total += worth["value"]

                counted += 1

                info["value"] = _number(worth["value"])

                info["worth"] = worth["value"]

                tip.append("")

                tip.append(f"Rechenweg – so viel wie {_number(worth['value'])} Punkte {stat_label(ref)}:")

                for part in worth["parts"]:
                    weight = f"{part['weight']:.2f}".replace(".", ",")
                    tip.append(f"  {stat_label(part['stat'])}: {_amount(part['amount'])} × "
                               f"{weight} = {_number(part['value'])}")

                if worth["se"]:
                    tip.append(f"  Unsicherheit ± {_number(worth['se'])}")

            elif ep and worth is None:
                tip.append("")
                tip.append("Kein Wert: die Werte dieses Gegenstands kennt die Companion nicht.")

            if worth is not None:

                if worth["unweighted"]:
                    tip.append("Ohne Gewicht im Sim: " + ", ".join(stat_label(x) for x in worth["unweighted"]))

                if worth["unknownSuffix"]:
                    tip.append("Zufallswerte unbekannt – nur die festen Werte gerechnet.")

                extra = [x for x, on in (("Effekt (Proc/Benutzen)", worth["effect"]), ("Setbonus", worth["set"])) if on]

                if extra:
                    tip.append("Nicht bewertet: " + ", ".join(extra) + " – steckt in keinem Gewicht.")

                if d["enchant"]:
                    tip.append("Die Verzauberung ist im Wert nicht mitgerechnet.")

            if row.get("notLoaded"):
                info["caption"] += " · nicht geladen"
                tip.append("")
                tip.append("Diesen Platz hatte das Spiel beim Bereitlegen noch nicht geladen - "
                           "gezeigt ist der Stand des letzten Sims.")

            change = changed.pop(slot, None)

            if change:
                info["caption"] += " · neu" if change["kind"] == "item" else " · geändert"
                info["captionColor"] = tokens.STATE_TEXT["ok"]
                tip.append("")
                tip.append("Seit dem letzten Sim " + (
                    f"gewechselt. Vorher: {change['before'] or 'leer'}." if change["kind"] == "item"
                    else "geändert: andere Verzauberung oder Zufallswerte."))

            info["tip"] = "\n".join(tip)

            slots[slot] = info

        for slot, change in changed.items():          # abgelegt: der Platz ist jetzt leer
            slots.setdefault(slot, {
                "caption": f"{change['label']} · abgelegt", "captionColor": tokens.STATE_TEXT["ok"],
                "tip": f"Im letzten Sim: {change['before']}.",
            })

        # Balken: Wert des Teils im Verhältnis zum stärksten.
        top = max((i["worth"] for i in slots.values() if i.get("worth")), default=0)

        for info in slots.values():
            if top and info.get("worth"):
                info["share"] = info["worth"] / top

        self._gear_facts = {"levels": levels, "bare": bare}

        for slot, label in history.SLOT_LABELS.items():
            slots.setdefault(slot, {"caption": label})

        self.doll.set_data(slots, self._doll_center(run, req, total if counted else None))

    # --------------------------------------------------
    # 1.8.0: Kopf, Fähigkeiten, Zeitstrahl
    # --------------------------------------------------

    def _photo(self, req):
        """(Foto des Charakters oder None, Hinweis statt des Fotos)."""

        if req is None:
            return None, ""

        path, note = self.data.photos.get(req.key, ("", ""))

        if path:

            # Je Datei einmal lesen: die Ansicht wird bei jedem Lauf neu gefüllt.
            try:
                stamp = (path, os.stat(path).st_mtime_ns)
            except OSError:
                stamp = None

            if stamp and stamp != self._photo_stamp:
                self._photo_image, self._photo_stamp = QImage(path), stamp

            if stamp and not self._photo_image.isNull():
                return self._photo_image, ""

        return None, note or (
            "Hier kann dein Charakter stehen, so wie er im Spiel aussieht – mit Transmogrifikation. "
            "Im Spiel /wc foto eingeben, danach /reload (ab WeintCodex 1.1.33.0)."
        )

    def _comparable(self, run: dict) -> list:
        """Läufe mit derselben Vorlage und demselben Kampf, ohne Wiederholungen, ältester zuerst."""

        same = [r for r in self._runs()
                if not r.get("replayOf") and r.get("template") == run.get("template")
                and r.get("fightText") == run.get("fightText") and metric_text(r.get("metrics"), measured_by(run)[0])]

        return sorted(same, key=lambda r: r.get("at") or 0)

    def _fill_hero(self, run: dict | None, req):

        token = (req.class_token if req else "") or service.results.class_of(run or {})

        data = {"class": token.capitalize() if token else "", "title": req.name if req else ""}

        about = [f"Stufe {req.level}" if req and req.level else "", catalog.class_label(token) if token else ""]

        note = self.change_text(req) if req else ""

        if run is None:

            data["subtitle"] = " · ".join(x for x in about if x)

            data["state"] = "Noch kein Sim gerechnet." if req and req.has_request else "Noch keine Anfrage aus dem Spiel."

            data["main"] = ("Schaden pro Sekunde", "–", "noch nicht gerechnet")

            self.hero.set_data(data)

            return

        data["subtitle"] = " · ".join(x for x in about + [run.get("talentText") or ""] if x)

        when = time.strftime("%d.%m. %H:%M", time.localtime(run.get("at") or 0))

        current = any(history.is_current(run, p) for p in self._profile_recs(req))

        if current and note:
            data["state"], data["stateTone"] = note, "warn"
        elif current:
            data["state"], data["stateTone"] = f"Gerechnet {when} · steht im Spiel", "good"
        else:
            data["state"] = f"Gerechnet {when} · nur hier, nicht im Spiel"

        # Heiler werden an der Heilung gemessen, alle anderen am Schaden.
        key, what = measured_by(run)

        m = (run.get("metrics") or {}).get(key) or {}

        caption = f"{what} pro Sekunde"

        se = m.get("se")

        data["main"] = (caption, _number(m["avg"]) if "avg" in m else "–",
                        f"± {_number(se)}" if isinstance(se, (int, float)) else
                        ("" if "avg" in m else "nicht gemessen"), "",
                        "\n".join(metrics_line(run.get("metrics")).split(" · ")))

        same = self._comparable(run)

        before = [r for r in same if (r.get("at") or 0) < (run.get("at") or 0)]

        if before:

            a, b = run["metrics"][key], before[-1]["metrics"][key]

            diff = a["avg"] - b["avg"]

            err = (float(a.get("se") or 0) ** 2 + float(b.get("se") or 0) ** 2) ** 0.5

            measurable = diff != 0 and abs(diff) >= 2 * err

            sign = "+" if diff > 0 else ("−" if diff < 0 else "±")

            data["change"] = (
                "Zum Lauf davor", f"{sign}{_number(abs(diff))}",
                "" if measurable else "nicht messbar",
                ("good" if diff > 0 else "bad") if measurable else "",
                "Gegen den vorigen Lauf mit derselben Vorlage und demselben Kampf vom "
                + time.strftime("%d.%m. %H:%M", time.localtime(before[-1].get("at") or 0))
                + ". Unter zwei Standardfehlern gilt der Unterschied als nicht messbar.",
            )

        facts = getattr(self, "_gear_facts", None) or {}

        levels = facts.get("levels") or []

        if levels:

            bare = facts.get("bare") or 0

            data["gear"] = (
                "Gegenstandsstufe", _number(sum(levels) / len(levels)),
                f"{bare} ohne Verzauberung" if bare else "alles verzaubert", "",
                f"Mittel über {len(levels)} Teile mit bekannter Stufe.",
            )

        if len(same) > 1 and "avg" in m:

            values = [r["metrics"][key]["avg"] for r in same]

            data["trend"] = values

            data["trendCaption"] = f"{len(values)} Läufe"

            data["trendTip"] = (f"{what} pro Sekunde in den Läufen mit derselben Vorlage und demselben Kampf: "
                                f"{_number(min(values))} bis {_number(max(values))}.")

        self.hero.set_data(data)

    def _spell_name(self, key: str) -> str:

        return sim_names.label(key, self.data.names)

    def _missing_text(self, run: dict | None, what: str) -> str:

        if run is None:
            return f"Noch kein Sim gerechnet – danach stehen hier {what}."

        return (f"Für diesen Lauf sind {what} nicht gespeichert (vor Companion 1.8.0 gerechnet oder "
                "die Aufzeichnung ist gescheitert). Der nächste Sim bringt sie mit.")

    def _fill_abilities(self, run: dict | None):

        data = (run or {}).get("abilities") or {}

        units = data.get("units") or []

        self.ability_empty.setVisible(not units)

        self.ability_card.setVisible(bool(units))

        self.aura_card.setVisible(bool(units and data.get("auras")))

        if not units:

            self.ability_empty.label.setText(self._missing_text(run, "die Fähigkeiten"))

            return

        field, what = measured_by(run)

        self.abilities.set_column(0, f"{what}/s")

        merged = [(u, sim_casts.merge_named(u.get("rows") or [], self._spell_name)) for u in units]

        total = sum(r.get(field) or 0 for _, rows in merged for r in rows)

        top = max((r.get(field) or 0 for _, rows in merged for r in rows), default=0)

        rows, plain = [], []

        for unit, entries in merged:

            own = sum(r.get(field) or 0 for r in entries)

            if len(merged) > 1 and own:

                who = sim_names.unit(unit["name"]) if unit.get("name") else "Du selbst"

                rows.append({"section": who, "note": f"{_number(own)} je Sekunde · "
                                                     f"{_number(100 * own / total)} %" if total else ""})

            for r in entries:

                amount = r.get(field) or 0

                if not amount and (unit.get("name") or not r.get("casts")):
                    continue

                (rows if amount else plain).append(self._ability_row(r, amount, total, top, field))

        if plain:

            rows.append({"section": "Ohne eigenen Schaden" if field == "dps" else "Ohne eigene Heilung",
                         "note": "Buffs, Tränke und Vorbereitung"})

            rows += plain

        self.abilities.set_rows(rows)

        self.ability_note.setText(
            f"Mittel aus {_amount(run.get('iterations') or 0)} Kämpfen zu je {data.get('seconds') or 0:.0f} s. "
            "Welche Zauber wann kommen, gibt die Vorlage von wowsims vor."
            + (" Der Sim zählt jede Heilung voll, auch Überheilung." if field == "hps" else "")
        )

        most = max((a["up"] for a in data.get("auras") or []), default=0)

        self.aura_table.set_rows([
            {"icon": sim_names.icon(a["k"]), "name": self._spell_name(a["k"]), "bar": a["up"] / most if most else 0,
             "color": tokens.STATE["info"],
             "cells": [f"{_number(a['up'])} %", f"{_amount(a['procs'])}×" if a.get("procs") else "–"]}
            for a in data.get("auras") or []
        ])

    def _ability_row(self, r: dict, amount: float, total: float, top: float, field: str) -> dict:

        casts, landed = r.get("casts"), sum(r.get(k) or 0 for k in ("hits", "crits", "ticks"))

        tried = landed + (r.get("avoided") or 0)

        name = self._spell_name(r["k"])

        tip = [name]

        if casts:
            tip.append(f"{_amount(casts)}× gewirkt je Kampf")

        for key, text in (("hits", "Treffer"), ("crits", "kritische Treffer"), ("ticks", "Ticks über Zeit"),
                          ("avoided", "verfehlt oder ausgewichen")):
            if r.get(key):
                tip.append(f"{_amount(r[key])} {text} je Kampf")

        return {
            "icon": sim_names.icon(r["k"]), "name": name,
            "bar": amount / top if top else 0,
            "shareText": f"{_number(100 * amount / total)} %" if amount and total else "",
            "cells": [
                _number(amount) if amount else "–",
                f"{_number(casts)}×" if casts else "–",
                f"{r['avg']:,.0f}".replace(",", ".") if r.get("avg") and (field == "dps" or not r.get("dps")) else "–",
                f"{_number(r['crit'])} %" if "crit" in r and amount else "–",
                f"{_number(100 * r['avoided'] / tried)} %" if r.get("avoided") and tried and amount else "–",
            ],
            "tip": "\n".join(tip),
        }

    def _fill_timeline(self, run: dict | None):

        example = (run or {}).get("casts") or {}

        self.timeline_empty.setVisible(not example)

        self.timeline_card.setVisible(bool(example))

        if not example:

            self.timeline_empty.label.setText(self._missing_text(run, "der Beispielkampf und seine Zauber"))

            self.timeline.set_data(None, [], None, str, None)

            return

        pool = example.get("pool")

        if pool:
            pool = dict(pool, title=POOL_LABELS.get(pool.get("name"), pool.get("name") or ""))

        key, what = measured_by(run)

        healing = key == "hps"

        self.timeline.measured = what

        self.timeline.set_data(
            sim_casts.lanes(example, self._spell_name, healing), sim_casts.damage_curve(example, healing=healing), pool,
            self._spell_name, sim_names.icon, end=example.get("end") or 0,
            unit_names=[sim_names.unit(n) if n else "" for n in example.get("units") or [""]],
        )

        self.timeline.show_span(float(self.span_switch.value()), None)

        average = ((run.get("metrics") or {}).get(key) or {}).get("avg")

        self.timeline_note.setText(
            f"Ein einzelner Kampf über {example.get('end') or 0:.0f} s mit {_number(sim_casts.rate(example, healing))} "
            f"{what} pro Sekunde" + (f" – im Mittel sind es {_number(average)}" if average else "")
            + ". Jeder Kampf fällt etwas anders aus; die Mittelwerte stehen unter „Fähigkeiten“."
        )

    def _doll_center(self, run: dict | None, req, total) -> dict:

        token = (req.class_token if req else "") or service.results.class_of(run or {})

        cls_name = token.capitalize() if token else ""

        # Name, Stufe, Talente und Schaden stehen seit 1.8.0 im Kopf der Seite.
        center = {"class": cls_name, "title": "Werte", "lines": []}

        state = getattr(self, "_worn_state", None) or {}

        if state.get("worn") and req is not None and req.updated:
            center["lines"].append("Angelegt, Stand aus dem Spiel: "
                                   + time.strftime("%d.%m. %H:%M", time.localtime(req.updated)))
        elif run and not state.get("worn"):
            center["lines"].append("Ausrüstung dieses Laufs vom "
                                   + time.strftime("%d.%m. %H:%M", time.localtime(run.get("at") or 0))
                                   + " – nicht die angelegte.")

        if run:

            if total is not None:
                center["lines"].append(f"Ausrüstung zusammen: Wert {_number(total)} {stat_label(run.get('ref') or '')}")

        stats = (run or {}).get("stats") or {}

        ep = (run or {}).get("ep") or {}

        groups = []

        for title, names in STAT_GROUPS:

            rows = []

            for name in names:

                plain, final = (stats.get("plain") or {}).get(name), (stats.get("final") or {}).get(name)

                # Was nur aus fremden Buffs kommt und kein Gewicht hat (Zauberschaden beim Jäger), ist hier nur Lärm.
                if (plain or final) and (plain or name in ep):
                    rows.append((stat_label(name), _amount(plain) if plain else "–", _amount(final) if final else "–"))

            groups.append((title, rows))

        groups.append(("Chancen im Kampf", [
            (PCT_LABELS.get(name, name), "", f"{_number((stats.get('pct') or {})[name])} %")
            for name in history.PSEUDO_ROWS if (stats.get("pct") or {}).get(name)
        ]))

        center["stats"] = groups

        photo, hint = self._photo(req)

        center["photo"], center["hint"] = photo, hint

        foot = []

        if stats.get("sets"):
            foreign = any(not sim_names.set_known(x) for x in stats["sets"])
            foot.append("Setboni: " + ", ".join(sim_names.set_labels(stats["sets"]))
                        + (" (teils Namen aus wowsims)" if foreign else ""))

        if state.get("changed") and stats:
            foot.append("Die Werte stammen vom letzten Sim, also noch mit der Ausrüstung davor.")

        if run and not stats:
            foot.append("Werte des Charakters: für diesen Lauf nicht gerechnet (vor Companion 1.5.0).")
        elif stats:
            foot.append("Werte wie wowsims sie rechnet – „im Kampf“ mit Buffs und Verbrauchsgütern dieses Kampfs. "
                        "Prozente rechnet wowsims nur im Kampf.")

        if not run:
            foot.append("Noch kein Sim: die Plätze zeigen die Ausrüstung aus der Anfrage, ohne Werte.")

        center["foot"] = "\n".join(foot)

        return center

    def _fill_talents(self, run: dict | None):

        req = self._selected()

        cls = catalog.CLASS_FILES.get(service.results.class_of(run), "") if run else ""

        if not cls and req is not None:
            cls = catalog.CLASS_FILES.get((req.class_token or "").upper(), "")

        if run:
            string = run.get("talents") or ""
            ranks = {}
            for k, v in (run.get("talentRanks") or {}).items():
                try:
                    ranks[int(k)] = int(v)
                except (TypeError, ValueError):
                    continue
            if not ranks and string and cls:
                # Vor 1.5.0 nur der Talentcode gemerkt: daraus zurück.
                from core.sim import talents as sim_talents

                ranks = sim_talents.ranks_of(cls, catalog._digits(cls, string))
            summary = run.get("talentText") or (catalog.tree_summary(cls, string) if cls else "")
            lines = [summary or "Talente nicht gemerkt."]
            if string:
                lines.append(f"Talentcode (wowsims): {string}")
        else:
            ranks = dict(req.talents or {}) if req is not None else {}
            lines = ["Noch kein Sim – die Bäume zeigen deine Talente aus der Anfrage."
                     if req is not None and req.talents is not None else "Talente unbekannt."]

        self.talents_text.setText(" · ".join(lines))

        info = req.talent_info if req is not None else {}

        key = (req.key if req else "", run.get("id") if run else "")

        self.talent_editor.load(cls, ranks, info, keep=key == getattr(self, "_talent_key", None))

        self._talent_key = key

        self._update_talent_sim()

    def _talent_base(self):
        """
        Die Anfrage, mit der „Mit diesen Talenten simmen“ rechnet, und ein
        Satz dazu: Ausrüstung des gewählten Laufs, sonst die angelegte.
        """

        req = self._selected()

        run = self._current_run()

        if req is None or not req.has_request:
            return None, ""

        replay = self._replay_request() if run and not run.get("legacy") else None

        if replay is not None:
            return replay, "Gerechnet wird mit der Ausrüstung dieses Laufs."

        return req, "Gerechnet wird mit deiner angelegten Ausrüstung."

    def _talent_template(self, ranks: dict):
        """(Titel der Vorlage, Grund wenn keine) für diese Talente."""

        req = self._selected()

        tid = self.template_box.currentData()

        if tid:
            t = catalog.template(tid)
            return (f"Vorlage (oben gewählt): {t.title}", "") if t else ("", "Diese Vorlage gibt es nicht mehr.")

        cls = catalog.CLASS_FILES.get((req.class_token or "").upper(), "") if req else ""

        t, why = catalog.choose(req.class_token if req else "", catalog.talent_string(cls, ranks),
                                solo=self._kind() == "solo")

        return (f"Vorlage für diese Talente: {t.title}", "") if t else ("", why)

    def _update_talent_sim(self):

        if not hasattr(self, "talent_editor"):
            return

        editor = self.talent_editor

        base, gear_line = self._talent_base()

        if not editor.cls or base is None:
            editor.set_sim(False, "")
            return

        title, why = self._talent_template(editor.ranks())

        if self.run is not None:
            why = why or "Es läuft schon ein Sim."

        problems = base.problems()

        if problems:
            why = why or " ".join(problems)

        head = " · ".join(x for x in (title, gear_line) if x)

        editor.set_sim(not why, why, head)

    def _sim_talents(self, ranks: dict):

        import dataclasses

        base, _ = self._talent_base()

        run = self._current_run()

        if base is None or self.run is not None:
            return

        req = dataclasses.replace(base, talents=dict(ranks), candidates=[], fingerprint="")

        self._launch(req, replay_of=(run.get("id") if run else "") or "talente", label="Eigene Talente")

    def _fill_fight(self, run: dict):

        lines = [f"Vorlage: {run.get('title', '?')}"]

        if run.get("fightText"):
            lines.append(f"Kampf: {run['fightText']}")
        else:
            lines.append("Kampf: wie die Vorlage (vor Companion 1.5.0 nicht gemerkt).")

        lines.append(f"Durchläufe: {run.get('iterations', '?')}")

        hunter = run.get("hunter") or {}

        if hunter.get("text"):
            lines.append(hunter["text"])
        elif (run.get("class") or "").upper() == "HUNTER":
            lines.append("Begleiter, Munition und Köcher: wie die Vorlage (vor Companion 1.5.0 nicht gemerkt).")

        if run.get("race"):
            lines.append(f"Volk: {run['race']}")

        self.fight_text.setText("\n".join(lines))

    def _replay_request(self):
        """Die Anfrage mit Ausrüstung und Talenten des gewählten Laufs - oder None."""

        import dataclasses

        req = self._selected()

        run = self._current_run()

        if req is None or not run or not run.get("gearStrings") or not run.get("talentRanks"):
            return None

        ranks = {}

        for k, v in run["talentRanks"].items():
            try:
                ranks[int(k)] = int(v)
            except (TypeError, ValueError):
                continue

        return dataclasses.replace(req, gear=dict(run["gearStrings"]), talents=ranks, candidates=[],
                                   unknown=[], fingerprint=run.get("fingerprint") or "")

    def _replay(self):

        req = self._replay_request()

        run = self._current_run()

        if req is None or self.run is not None:
            return

        self._launch(req, replay_of=run.get("replayOf") or run.get("id"))

    # --------------------------------------------------

    def _update_buttons(self):

        running = self.run is not None

        self.profile_box.setEnabled(not running)

        if hasattr(self, "profile_tree"):
            self._update_profile_buttons()

        req = self._selected()

        self.start_button.setVisible(not running)

        self.cancel_button.setVisible(running)

        self.progress.setVisible(running)

        ok = req is not None and req.has_request and not req.problems()

        # Ohne Sim für diese Skillung wäre jede Vorlage die einer anderen.
        support = getattr(self, "_support", None)

        self.start_button.setEnabled(ok and self.template_box.count() > 0 and (support is None or support.ok))

        t = self._current_template()

        for view in (self.enchant_view, self.gear_view):
            view.set_state(not running and self.start_button.isEnabled(), bool(t and (t.tank or t.variant == "tank")))

        note = self.change_text(req) if not running else ""

        self.change_note.setText(note)

        self.change_note.setVisible(bool(note))

        for w in (self.template_box, self.kind_box, self.pet_box, self.iterations_box, self.tree, self.custom):
            w.setEnabled(not running)

        self.pet_box.setVisible(bool(req and req.class_token.upper() == "HUNTER"))

        run = self._current_run() if hasattr(self, "runs") else None

        replay = self._replay_request() if run else None

        same = bool(run and req and not run.get("replayOf") and run.get("fingerprint") == req.fingerprint)

        if run is None:
            why = ""
        elif run.get("legacy") or replay is None:
            why = "Für diesen Lauf ist die Ausrüstung nicht vollständig gemerkt (vor Companion 1.5.0)."
        elif same:
            why = "Das ist deine angelegte Ausrüstung – dafür oben „Sim starten“."
        elif replay.problems():
            why = " ".join(replay.problems())
        else:
            why = ("Rechnet noch einmal mit Ausrüstung und Talenten dieses Laufs – mit Vorlage, Kampf und "
                   "Durchläufen von oben. Das Ergebnis steht nur hier, nicht im Spiel.")

        self.replay_button.setVisible(run is not None)

        self.replay_button.setEnabled(not running and bool(run) and not same and replay is not None
                                      and not run.get("legacy") and not replay.problems()
                                      and self.template_box.count() > 0)

        self.replay_button.setToolTip(why)

        if not running and req is not None and not ok:

            problems = req.problems()

            if req.enabled is False:
                self.status.setText("Für diesen Charakter sind Sims im Spiel ausgeschaltet (/wc sim an).")
            elif problems:
                self.status.setText(" ".join(problems))

        self._update_talent_sim()

    # --------------------------------------------------
    # 1.6.0: Profile
    # --------------------------------------------------

    def _profile_recs(self, req) -> list:

        if req is None:
            return []

        return sim_profiles.of(getattr(self.data, "profiles", {}), self.data.store, req.key)

    def _profile_name(self) -> str:

        return sim_profiles.clean_name(self.profile_box.currentText())

    def _fill_profiles(self):
        """Nur zeichnen: Profile aus dem schon gelesenen Stand."""

        req = self._selected()

        profs = self._profile_recs(req)

        data = getattr(self.data, "profiles", {})

        keep = self.profile_tree.currentItem().data(0, Qt.UserRole) if self.profile_tree.currentItem() else None

        self.profile_tree.blockSignals(True)

        self.profile_tree.clear()

        self.profile_box.clear()

        current = None

        if req is not None:

            active = sim_profiles.active_name(self.data.store, req.key)

            now = sim_profiles.for_request(data, self.data.store, req.key, req)

            cls = catalog.CLASS_FILES.get(req.class_token.upper(), "")

            for rec in profs:

                name = sim_profiles.name_of(rec)

                where = []

                if name.casefold() == active.casefold():
                    where.append("Standard")

                if req.tfp and rec.get("tfp") == req.tfp:
                    where.append("passt zur Skillung")

                if now is not None and sim_profiles.name_of(now).casefold() == name.casefold():
                    where.append("gilt jetzt")

                talents = catalog.tree_summary(cls, rec.get("talents") or "") if cls and rec.get("talents") else "?"

                when = time.strftime("%d.%m. %H:%M", time.localtime(rec.get("at") or 0))

                item = QTreeWidgetItem([name, talents, when, " · ".join(where) or "–"])

                item.setData(0, Qt.UserRole, name)

                item.setToolTip(0, rec.get("title") or name)

                if rec.get("tfp") is None and sim_profiles.name_of(rec):
                    item.setToolTip(3, "Ohne Talentabdruck (vor WeintCodex 1.1.24.0 gerechnet): im Spiel "
                                       "nur über den eigenen Abdruck des Addons zuzuordnen, sonst als Standard.")

                self.profile_tree.addTopLevelItem(item)

                self.profile_box.addItem(name)

                if name == keep:
                    current = item

            self._suggested = None

            self._suggest_profile()

        if current is None and self.profile_tree.topLevelItemCount():
            current = self.profile_tree.topLevelItem(0)

        self.profile_tree.setCurrentItem(current)

        self.profile_tree.blockSignals(False)

        self.profile_card.setVisible(bool(profs))

        # So hoch wie die Zeilen (höchstens sechs), kein leerer Kasten.
        rows = max(1, min(6, self.profile_tree.topLevelItemCount()))

        first = self.profile_tree.topLevelItem(0)

        row_h = self.profile_tree.visualItemRect(first).height() if first is not None else 0

        row_h = row_h if row_h > 0 else self.profile_tree.fontMetrics().height() + 8

        self.profile_tree.setFixedHeight(self.profile_tree.header().sizeHint().height() + rows * row_h + 6)

        self._update_profile_buttons()

    def _suggest_profile(self):
        """Der Name fürs Profil folgt dem Kampf - bis jemand selbst einen eingibt."""

        req = self._selected()

        if req is None:
            return

        if self._suggested is not None and self._profile_name() != self._suggested:
            return

        self._suggested = sim_profiles.suggest(getattr(self.data, "profiles", {}), self.data.store, req.key, req,
                                               service.default_profile_name(req), self.custom_fight())

        self.profile_box.setEditText(self._suggested)

    def _selected_profile(self) -> str:

        item = self.profile_tree.currentItem()

        return item.data(0, Qt.UserRole) if item is not None else ""

    def _update_profile_buttons(self):

        name = self._selected_profile()

        req = self._selected()

        idle = self.run is None

        active = sim_profiles.active_name(self.data.store, req.key) if req else ""

        self.profile_default.setEnabled(idle and bool(name) and name.casefold() != active.casefold())

        self.profile_rename.setEnabled(idle and bool(name))

        self.profile_delete.setEnabled(idle and bool(name))

    def _change_profiles(self, change) -> bool:
        """
        Profile ändern: von der Platte lesen, ändern, beides speichern und
        die Datei fürs Addon neu schreiben. Ein Klick, kein refresh().
        """

        req = self._selected()

        if req is None or self.run is not None:
            return False

        store = sim_results.load_store()

        data = sim_profiles.load()

        try:
            data, store = change(data, store, req.key)

        except (KeyError, ValueError) as exc:
            self.status.setText(str(exc).strip("'\""))
            return False

        sim_results.save_store(store)

        sim_profiles.save(data)

        written = sim_results.write_addon_file(getattr(self.manager.state, "addon_path", None), store,
                                               profiles=data)

        self.data.store = store

        self.data.profiles = data

        self.status.setText("Gespeichert – im Spiel nach /reload." if written
                            else "Gespeichert, aber die Datei fürs Addon konnte nicht geschrieben werden.")

        self.refresh()

        return True

    def _profile_make_default(self):

        name = self._selected_profile()

        if name:
            self._change_profiles(lambda d, s, k: (d, sim_profiles.activate(d, s, k, name)))

    def _profile_rename(self, new: str | None = None):

        old = self._selected_profile()

        if not old:
            return

        if new is None:

            from PySide6.QtWidgets import QInputDialog

            new, ok = QInputDialog.getText(self, "Profil umbenennen", "Neuer Name:", text=old)

            if not ok:
                return

        self._change_profiles(lambda d, s, k: sim_profiles.rename(d, s, k, old, new))

    def _profile_delete(self, confirmed: bool = False):

        name = self._selected_profile()

        if not name:
            return

        if not confirmed:

            from PySide6.QtWidgets import QMessageBox

            answer = QMessageBox.question(
                self, "Profil löschen",
                f"Profil „{name}“ löschen? Der Lauf bleibt im Verlauf, im Spiel steht das Profil nach "
                "/reload nicht mehr.",
            )

            if answer != QMessageBox.Yes:
                return

        self._change_profiles(lambda d, s, k: sim_profiles.delete(d, s, k, name))

    def _on_auto(self, on: bool):

        self._save_switch(sim_watch.AUTO_KEY, on)

    def _on_auto_due(self, on: bool):

        self._save_switch(sim_watch.AUTO_DUE_KEY, on)

    def _save_switch(self, key: str, on: bool):

        config = getattr(self.manager, "config", None)

        if config is None:
            return

        config.data[key] = bool(on)

        try:
            config.save()

        except Exception as exc:
            logger = getattr(self.manager, "logger", None)
            if logger is not None:
                logger.warning(f"Einstellung nicht gespeichert: {exc}")

    def select(self, key: str) -> bool:
        """Einen Charakter in der Liste wählen (aus einer Meldung)."""

        self.data = self.loader.result

        self.refresh()

        for i in range(self.tree.topLevelItemCount()):

            item = self.tree.topLevelItem(i)

            if item.data(0, Qt.UserRole) == key:

                self.tree.setCurrentItem(item)

                return True

        return False

    def start_for(self, key: str) -> bool:
        """
        1.6.0: den Sim für eine im Spiel bereitgelegte Anfrage starten -
        mit Vorlage, Kampf und Durchläufen, wie sie auf der Seite stehen.
        False: läuft schon einer, Anfrage unvollständig oder keine Vorlage.
        """

        if self.run is not None or not self.select(key):
            return False

        req = self._selected()

        if req is None or not req.has_request or req.problems() or self.template_box.count() == 0:
            return False

        support = getattr(self, "_support", None)

        if support is not None and not support.ok:
            return False

        self._launch(req)

        return True

    def _start(self):

        req = self._selected()

        if req is None or self.run is not None:
            return

        self._launch(req)

    def _measure_enchants(self, metric: str = ""):
        """Alle Verzauberungen für die angelegte Ausrüstung messen."""

        self._compare("enchants", enchant_run.EnchantRun, metric=metric)

    def _measure_gear(self, chosen, carry: bool = True, metric: str = ""):
        """Die angeklickten Teile aus Taschen und Bank in jeder Kombination rechnen (1.12.0)."""

        self._compare("topgear", topgear_run.TopGearRun, chosen=chosen, carry=carry, metric=metric)

    def _compare(self, kind: str, run_class, **extra):
        """Ein Vergleich mit Vorlage und Kampf von oben; das Ergebnis bleibt in der Companion."""

        req = self._selected()

        if req is None or self.run is not None or not self.start_button.isEnabled():
            return

        self.progress.setRange(0, 0)

        self.status.setText("")

        self._run_key = req.key

        self._replaying, self._comparing = False, kind

        self.run = run_class(
            req,
            self.template_box.currentData(),
            self._kind() == "solo",
            int(self.iterations_box.currentData()),
            None,
            fight=self.custom_fight(),
            pet=self._pet_choice() if req.class_token.upper() == "HUNTER" else sim_hunter.GAME,
            **extra,
            status=self.simStatus.emit,
            progress=self.simProgress.emit,
            finished=self.simFinished.emit,
        )

        self._update_buttons()

        self.run.start()

    def _show_enchants(self):

        req = self._selected()

        self.enchant_view.show_record(getattr(self.data, "enchants", {}).get(req.key) if req else None, req)

    def _show_gear(self):

        req = self._selected()

        self.gear_view.show_request(req, getattr(self.data, "topgear", {}).get(req.key) if req else None)

    def _launch(self, req, replay_of: str = "", label: str = ""):
        """`replay_of`: Wiederholung eines Laufs aus dem Verlauf - geht nicht ans Addon."""

        if self.run is not None:
            return

        self.progress.setRange(0, 0)

        self.status.setText("")

        self._run_key = req.key

        self._replaying = bool(replay_of)

        self.run = service.SimRun(
            req,
            self.template_box.currentData(),
            self._kind() == "solo",
            int(self.iterations_box.currentData()),
            getattr(self.manager.state, "addon_path", None),
            fight=self.custom_fight(),
            replay_of=replay_of,
            label=label,
            pet=self._pet_choice() if req.class_token.upper() == "HUNTER" else sim_hunter.GAME,
            profile="" if replay_of else self._profile_name(),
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

        # Solange nichts fertig ist (Messreihen melden erst am Schluss), läuft der Balken durch.
        if total > 0 and done > 0:

            self.progress.setRange(0, total)

            self.progress.setValue(done)

    def _on_finished(self, record, error: str):

        self.run = None

        if error:

            self.status.setText(error)

        elif self._comparing:
            view, name = (GEAR, "Taschen") if self._comparing == "topgear" else (ENCHANTS, "Verzauberungen")

            getattr(self.data, self._comparing)[self._run_key] = record

            self.status.setText(f"Fertig. Das Ergebnis steht unter „{name}“.")

            self.view_switch.setValue(view)

            self.views.setCurrentIndex(view)

        elif getattr(self, "_replaying", False):

            self._remember(record)

            self.status.setText("Fertig. Die Wiederholung steht nur hier im Verlauf, nicht im Spiel.")

        else:

            self.data.store[self._run_key] = record

            self.data.profiles = sim_profiles.load()

            self._remember(record)

            self.status.setText(
                "Fertig. Im Spiel nach /reload unter WeintCodex sichtbar."
                if not any("nicht geschrieben" in w for w in record.get("warnings") or [])
                else "Fertig, aber die Datei fürs Addon konnte nicht geschrieben werden."
            )

            # Zwei Sims mit denselben Talenten (üblicher Schlachtzug und
            # Onyxia): im Spiel gilt der zuletzt gerechnete - das gehört gesagt.
            same = sim_profiles.matching(self.data.profiles, self.data.store, self._run_key, record.get("tfp") or "")

            if len(same) > 1:
                self.status.setText(self.status.text() + f" Dort gilt jetzt „{sim_profiles.name_of(record)}“ – "
                                    "umstellen kannst du das unter „Verlauf“ mit „Als Standard“.")

        self._replaying, self._comparing = False, ""

        self._update_buttons()

        self.refresh()

    def _remember(self, record: dict):
        """
        Den neuen Lauf zeigen, ohne die Datei neu zu lesen: der Verlauf
        liegt fertig auf der Platte, die Seite liest ihn beim nächsten
        Laden ohnehin. Hier genügt der Eintrag aus dem Speicher.
        """

        runs = history.read(history.path_next_to()).get(self._run_key)

        if runs:
            self.data.runs[self._run_key] = runs
            self._select_run = runs[0].get("id")
