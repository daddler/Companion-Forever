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

from core.sim import catalog, history, service, wowsims
from core.sim import fight as sim_fight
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
from gui.widgets.paperdoll import PaperDoll
from gui.widgets.talenttree import TalentEditor
from gui.widgets.segmented_control import SegmentedControl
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


def compare_line(run: dict, other: dict | None) -> str:
    """
    Schaden gegenüber dem Lauf, von dem eine Wiederholung ausging. Unter
    zwei Standardfehlern der Differenz: kein messbarer Unterschied - wie
    im Tooltip von WeintCodex, damit Rauschen nicht als Gewinn erscheint.
    """

    a = ((run or {}).get("metrics") or {}).get("dps") or {}
    b = ((other or {}).get("metrics") or {}).get("dps") or {}
    if "avg" not in a or "avg" not in b:
        return ""
    diff = float(a["avg"]) - float(b["avg"])
    se = (float(a.get("se") or 0) ** 2 + float(b.get("se") or 0) ** 2) ** 0.5
    sign = "+" if diff >= 0 else "−"
    text = f"Gegenüber dem Ausgangslauf: {sign}{_number(abs(diff))} ± {_number(se)} Schaden pro Sekunde"
    if abs(diff) < 2 * se or diff == 0:
        return text + " – kein messbarer Unterschied (unter zwei Standardfehlern)."
    return text + (" – mehr Schaden." if diff > 0 else " – weniger Schaden.")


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

        column.addWidget(chars, 1)

        #
        # Rechnen
        #

        controls = Card()

        controls.addWidget(eyebrow_label("RECHNEN"))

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

        controls.addWidget(prow)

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
        # "allein", keine für Dungeons - dafür lässt sich der Kampf selbst
        # einstellen (core/sim/fight.py).
        #
        self.kind_box = QComboBox()

        for label, key in (("Schlachtzug (Vorlage)", "raid"), ("Allein (Vorlage)", "solo"),
                           ("Eigener Kampf, z. B. Dungeon", "custom")):
            self.kind_box.addItem(label, key)

        self.kind_box.setToolTip(
            "Schlachtzug: Boss Stufe 63, 3 Minuten, alle Buffs des Schlachtzugs.\n"
            "Allein: Stufe 60, 1 Minute, ohne Gruppe – fürs Leveln und Farmen.\n"
            "Eigener Kampf: Dauer, Ziele, Stufe, Buffs und Verbrauchsgüter selbst einstellen."
        )

        self.kind_box.currentIndexChanged.connect(lambda *_: self._on_kind())

        line.addWidget(self.kind_box)

        #
        # 1.5.0: Begleiter des Jägers - wie im Spiel (Codex ab 1.1.23.0),
        # ohne oder ein Tier zum Ausprobieren. Nur für Jäger sichtbar.
        #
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

        line.addWidget(self.pet_box)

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

        controls.addWidget(self.auto_box)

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

        controls.addWidget(self.auto_due_box)

        self.fight_line = muted_label()

        self.fight_line.setWordWrap(True)

        controls.addWidget(self.fight_line)

        self.custom = self._build_custom()

        self.custom.setVisible(False)

        controls.addWidget(self.custom)

        self.progress = QProgressBar()

        self.progress.setTextVisible(False)

        self.progress.setFixedHeight(6)

        self.progress.setVisible(False)

        controls.addWidget(self.progress)

        self.status = muted_label()

        controls.addWidget(self.status)

        # 1.7.0: was sich seit dem Sim geändert hat, und ob WeintCodex einen neuen empfiehlt.
        self.change_note = muted_label()

        self.change_note.setWordWrap(True)

        self.change_note.setVisible(False)

        controls.addWidget(self.change_note)

        column.addWidget(controls)

        #
        # 1.6.0: Profile des Charakters
        #

        pcard = Card()

        pcard.addWidget(eyebrow_label("PROFILE"))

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

        column.addWidget(pcard)

        #
        # Ergebnisse: links jeder Lauf, rechts der gewählte (1.5.0)
        #

        result = Card()

        result.addWidget(eyebrow_label("ERGEBNISSE"))

        body = QHBoxLayout()

        body.setSpacing(16)

        left = QVBoxLayout()

        self.runs = QTreeWidget()

        self.runs.setColumnCount(3)

        self.runs.setHeaderLabels(["Gerechnet", "Vorlage", "Schaden/s"])

        self.runs.setRootIsDecorated(False)

        self.runs.setMinimumWidth(300)

        self.runs.setMinimumHeight(200)

        style_tree(self.runs)

        rhead = self.runs.header()

        rhead.setSectionResizeMode(0, QHeaderView.ResizeToContents)

        rhead.setSectionResizeMode(1, QHeaderView.Stretch)

        rhead.setSectionResizeMode(2, QHeaderView.ResizeToContents)

        self.runs.currentItemChanged.connect(lambda *_: self._show_run())

        left.addWidget(self.runs, 1)

        self.runs_note = muted_label()

        self.runs_note.setText(
            f"Jeder Sim bleibt hier stehen, höchstens {history.LIMIT} je Charakter. "
            "Fett: das Ergebnis, das im Spiel steht."
        )

        left.addWidget(self.runs_note)

        body.addLayout(left, 2)

        right = QVBoxLayout()

        self.result_head = muted_label()

        right.addWidget(self.result_head)

        # Wert = Index im Stapel; die Charakteransicht (1.5.0) liegt hinten,
        # steht aber vorn und ist die erste Ansicht.
        self.view_switch = SegmentedControl([
            ("Charakter", 4), ("Statgewichte", 0), ("Liste", 1), ("Talente", 2), ("Kampf", 3),
        ])

        self.view_switch.valueChanged.connect(self._on_view)

        right.addWidget(self.view_switch, 0, Qt.AlignLeft)

        self.views = QStackedWidget()

        weights_view = QWidget()

        wcol = QVBoxLayout(weights_view)

        wcol.setContentsMargins(0, 0, 0, 0)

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

        wcol.addWidget(self.weights, 1)

        self.weights_note = muted_label()

        wcol.addWidget(self.weights_note)

        self.views.addWidget(weights_view)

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

        self.views.addWidget(self.gear)

        # 1.5.0: Talente zum Ansehen und Ändern (gui/widgets/talenttree.py).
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
        self.views.addWidget(tbox)

        self.fight_text = self._text_view()

        self.doll = PaperDoll()

        self.views.addWidget(self.doll)

        self.views.setCurrentIndex(4)

        self.view_switch.setValue(4)

        right.addWidget(self.views, 1)

        self.result_foot = muted_label()

        right.addWidget(self.result_foot)

        actions = QHBoxLayout()

        self.replay_button = QPushButton("Mit dieser Ausrüstung neu rechnen")

        self.replay_button.setObjectName("secondary")

        self.replay_button.setCursor(Qt.PointingHandCursor)

        self.replay_button.clicked.connect(self._replay)

        actions.addWidget(self.replay_button)

        actions.addStretch(1)

        right.addLayout(actions)

        body.addLayout(right, 3)

        result.addLayout(body, 1)

        column.addWidget(result, 4)

        #
        # Seit 1.5.0 rollt die Seite: die Charakteransicht braucht die
        # Höhe von acht Plätzen und den Waffen darunter.
        #

        scroll = QScrollArea()

        scroll.setWidgetResizable(True)

        scroll.setFrameShape(QScrollArea.NoFrame)

        # Mit Auswahl: ein bloßes "background:transparent" erbt jedes Kind,
        # auch der Akzentknopf "Sim starten" - der stand dann unsichtbar da.
        restyle(scroll, "QScrollArea{background:transparent;border:none;}")

        scroll.viewport().setAutoFillBackground(False)

        content.setAutoFillBackground(False)

        content.setMinimumHeight(1180)

        scroll.setWidget(content)

        self.stack.addWidget(scroll)

        self.addWidget(self.stack, 1)

        self._show_empty()

    # --------------------------------------------------

    def _build_custom(self) -> QWidget:
        """Eigener Kampf: Dauer, Ziele, Stufe, Buffs, Verbrauchsgüter."""

        box = QWidget()

        grid = QGridLayout(box)

        grid.setContentsMargins(0, 4, 0, 0)

        grid.setHorizontalSpacing(12)

        self.duration_box = QComboBox()

        for sec in sim_fight.DURATIONS:
            self.duration_box.addItem(sim_fight._minutes(sec), sec)

        self.duration_box.setToolTip("Wie lange der Kampf dauert. Kurze Kämpfe: Abklingzeiten und Pull zählen mehr.")

        self.targets_box = QSpinBox()

        self.targets_box.setRange(1, sim_fight.MAX_TARGETS)

        self.targets_box.setSuffix(" Ziel(e)")

        self.targets_box.setToolTip(
            "Wie viele Gegner gleichzeitig. Ob die Rotation mehrere Ziele nutzt (Wirbelwind, "
            "Salve …), entscheidet die Vorlage von wowsims. Tanks rechnen immer mit einem."
        )

        self.level_box = QComboBox()

        for lvl in sim_fight.LEVELS:
            self.level_box.addItem(f"Stufe {lvl}" + (" (Schlachtzugboss)" if lvl == 63 else ""), lvl)

        self.level_box.setToolTip("Je höher das Ziel, desto öfter verfehlst du – Trefferwertung zählt mehr.")

        self.raid_buffs_box = QCheckBox("Buffs des Schlachtzugs")

        self.raid_buffs_box.setToolTip("Mal der Wildnis, Seelenstärke, Totems, Kriegsschrei … – so, wie die Vorlage sie setzt.")

        self.party_buffs_box = QCheckBox("Buffs der Gruppe und Segen")

        self.party_buffs_box.setToolTip("Auren, Totems der eigenen Gruppe und die Segen am Spieler – so, wie die Vorlage sie setzt.")

        self.debuffs_box = QCheckBox("Debuffs am Ziel")

        self.debuffs_box.setToolTip("Rüstung zerreißen, Fluch der Elemente, Feenfeuer … – so, wie die Vorlage sie setzt.")

        self.consumables_box = QCheckBox("Verbrauchsgüter")

        self.consumables_box.setToolTip("Fläschchen, Elixiere, Essen und Tränke der Vorlage.")

        grid.addWidget(QLabel("Dauer"), 0, 0)

        grid.addWidget(self.duration_box, 0, 1)

        grid.addWidget(QLabel("Gegner"), 0, 2)

        grid.addWidget(self.targets_box, 0, 3)

        grid.addWidget(QLabel("Ziel"), 0, 4)

        grid.addWidget(self.level_box, 0, 5)

        grid.addWidget(self.raid_buffs_box, 1, 0, 1, 2)

        grid.addWidget(self.party_buffs_box, 1, 2, 1, 2)

        grid.addWidget(self.debuffs_box, 1, 4)

        grid.addWidget(self.consumables_box, 1, 5)

        hint = muted_label()

        hint.setText(sim_fight.DUNGEON_HINT + " Eine Dungeon-Vorlage hat wowsims nicht – "
                     "stell den Kampf hier selbst ein; die Buffs lassen sich nur ganz ein- "
                     "oder ausschalten, nicht einzeln.")

        hint.setWordWrap(True)

        grid.addWidget(hint, 2, 0, 1, 6)

        grid.setColumnStretch(6, 1)

        for w in (self.duration_box, self.level_box):
            w.currentIndexChanged.connect(lambda *_: self._show_fight())

        self.targets_box.valueChanged.connect(lambda *_: self._show_fight())

        for w in (self.raid_buffs_box, self.party_buffs_box, self.debuffs_box, self.consumables_box):
            w.toggled.connect(lambda *_: self._show_fight())

        return box

    def _kind(self) -> str:

        return self.kind_box.currentData() or "raid"

    def _current_template(self):
        """Die gewählte Vorlage; bei "Automatisch" die vorgeschlagene."""

        tid = self.template_box.currentData()

        if tid:
            return catalog.template(tid)

        return getattr(self, "_auto", None)

    def _set_fight(self, f) -> None:

        widgets = (self.duration_box, self.targets_box, self.level_box, self.raid_buffs_box,
                   self.party_buffs_box, self.debuffs_box, self.consumables_box)

        for w in widgets:
            w.blockSignals(True)

        i = self.duration_box.findData(f.duration)

        if i < 0:
            self.duration_box.addItem(sim_fight._minutes(f.duration), f.duration)
            i = self.duration_box.count() - 1

        self.duration_box.setCurrentIndex(i)

        self.targets_box.setValue(f.targets)

        self.level_box.setCurrentIndex(max(0, self.level_box.findData(f.level)))

        self.raid_buffs_box.setChecked(f.raid_buffs)

        self.party_buffs_box.setChecked(f.party_buffs)

        self.debuffs_box.setChecked(f.debuffs)

        self.consumables_box.setChecked(f.consumables)

        for w in widgets:
            w.blockSignals(False)

    def custom_fight(self):
        """Der eigene Kampf aus den Feldern (nur mit "Eigener Kampf")."""

        if self._kind() != "custom":
            return None

        base = self._current_template()

        f = sim_fight.defaults_of(base) if base else sim_fight.Fight()

        f.duration = int(self.duration_box.currentData() or f.duration)

        f.variation = 0

        f.targets = int(self.targets_box.value())

        f.level = int(self.level_box.currentData() or f.level)

        f.raid_buffs = self.raid_buffs_box.isChecked()

        f.party_buffs = self.party_buffs_box.isChecked()

        f.debuffs = self.debuffs_box.isChecked()

        f.consumables = self.consumables_box.isChecked()

        return f

    def _on_kind(self):

        custom = self._kind() == "custom"

        self.custom.setVisible(custom)

        self._fill_templates()

        if custom:
            base = self._current_template()
            if base is not None:
                self._set_fight(sim_fight.defaults_of(base))

        self._show_fight()

        self._update_talent_sim()

    def _on_template(self):

        self._show_fight()

        self._update_talent_sim()

    def _show_fight(self):
        """Eine Zeile: womit gerechnet wird."""

        t = self._current_template()

        if t is None:
            self.fight_line.setText("")
            return

        f = self.custom_fight() or sim_fight.defaults_of(t)

        # Die Liste schneidet lange Namen ab – die ganze Vorlage steht darunter,
        # und was sie vorgibt und was nicht: gerechnet wird mit deinen Talenten.
        req = self._selected()
        lines = ["Kampf: " + sim_fight.describe(f), "Vorlage: " + t.title]
        if req is not None and req.talents is not None:
            mine = catalog.tree_summary(t.cls, catalog.talent_string(t.cls, req.talents).string)
            gives = "Drehung und Kampf" if t.cls == "hunter" else "Drehung, Begleiter und Kampf"
            lines.append(f"Gerechnet wird mit deinen Talenten ({mine}); die Vorlage gibt nur {gives} "
                         f"vor – gebaut ist sie für {t.built_for}.")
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

        self._fill_templates()

        self._fill_profiles()

        self._show_result()

        self._update_buttons()

    def _fill_templates(self):

        req = self._selected()

        self.template_box.clear()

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

        if best is None and why:
            self.status.setText(why)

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

            dps = metric_text(run.get("metrics"), "dps", short=True)

            item = QTreeWidgetItem([when, title, dps or "–"])

            item.setData(0, Qt.UserRole, run.get("id"))

            tip = [title]

            if run.get("fightText"):
                tip.append("Kampf: " + run["fightText"])

            if not dps:
                tip.append("Schaden im Mittel nicht gemessen" +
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

            self._fill_doll(None, req)

            self._fill_talents(None)

            self._update_buttons()

            return

        when = time.strftime("%d.%m.%Y %H:%M", time.localtime(run.get("at") or 0))

        head = [f"{run.get('title', '?')} · {run.get('iterations', '?')} Durchläufe · {when}"]

        measured = metrics_line(run.get("metrics"))

        if measured:
            head.append(measured)
        else:
            head.append("Schaden im Mittel: nicht gemessen" +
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

        foot = ["Hinweis: " + w for w in run.get("warnings") or []]

        foot += self._gear_notes

        foot.append(f"Gerechnet mit wowsims/forever {run.get('wowsims', '')} (MIT).")

        self.result_foot.setText("\n".join(foot))

        self._update_buttons()

    def _fill_weights(self, run: dict, req):

        ep = run.get("ep") or {}

        se = run.get("se") or {}

        ref = run.get("ref") or ""

        for name, value in sorted(ep.items(), key=lambda kv: -abs(kv[1])):

            err = se.get(name)

            item = QTreeWidgetItem([
                stat_label(name) + (" (Bezug = 1)" if name == ref else ""),
                f"{value:.2f}",
                f"{err:.2f}" if isinstance(err, (int, float)) else "?",
            ])

            item.setToolTip(0, name)

            self.weights.addTopLevelItem(item)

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

        self.weights_note.setText("\n".join(note))

    def _describe(self, row: dict, run: dict | None) -> dict:
        """
        Was über einen Platz bekannt ist, in der Rangfolge der Quellen:
        das Spiel (Addon ab 1.1.22.0) vor dem Bestand von WeintCodex vor
        wowsims (englisch). `english` sagt, ob ein englischer Name dasteht.
        """

        game = row.get("game") or {}

        item_id = row.get("id")

        german = game.get("name") or (self.data.names.get(item_id) if isinstance(item_id, int) else None)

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

    def _fill_doll(self, run: dict | None, req):
        """Die Charakteransicht: Plätze ringsum, Werte in der Mitte."""

        from core.sim import value as sim_value
        from gui.theme.wow_colors import QUALITY_COLORS

        rows = run.get("gearRows") if run else None

        if rows is None and req is not None:
            # Noch kein Lauf: die angelegte Ausrüstung aus der Anfrage.
            rows = history.gear_rows(req.gear, None, req.items)

        ep = (run or {}).get("ep") or {}

        se = (run or {}).get("se") or {}

        ref = (run or {}).get("ref") or ""

        slots = {}

        total, counted = 0.0, 0

        for row in rows or []:

            slot = row.get("slot")

            d = self._describe(row, run)

            sub = " · ".join(x for x in (f"Stufe {d['ilvl']}" if d["ilvl"] else "", d["enchant"]) if x)

            info = {
                "caption": history.SLOT_LABELS.get(slot, slot),
                "name": d["name"],
                "color": QUALITY_COLORS.get(d["quality"]) if d["quality"] is not None else None,
                "sub": sub,
            }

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

                info["value"] = f"Wert {_number(worth['value'])} {stat_label(ref)}"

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

            info["tip"] = "\n".join(tip)

            slots[slot] = info

        for slot, label in history.SLOT_LABELS.items():
            slots.setdefault(slot, {"caption": label})

        self.doll.set_data(slots, self._doll_center(run, req, total if counted else None))

    def _doll_center(self, run: dict | None, req, total) -> dict:

        token = (req.class_token if req else "") or service.results.class_of(run or {})

        cls_name = token.capitalize() if token else ""

        center = {"class": cls_name, "title": req.name if req else "", "lines": []}

        parts = [f"Stufe {req.level}" if req and req.level else "", catalog.class_label(token) if token else ""]

        center["subtitle"] = " · ".join(p for p in parts if p)

        if run:

            if run.get("talentText"):
                center["lines"].append(run["talentText"])

            measured = metric_text(run.get("metrics"), "dps")

            center["lines"].append(f"Schaden pro Sekunde: {measured}" if measured else "Schaden pro Sekunde: nicht gemessen")

            if total is not None:
                center["lines"].append(f"Ausrüstung zusammen: Wert {_number(total)} {stat_label(run.get('ref') or '')}")

        stats = (run or {}).get("stats") or {}

        rows = []

        for name in history.STAT_ROWS:
            plain, final = (stats.get("plain") or {}).get(name), (stats.get("final") or {}).get(name)
            if plain or final:
                rows.append((stat_label(name), _amount(plain) if plain else "–", _amount(final) if final else "–"))

        for name in history.PSEUDO_ROWS:
            pct = (stats.get("pct") or {}).get(name)
            if pct:
                rows.append((PCT_LABELS.get(name, name), "", f"{_number(pct)} %"))

        center["stats"] = rows

        foot = []

        if stats.get("sets"):
            foot.append("Setboni: " + ", ".join(stats["sets"]) + " (Namen aus wowsims)")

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

        self.start_button.setEnabled(ok and self.template_box.count() > 0)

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

            base = service.default_profile_name(req)

            self.profile_box.setEditText(sim_profiles.suggest(data, self.data.store, req.key, req, base))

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

        self._launch(req)

        return True

    def _start(self):

        req = self._selected()

        if req is None or self.run is not None:
            return

        self._launch(req)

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

        if total > 0:

            self.progress.setRange(0, total)

            self.progress.setValue(done)

    def _on_finished(self, record, error: str):

        self.run = None

        if error:

            self.status.setText(error)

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

        self._replaying = False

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
