"""
Das Fenster der Sim-Anleitung (Texte: `core/sim_guide.py`).

Links die Seiten zum Anklicken und „Dein Stand“ (Klick führt zur Seite,
die weiterhilft), rechts Bild und kurzer Text. Von selbst einmal, sobald
ein Charakter auf Stufe 60 bekannt ist (`MainWindow._offer_sim_guide`);
danach jederzeit über die Seite *Sim* und *Einstellungen → Allgemein*.

Geöffnet wird mit `open()`, nicht mit `exec()`: das Fenster geht aus
einem Zeitgeber auf, und eine eigene Ereignisschleife dort würde ihn
festhalten.
"""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core import sim_guide
from core.resources import Resources

from gui.dialogs.whats_new_dialog import _render_emphasis
from gui.theme import tokens
from gui.theme.fonts import font
from gui.theme.theme_manager import theme
from gui.widgets.eyebrow import eyebrow_label
from gui.widgets.hero_banner import HeroButton

NAV_WIDTH = 216

IMAGE_WIDTH = 620

# Seiten, von denen aus der Weg auf die Seite *Sim* naheliegt.
SIM_STEPS = ("rechnen", "ergebnis", "gewichte")


def image_path(name: str) -> str:

    return Resources.path(f"resources/simguide/{name}.png")


def _label(text: str, colour: str, token: str = "ui", strong: bool = False) -> QLabel:

    label = QLabel(text)

    face = font(token)

    if strong:
        face.setWeight(QFont.Weight.DemiBold)

    label.setFont(face)

    label.setWordWrap(True)

    label.setStyleSheet(f"color:{colour};background:transparent;")

    return label


class SimGuideDialog(QDialog):

    # Bleibt unter dem Mindestmaß des Hauptfensters (960 x 640).
    WIDTH = 892

    HEIGHT = 636

    def __init__(self, manager, step: str = "", auto: bool = False, open_sim=None, parent=None):

        super().__init__(parent)

        self.manager = manager

        self._open_sim = open_sim

        self._auto = auto

        self._index = 0

        self.postponed = False

        self.setWindowTitle("So geht der Sim")

        self.setModal(True)

        self.setFixedSize(self.WIDTH, self.HEIGHT)

        self.setAttribute(Qt.WA_StyledBackground, True)

        self.setAttribute(Qt.WA_DeleteOnClose, True)

        self.setStyleSheet(f"QDialog{{background:{tokens.SURFACE['card']};}}")

        root = QHBoxLayout(self)

        root.setContentsMargins(0, 0, 0, 0)

        root.setSpacing(0)

        root.addWidget(self._build_nav())

        root.addLayout(self._build_content(), 1)

        from gui.pages.sim import _loader

        self._loader = _loader(manager)

        # Wer die Anleitung offen lässt und im Spiel bereitlegt, sieht den Haken kommen.
        self._loader.changed.connect(self._refresh_checks)

        self._refresh_checks()

        self.go(step or sim_guide.STEPS[0].key)

    # --------------------------------------------------
    # Aufbau
    # --------------------------------------------------

    def _build_nav(self) -> QWidget:

        nav = QFrame()

        nav.setObjectName("simGuideNav")

        nav.setFixedWidth(NAV_WIDTH)

        nav.setStyleSheet(f"QFrame#simGuideNav{{background:{tokens.SURFACE['sunken']};}}")

        column = QVBoxLayout(nav)

        column.setContentsMargins(0, 24, 0, 20)

        column.setSpacing(2)

        head = QVBoxLayout()

        head.setContentsMargins(20, 0, 16, 12)

        head.setSpacing(4)

        head.addWidget(eyebrow_label("ANLEITUNG"))

        head.addWidget(_label("So geht der Sim", tokens.TEXT["primary"], "card"))

        column.addLayout(head)

        self.nav_buttons: list[QPushButton] = []

        for step in sim_guide.STEPS:

            button = QPushButton(step.nav)

            button.setCheckable(True)

            button.setAutoDefault(False)

            button.setFont(font("ui"))

            button.setCursor(Qt.PointingHandCursor)

            button.setFixedHeight(34)

            button.setStyleSheet(f"""
            QPushButton{{
                text-align:left; padding:0 14px 0 17px; border:none; min-height:34px;
                border-left:3px solid transparent; border-radius:0px;
                background:transparent; color:{tokens.TEXT['secondary']};
            }}
            QPushButton:hover{{ background:{tokens.SURFACE['card']}; }}
            QPushButton:checked{{
                background:{tokens.SURFACE['raised']}; color:{tokens.TEXT['primary']};
                border-left:3px solid {theme().accent_base()};
            }}
            """)

            button.clicked.connect(partial(self.go, step.key))

            self.nav_buttons.append(button)

            column.addWidget(button)

        column.addStretch(1)

        status = QVBoxLayout()

        status.setContentsMargins(20, 0, 12, 0)

        status.setSpacing(2)

        status.addWidget(eyebrow_label("DEIN STAND"))

        status.addSpacing(4)

        self.check_rows = []

        for _ in range(4):

            row = QPushButton()

            row.setObjectName("simGuideCheck")

            row.setAutoDefault(False)

            row.setCursor(Qt.PointingHandCursor)

            row.setFixedHeight(24)

            row.setStyleSheet("QPushButton#simGuideCheck{border:none;background:transparent;padding:0;min-height:24px;}")

            line = QHBoxLayout(row)

            line.setContentsMargins(0, 0, 4, 0)

            line.setSpacing(8)

            dot = QLabel()

            dot.setFixedSize(8, 8)

            name = _label("", tokens.TEXT["primary"], "small")

            name.setWordWrap(False)

            value = _label("", tokens.TEXT["muted"], "small")

            value.setWordWrap(False)

            for widget in (dot, name, value):
                widget.setAttribute(Qt.WA_TransparentForMouseEvents, True)

            line.addWidget(dot)

            line.addWidget(name)

            line.addStretch(1)

            line.addWidget(value)

            row.clicked.connect(partial(self._go_check, len(self.check_rows)))

            self.check_rows.append((row, dot, name, value))

            status.addWidget(row)

        column.addLayout(status)

        return nav

    def _build_content(self) -> QVBoxLayout:

        column = QVBoxLayout()

        column.setContentsMargins(28, 24, 28, 18)

        column.setSpacing(14)

        self.image = QLabel()

        self.image.setFixedSize(IMAGE_WIDTH, IMAGE_WIDTH // 2)

        self.image.setStyleSheet(f"border:1px solid {tokens.BORDER['base']};")

        column.addWidget(self.image)

        self.title = _label("", tokens.TEXT["primary"], "displayCard")

        column.addWidget(self.title)

        #
        # Der Text scrollt, falls er bei großer Schrift nicht passt -
        # abgeschnitten wäre er unlesbar.
        #

        self.scroll = QScrollArea()

        self.scroll.setWidgetResizable(True)

        self.scroll.setFrameShape(QFrame.NoFrame)

        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")

        column.addWidget(self.scroll, 1)

        footer = QHBoxLayout()

        footer.setSpacing(8)

        self.sim_button = HeroButton("Zur Seite Sim", primary=False)

        self.sim_button.clicked.connect(self._to_sim)

        self.progress = _label("", tokens.TEXT["muted"], "small")

        self.progress.setWordWrap(False)

        self.later_button = HeroButton("Später", primary=False)

        self.later_button.setToolTip("Beim nächsten Start noch einmal zeigen.")

        self.later_button.clicked.connect(self._later)

        self.back_button = HeroButton("Zurück", primary=False)

        self.back_button.clicked.connect(self._back)

        self.next_button = HeroButton("Weiter", primary=True)

        self.next_button.clicked.connect(self._next)

        footer.addWidget(self.sim_button)

        footer.addStretch(1)

        for widget in (self.progress, self.later_button, self.back_button, self.next_button):
            footer.addWidget(widget)

        column.addLayout(footer)

        return column

    def _rows(self, step) -> QWidget:

        body = QWidget()

        body.setStyleSheet("background:transparent;")

        grid = QGridLayout(body)

        grid.setContentsMargins(0, 0, 8, 0)

        grid.setHorizontalSpacing(10)

        grid.setVerticalSpacing(6)

        grid.setColumnStretch(1, 1)

        line = 0

        for row in step.rows:

            if row.question:

                if line:
                    grid.setRowMinimumHeight(line, 6)
                    line += 1

                grid.addWidget(_label(row.question, tokens.TEXT["primary"], strong=True), line, 0, 1, 2)

                line += 1

            text = _label(_render_emphasis(sim_guide.text_of(row)),
                          tokens.TEXT["muted" if row.question else "secondary"])

            text.setTextFormat(Qt.RichText)

            if row.mark:

                grid.addWidget(_label(str(row.mark), theme().accent_base(), strong=True), line, 0, Qt.AlignTop)

                grid.addWidget(text, line, 1)

            else:

                grid.addWidget(text, line, 0, 1, 2)

            line += 1

        grid.setRowStretch(line, 1)

        return body

    # --------------------------------------------------
    # Blättern
    # --------------------------------------------------

    @property
    def step(self):

        return sim_guide.STEPS[self._index]

    def go(self, key: str, _checked: bool = False):

        for index, step in enumerate(sim_guide.STEPS):

            if step.key == key:
                self._index = index

        step = self.step

        for index, button in enumerate(self.nav_buttons):
            button.setChecked(index == self._index)

        pixmap = QPixmap(image_path(step.image)) if step.image else QPixmap()

        self.image.setVisible(not pixmap.isNull())

        if not pixmap.isNull():

            ratio = self.devicePixelRatioF()

            pixmap = pixmap.scaled(int((IMAGE_WIDTH - 2) * ratio), int((IMAGE_WIDTH // 2 - 2) * ratio),
                                   Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

            pixmap.setDevicePixelRatio(ratio)

            self.image.setPixmap(pixmap)

        self.title.setText(step.title)

        self.scroll.setWidget(self._rows(step))

        self.scroll.verticalScrollBar().setValue(0)

        last = self._index == len(sim_guide.STEPS) - 1

        self.sim_button.setVisible(self._open_sim is not None and step.key in SIM_STEPS)

        self.later_button.setVisible(self._auto and self._index == 0)

        self.back_button.setVisible(self._index > 0)

        self.progress.setText(f"{self._index + 1} / {len(sim_guide.STEPS)}" if self._index else "")

        self.next_button.setText("Fertig" if last else "Weiter")

    def _back(self):

        if self._index:
            self.go(sim_guide.STEPS[self._index - 1].key)

    def _next(self):

        if self._index + 1 >= len(sim_guide.STEPS):
            self.accept()
        else:
            self.go(sim_guide.STEPS[self._index + 1].key)

    def _to_sim(self):

        target = self._open_sim

        self.accept()

        if target is not None:
            target()

    def _later(self):
        """Nicht gesehen: beim nächsten Start wieder."""

        self.postponed = True

        _remember(self.manager, 0)

        self.reject()

    # --------------------------------------------------
    # Dein Stand
    # --------------------------------------------------

    def _refresh_checks(self, *_):

        state = getattr(self.manager, "state", None)

        self.checks = sim_guide.checks(getattr(state, "wow_path", None), self._loader.result,
                                       sim_guide.sheets_of(self.manager))

        colours = {True: tokens.STATE_TEXT["ok"], False: tokens.STATE_TEXT["warn"], None: tokens.TEXT["faint"]}

        for check, (_row, dot, name, value) in zip(self.checks, self.check_rows):

            dot.setStyleSheet(f"background:{colours[check.state]};border-radius:4px;")

            name.setText(check.label)

            value.setText(check.text)

    def _go_check(self, index: int, _checked: bool = False):

        if index < len(self.checks):
            self.go(self.checks[index].step)


def _remember(manager, edition: int):

    config = manager.config

    config.data[sim_guide.EDITION_KEY] = edition

    try:
        config.save()

    except Exception as exc:  # gezeigt wird trotzdem; schlimmstenfalls einmal mehr
        logger = getattr(manager, "logger", None)
        if logger is not None:
            logger.warning(f"Sim-Anleitung nicht gemerkt: {exc}")


def open_sim_guide(manager, parent=None, step: str = "", auto: bool = False, open_sim=None) -> SimGuideDialog:

    dialog = SimGuideDialog(manager, step=step, auto=auto, open_sim=open_sim, parent=parent)

    _remember(manager, sim_guide.EDITION)

    dialog.open()

    return dialog
