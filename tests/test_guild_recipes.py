"""Rezeptbücher der Gilde: Bestand, Datei fürs Addon, Abruf, Reiter."""

import time
import types

import httpx
import pytest

from core import guild_recipes as gr


NOW = int(time.time())


def member(name="Laramos Runenstein", spells=(7418, 7420), rank=300):
    return {"name": name, "level": 60, "class": "PRIEST", "at": NOW - 3600,
            "professions": {"enchanting": {"rank": rank, "max": 300, "recipes": list(spells)}}}


def answer(*members, stamp=5):
    return {"status": "ok", "guild": "Bis einer weint", "stamp": stamp, "updated_at": NOW,
            "members": list(members) or [member()],
            "names": {"7418": "Armschiene - Schwache Gesundheit", "7420": "Brust - Gesundheit"}}


@pytest.fixture
def sync(tmp_path, monkeypatch):

    addon = tmp_path / "WeintCodex"
    (addon / "data").mkdir(parents=True)
    (addon / "data" / gr.FILE_NAME).write_text("-- leer\n", encoding="utf-8")

    log = types.SimpleNamespace(info=lambda *_: None, warning=lambda *_: None, error=lambda *_: None)
    manager = types.SimpleNamespace(state=types.SimpleNamespace(addon_path=addon), logger=log)
    out = gr.GuildRecipeSync(manager, path=tmp_path / "store.json")
    out.account_store = types.SimpleNamespace(
        load=lambda: {"companion_token": "t"}, note_auth_rejected=lambda: out.calls.append("401"))
    out.calls = []
    out.addon_file = addon / "data" / gr.FILE_NAME
    manager.guild_recipe_sync = out

    def respond(status, body):
        def get(url, params=None, headers=None, timeout=None):
            out.calls.append((url.rsplit("/", 1)[-1], params))
            if isinstance(body, Exception):
                raise body
            return httpx.Response(status, json=body)
        monkeypatch.setattr(gr.httpx, "get", get)

    out.respond = respond
    return out


def test_unknown_rank_is_not_zero_and_unknown_professions_are_dropped():

    row = member(rank=None)
    row["professions"]["archaeology"] = {"rank": 1, "recipes": [1]}
    person = gr.parse_person(row, True)

    assert [b.key for b in person.books] == ["enchanting"]
    assert person.books[0].rank is None and person.books[0].rank_text == "unbekannt"
    assert '{"enchanting",nil,300,"7418 7420"}' in gr.render(gr.GuildRecipes(people=(person,)))


def test_guild_reaches_the_addon_folder_and_survives_an_addon_update(sync):

    sync.respond(200, answer())
    assert sync.process() is True

    text = sync.addon_file.read_text(encoding="utf-8")
    assert 'n="Laramos Runenstein",l=60,c="PRIEST"' in text and "g=true" in text

    sync.addon_file.write_text("-- leer\n", encoding="utf-8")     # Addon-Update
    assert sync.process() is False                                # kein neuer Abruf …
    assert sync.addon_file.read_text(encoding="utf-8") == text    # … aber die Datei ist wieder da
    assert len(sync.calls) == 1


def test_an_old_addon_gets_no_file(sync):

    sync.addon_file.unlink()
    sync.respond(200, answer())
    sync.process()
    assert not sync.addon_file.exists()


def test_unchanged_keeps_the_data_and_an_old_bot_is_silent(sync):

    sync.respond(200, answer())
    sync.process()
    sync._next_fetch = 0
    sync.respond(200, {"status": "unchanged", "stamp": 5, "updated_at": NOW + 5})
    assert sync.process() is True
    assert sync.calls[-1] == ("guild-recipes", {"stamp": 5})
    assert sync.data.updated_at == NOW + 5 and len(sync.data.people) == 1

    for status, body in ((404, {}), (200, {"status": "idle"}), (500, {}), (200, httpx.ConnectError("weg"))):
        sync._next_fetch = 0
        sync.respond(status, body)
        assert sync.process() is False
        assert len(sync.data.people) == 1

    sync._next_fetch = 0
    sync.respond(401, {})
    sync.process()
    assert sync.calls[-1] == "401"


def test_lookup_remembers_the_book(sync):

    sync.respond(200, {"status": "ok", "member": member("Fremder Held"), "names": {"7418": "Armschiene"}})
    assert sync.lookup("  fremder  held ") == ("ok", "Fremder Held")
    assert sync.calls[-1] == ("recipe-book", {"name": "fremder held"})
    assert "g=false" in sync.addon_file.read_text(encoding="utf-8")

    again = gr.GuildRecipeSync(sync.manager, path=sync.path())
    assert [p.name for p in again.data.people] == ["Fremder Held"]

    count = len(sync.calls)
    assert sync.lookup("Laramos")[0] == "error" and len(sync.calls) == count
    sync.respond(200, {"status": "not_found"})
    assert "kennt „Gibt Esnicht“ nicht" in sync.lookup("Gibt Esnicht")[1]
    sync.respond(429, {})
    assert "Minute" in sync.lookup("Gibt Esnicht")[1]


def test_nothing_older_than_thirty_days(sync):

    old = NOW - 31 * 86400
    store = {"guild": {**answer(), "updated_at": old},
             "books": {"x": {"member": member("Alt Buch"), "fetched_at": old}}}
    assert gr.build(store).people == ()


def test_find_by_player_and_by_recipe():

    data = gr.build({"guild": answer(member(), member("Swampl\u00f6rd Atrocitus", (7420,)))})

    assert [(p.name, h) for p, h in data.find("lara")] == [("Laramos Runenstein", None)]
    assert [(p.name, h) for p, h in data.find("brust")] == [
        ("Laramos Runenstein", {7420}), ("Swampl\u00f6rd Atrocitus", {7420})]
    assert len(data.find("")) == 2 and data.find("gibtsnicht") == []


def test_page_shows_the_book(sync, monkeypatch):

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from gui.theme.theme_manager import init_theme

    try:
        init_theme(types.SimpleNamespace(data={}, save=lambda: None))
    except Exception:
        pass

    from gui.pages.professions import muted_label, style_tree
    from gui.pages.recipe_books import RecipeBooksTab

    tab = RecipeBooksTab(sync.manager, style_tree, muted_label)
    assert tab.people.topLevelItemCount() == 0 and "nachschlagen" in tab.note.text()

    sync.respond(200, answer(member(), member("Swampl\u00f6rd Atrocitus", (7420,))))
    sync.process()
    tab.refresh()
    assert tab.people.topLevelItemCount() == 2

    first = tab.people.topLevelItem(0)
    tab.refresh()                                  # unverändert: nichts neu gezeichnet
    assert tab.people.topLevelItem(0) is first

    tab.search.setText("laramos")
    assert "Verzauberkunst 300 / 300" in tab.book_title.text()
    assert [tab.recipes.topLevelItem(i).text(0) for i in range(2)] == [
        "Armschiene - Schwache Gesundheit", "Brust - Gesundheit"]
    tab.search.setText("schwache gesundheit")
    assert tab.recipes.topLevelItemCount() == 1 and "2 insgesamt" in tab.book_note.text()

    sync.respond(200, {"status": "ok", "member": member("Fremder Held"), "names": {}})
    sync.lookup("Fremder Held")
    tab._on_looked_up("ok", "Fremder Held")
    assert tab.search.text() == "Fremder Held" and "Fremder Held" in tab.book_title.text()
    tab._on_looked_up("error", "Der Bot ist gerade nicht erreichbar.")
    assert tab.note.text() == "Der Bot ist gerade nicht erreichbar."
    assert app is not None
