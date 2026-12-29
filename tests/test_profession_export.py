"""Berufe als Tabelle (1.11.0) und die Ergänzungen des Bestands."""

import csv
import io
from datetime import datetime

from core import profession_export as export
from core.professions import load_catalog, parse_professions

BASE = '''
P.PROFS = {
    { key = "alchemy", spell = 2259, line = 171, cat = 1, name = "Alchemie" },
    { key = "herbalism", spell = 2366, line = 182, cat = 2, name = "Kräuterkunde" },
    { key = "cooking", spell = 2550, line = 185, cat = 3, name = "Kochkunst" },
}

P.RAW = {
    ["alchemy"] = [[
2332 2456 40 70 90 110 s t - -|785:2,2447:1|Minor Rejuvenation Potion
9000001 - 50 75 100 125 n t - -|9000002:3,9000003:1|Made "Up"; Potion
]],
    ["cooking"] = [[
2538 2679 1 45 65 85 s t - -|2672:1|Charred Wolf Meat
]],
}

P.NAMES = {
    [9000002] = "Up \\\\"Herb\\\\"",
    [9000003] = "unnamed Item",
}
'''.replace('\\\\"', '\\"')

EXTRA = '''
P.SU_RAW = {
    ["alchemy"] = [[
9000004 9000005 - 300 320 340 s - - -|785:1|Extra Potion
]],
}

P.SU_THRESH = {
    [2332] = "- 71 91 111",
}
'''

FIXES = '''
P.NF_FIX = {
    [2332] = { t = 1, l = 41 },
    [9000004] = { lf = 285 },
}
'''

LAST = '''
P.OFA_FIX = {
    [9000001] = "- 80 100 120",
}

P.OFA_REAG = {
    [9000004] = "785:4,2447:2",
}
'''


def _addon(tmp_path):

    (tmp_path / "data").mkdir()

    for name, text in (("", BASE), ("_su", EXTRA), ("_nf", FIXES), ("_ofa", LAST)):
        (tmp_path / "data" / f"professions{name}.lua").write_text(text, encoding="utf-8")

    return load_catalog(tmp_path)


SAVED = {"professions": {
    "Anna-Realm": {
        "known": {2332: True, 9000001: True, 9000004: True},
        "scanned": {"alchemy": 1766000000},
        "skills": {
            "alchemy": {"rank": 300, "max": 300},
            "herbalism": {"rank": 12, "max": 75},
            "cooking": {"rank": 1, "max": 75},
        },
        "names": {2332: "Schwacher Verjüngungstrank"},
    },
    "Bert-Realm": {"known": {2538: True}, "scanned": {"cooking": 1}},
}}


def _read(raw: bytes) -> list[dict]:

    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";"))


def test_catalog_applies_the_additions_in_the_addons_order(tmp_path):

    recipes = _addon(tmp_path)["alchemy"].recipes

    first, made, extra = recipes[2332], recipes[9000001], recipes[9000004]

    assert (first.learn, first.yellow, first.green, first.grey) == (41, 71, 91, 111)

    assert (made.learn, made.yellow) == (50, 80)

    assert extra.learn == 285

    assert [(i, n) for i, n, _ in extra.reagents] == [(785, 4), (2447, 2)]


def test_every_known_recipe_gets_a_row(tmp_path):

    data = parse_professions(SAVED, _addon(tmp_path))

    raw = export.to_csv(export.rows(data, data.characters[:1]))

    assert raw.startswith(b"\xef\xbb\xbfCharakter;Realm;Beruf")

    table = _read(raw)

    alchemy = [r for r in table if r["Beruf"] == "Alchemie"]

    assert {r["Zauber-ID"] for r in alchemy} == {"2332", "9000001", "9000004"}

    row = next(r for r in alchemy if r["Zauber-ID"] == "2332")

    assert (row["Charakter"], row["Realm"], row["Fertigkeit"]) == ("Anna", "Realm", "300")

    assert row["Rezept"] == "Schwacher Verjüngungstrank"

    assert row["Rezept (englisch)"] == "Minor Rejuvenation Potion"

    # Sonderzeichen überstehen den Weg, Unbekanntes bleibt eine Nummer.
    row = next(r for r in alchemy if r["Zauber-ID"] == "9000001")

    assert row["Rezept"] == 'Made "Up"; Potion'

    assert row["Materialien"] == '3× Up "Herb", 1× Gegenstand 9000003'

    assert row["Gegenstands-ID"] == ""


def test_unknown_stays_empty_and_says_why(tmp_path):

    data = parse_professions(SAVED, _addon(tmp_path))

    table = _read(export.to_csv(export.rows(data, data.characters)))

    herbs = next(r for r in table if r["Beruf"] == "Kräuterkunde")

    assert (herbs["Fertigkeit"], herbs["Rezept"], herbs["Hinweis"]) == ("12", "", export.NOTE_NONE)

    closed = next(r for r in table if r["Charakter"] == "Anna" and r["Beruf"] == "Kochkunst")

    assert closed["Hinweis"] == export.NOTE_CLOSED

    bert = next(r for r in table if r["Charakter"] == "Bert")

    assert (bert["Fertigkeit"], bert["Hinweis"]) == ("", export.NOTE_RANK)


def test_file_name_and_locked_file(tmp_path, monkeypatch):

    data = parse_professions(SAVED, _addon(tmp_path))

    day = datetime(2026, 12, 29)

    assert export.file_name(data.characters[:1], day) == "Berufe Anna 2026-12-29.csv"

    assert export.file_name(data.characters, day) == "Berufe alle Charaktere 2026-12-29.csv"

    target = tmp_path / "x.csv"

    assert export.save(target, data, data.characters[:1]) == (5, "")

    def locked(*_args):
        raise PermissionError(13, "gesperrt")

    monkeypatch.setattr("pathlib.Path.write_bytes", locked)

    count, error = export.save(target, data, data.characters)

    assert count == 0 and "Excel" in error


def test_page_saves_the_chosen_character(tmp_path, monkeypatch):

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")

    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication, QFileDialog

    app = QApplication.instance() or QApplication([])

    from gui.pages.professions import ProfessionsPage

    page = ProfessionsPage(SimpleNamespace(state=SimpleNamespace(wow_path=str(tmp_path), addon_path=None)))

    page._on_loaded(parse_professions(SAVED, _addon(tmp_path)))

    page._fill_export_menu()

    actions = [a for a in page.export_menu.actions() if not a.isSeparator()]

    assert [a.text() for a in actions] == ["Anna-Realm", "Bert-Realm", "Alle Charaktere"]

    # Ohne Endung gewählt: .csv kommt dazu.
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *_a: (str(tmp_path / "anna"), "")))

    actions[0].trigger()

    assert {r["Charakter"] for r in _read((tmp_path / "anna.csv").read_bytes())} == {"Anna"}

    assert "anna.csv" in page.export_note.text()

    # Ohne Bestand des Addons keine Tabelle, die "keine Rezepte" behauptet.
    page._on_loaded(parse_professions(SAVED, {}))

    assert page.export_button.isEnabled() is False

    page.deleteLater()

    app.processEvents()
