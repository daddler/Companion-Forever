"""
Die Sim-Anleitung (core/sim_guide.py, gui/dialogs/sim_guide.py).

Was hier schiefgehen kann, merkt man erst beim Spieler: ein Bild, das im
Paket fehlt, eine Zahl im Text ohne Marke, ein Fenster, das bei jedem
Start wiederkommt - oder nie.
"""

import os
import types
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import sim_guide
from core.sim.requests import SimRequest

ROOT = Path(__file__).resolve().parent.parent


def _manager(sheets=()):

    config = types.SimpleNamespace(data={}, saved=0)

    def save():
        config.saved += 1

    config.save = save

    return types.SimpleNamespace(
        config=config,
        state=types.SimpleNamespace(wow_path="/wow", addon_path=None),
        characters=types.SimpleNamespace(own_characters=lambda: list(sheets)),
    )


@pytest.fixture
def app():

    from PySide6.QtWidgets import QApplication

    from core.config import Config
    from gui.theme.theme_manager import init_theme

    application = QApplication.instance() or QApplication([])

    init_theme(Config()).apply_stylesheet()

    return application


def test_every_picture_is_there_and_shipped():

    for step in sim_guide.STEPS:
        if step.image:
            assert (ROOT / "resources" / "simguide" / f"{step.image}.png").is_file(), step.key

    assert "resources/simguide" in (ROOT / "WeintCompanion.spec").read_text(encoding="utf-8")


def test_marks_count_up_and_only_beside_a_picture():

    for step in sim_guide.STEPS:

        marks = [row.mark for row in step.rows if row.mark]

        assert marks == list(range(1, len(marks) + 1)), step.key

        assert not marks or step.image, step.key


def test_bags_have_their_own_step_and_start_at_the_bank():

    from gui.widgets import gear_view

    step = next(step for step in sim_guide.STEPS if step.key == "taschen")

    assert step.image and "Bank" in step.rows[0].text

    # Knopf und Anleitung nennen dasselbe; wer sie kennt, bekommt sie nicht noch einmal.
    assert "Auswahl simmen" in step.rows[2].text
    assert "Auswahl simmen" in Path(gear_view.__file__).read_text(encoding="utf-8")

    assert sim_guide.EDITION == 1


def test_pending_needs_a_certain_level_60():

    config = types.SimpleNamespace(data={})

    unknown = types.SimpleNamespace(characters=[SimRequest(key="A-R")])

    assert not sim_guide.at_level(unknown, [{"name": "B", "level": 59}, {"name": "C"}, {"name": "D", "level": 0}])

    # Wer im Spiel noch nie etwas vom Sim gehört hat, steht nur bei den Charakteren.
    names = sim_guide.at_level(unknown, [{"name": "Neu", "realm": "R", "level": 60}])

    assert names == ["Neu"] and sim_guide.pending(config, names)

    config.data[sim_guide.EDITION_KEY] = sim_guide.EDITION

    assert not sim_guide.pending(config, names)


def test_checks_keep_unknown_apart_from_missing():

    from core.sim.service import SimOverview

    rows = {c.label: c for c in sim_guide.checks("", SimOverview())}

    assert rows["Spielordner"].state is False
    assert rows["Stufe 60"].state is None
    assert rows["Gerechnet"].state is False

    keys = {step.key for step in sim_guide.STEPS}

    assert all(check.step in keys for check in rows.values())


def test_checks_follow_the_character_through():

    from core.sim.service import SimOverview

    req = SimRequest(key="A-R", enabled=True, version=1, updated=1_790_000_000, level=60, class_token="HUNTER",
                     gear={"1": "item:1"}, talents={"x": 1}, fingerprint="neu")

    if req.problems():
        pytest.skip(f"Anfrage der Vorlage unvollständig: {req.problems()}")

    def state(store):
        return {c.label: c.state for c in sim_guide.checks("/wow", SimOverview([req], store, runs={}))}

    assert state({})["Bereitgelegt"] is True and state({})["Gerechnet"] is False
    assert state({"A-R": {"fingerprint": "alt", "at": 5}})["Gerechnet"] is False
    assert state({"A-R": {"fingerprint": "neu", "at": 5}})["Gerechnet"] is True


def test_dialog_pages_through_and_later_asks_again(app):

    from gui.dialogs.sim_guide import open_sim_guide

    manager = _manager([{"name": "Neu", "level": 60}])

    went = []

    dialog = open_sim_guide(manager, auto=True, open_sim=lambda: went.append(1))

    assert manager.config.data[sim_guide.EDITION_KEY] == sim_guide.EDITION

    seen = [dialog.step.key]

    while dialog.next_button.text() != "Fertig":

        assert dialog.image.isVisible() == bool(dialog.step.image)

        dialog.next_button.click()

        seen.append(dialog.step.key)

    assert seen == [step.key for step in sim_guide.STEPS]

    assert not dialog.later_button.isVisible()

    dialog.go(sim_guide.STEPS[0].key)

    dialog.later_button.click()

    assert dialog.postponed and sim_guide.pending(manager.config, ["Neu"])

    again = open_sim_guide(manager, step="rechnen", open_sim=lambda: went.append(1))

    assert again.step.key == "rechnen" and not again.later_button.isVisible()

    again.sim_button.click()

    assert went == [1] and not sim_guide.pending(manager.config, ["Neu"])


def test_window_offers_it_once_and_never_beside_another(app, monkeypatch):

    import gui.dialogs.sim_guide as dialogs
    from gui.main_window import MainWindow

    opened = []

    monkeypatch.setattr(dialogs, "open_sim_guide", lambda *a, **k: opened.append(k) or object())

    manager = _manager([{"name": "Neu", "level": 60}])

    window = types.SimpleNamespace(
        manager=manager, _startup_popups_done=False, _sim_loader=types.SimpleNamespace(result=None),
        change_page=lambda page: None, isVisible=lambda: True, isMinimized=lambda: False)

    offer = lambda: MainWindow._offer_sim_guide(window)

    assert not offer(), "vor den Fenstern des Starts"

    window._startup_popups_done = True

    window.isVisible = lambda: False

    assert not offer(), "im Tray"

    window.isVisible = lambda: True

    assert offer() and not offer() and len(opened) == 1 and opened[0]["auto"] is True
