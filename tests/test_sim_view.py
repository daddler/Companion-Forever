"""
Fähigkeiten, Ablauf, Namen, Symbole und Foto der Sim-Seite (1.8.0).

Die Zeilen des Protokolls sind im Wortlaut von wowsims/forever v1.0.74.
"""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.sim import casts, icons, names, portrait  # noqa: E402
from core.sim.pb import api_pb2  # noqa: E402


LOG = """[0.00] [Target 1] Aura gained: {SpellID: 14325, Tag: -1}
[0.00] [ (#1)] Aura gained: {SpellID: 11767, Tag: -1}
[-1.50] [ (#1)] Casting {SpellID: 14325} (Cost = 15.0, Cast Time = 0s, GCD = 1.5s, Effective Time = 1.5s)
[1.00] [ (#1)] Casting {SpellID: 20904} (Cost = 310.0, Cast Time = 1.5s, GCD = 1.5s, Effective Time = 1.5s)
[1.00] [ (#1)] Spent 310.000 mana from {SpellID: 20904} (3000.0 --> 2690.0) of 4000.0 total.
[2.90] [ (#1)] [Target 1] {SpellID: 20904} Crit for 1200.000 damage. (Threat: 1200.000)
[3.00] [ (#1)] Aura gained: {SpellID: 3045}
[4.00] [ (#1)] [Target 1] {OtherID: 4} Hit for 300.000 damage. (Threat: 300.000)
[5.00] [ (#1)] [Target 1] {SpellID: 20904} Miss (Threat: 0.000)
[6.00] [ (#1)] [ (#1)] {ItemID: 12662} Hit for 900.000 damage. (Threat: 0.000)
[7.00] [ (#1) - Bat] [Target 1] {OtherID: 3} Hit for 50.000 damage. (Threat: 50.000)
[8.00] [ (#1)] Aura faded: {SpellID: 3045}
[9.00] [Andere (#2)] [Target 1] {SpellID: 20904} Hit for 5000.000 damage. (Threat: 0.000)
"""


def _result(log=LOG):
    result = api_pb2.RaidSimResult()
    result.iterations_done = 10
    result.avg_iteration_duration = 100
    result.first_iteration_duration = 10
    result.logs = log
    me = result.raid_metrics.parties.add().players.add()
    me.unit_index = 0

    def action(spell=0, item=0, other=0, unit=1, **values):
        a = me.actions.add()
        # Die Nummer ist ein "oneof": nur eine setzen.
        name, number = ("spell_id", spell) if spell else ("item_id", item) if item else ("other_id", other)
        setattr(a.id, name, number)
        t = a.targets.add()
        t.unit_index = unit
        for k, v in values.items():
            setattr(t, k, v)

    action(spell=20904, casts=100, hits=60, crits=20, misses=20, damage=100000)
    action(other=4, casts=400, hits=400, damage=50000)
    action(item=12662, unit=0, casts=10, hits=10, damage=9000)          # Dämonische Rune: Schaden an sich selbst
    action(spell=14325, casts=10)
    aura = me.auras.add()
    aura.id.spell_id, aura.uptime_seconds_avg, aura.procs_avg = 3045, 15, 1
    always = me.auras.add()
    always.id.spell_id, always.uptime_seconds_avg = 13165, 100
    return result


def test_summary_is_per_fight_and_leaves_unknown_out():

    data = casts.summary_of(_result())
    rows = {r["k"]: r for r in data["units"][0]["rows"]}

    aimed = rows["s20904"]
    assert aimed["casts"] == 10 and aimed["dps"] == 100 and aimed["avg"] == 1250
    assert aimed["crit"] == 25.0 and aimed["avoided"] == 2
    assert "dps" not in rows["i12662"], "Schaden an sich selbst ist kein Schaden am Ziel"
    assert "crit" not in rows["s14325"], "ohne Treffer kein Krit von 0 %"
    assert data["units"][0]["dps"] == 150
    assert [a["k"] for a in data["auras"]] == ["s3045"], "immer aktive Buffs sind kein Verlauf"
    assert casts.summary_of(api_pb2.RaidSimResult()) == {}


def test_rows_with_the_same_name_become_one():

    rows = [{"k": "s1", "casts": 5}, {"k": "s2", "dps": 40.0, "ticks": 20, "avg": 100, "crit": 0.0}]
    merged = casts.merge_named(rows, lambda key: "Weihe")

    assert len(merged) == 1
    assert merged[0]["casts"] == 5 and merged[0]["dps"] == 40 and merged[0]["avg"] == 100


def test_timeline_reads_one_fight():

    data = casts.timeline_of(_result())

    assert data["units"] == ["", "Bat"] and data["end"] == 10
    assert data["casts"] == [[-1.5, 0.0, 1.5, 0, "s14325"], [1.0, 1.5, 1.5, 0, "s20904"]]
    assert [h[:5] for h in data["hits"]] == [
        [2.9, 1200, casts.CRIT, 0, "s20904"], [4.0, 300, casts.HIT, 0, "shoot"],
        [5.0, 0, casts.AVOID, 0, "s20904"], [7.0, 50, casts.HIT, 1, "main"],
    ], "nur dieser Spieler, ohne Schaden an sich selbst"
    assert data["auras"] == [["s3045", "du", [[3.0, 8.0]]]], "Buffs von außen (Tag -1) fehlen"
    assert data["pool"]["name"] == "mana" and data["pool"]["max"] == 4000

    assert casts.timeline_of(_result("")) == {}, "ohne Protokoll kein erfundener Kampf"


HEAL_LOG = """[0.00] [ (#1)] Casting {SpellID: 10928} (Cost = 283.650, Cast Time = 0s, GCD = 1.5s, Effective Time = 1.5s) APL: priority 4
[0.00] [Target Dummy 1 (#2)] Aura gained: {SpellID: 10928}
[1.00] [Target Dummy 2 (#3)] Aura gained: {SpellID: 10928}
[3.00] [ (#1)] [Target Dummy 1 (#2)] {SpellID: 10928} tick Hit for 170.000 healing. (Threat: 85.000)
[4.00] [Target Dummy 1 (#2)] Aura faded: {SpellID: 10928}
[5.00] [ (#1)] [Target Dummy 2 (#3)] {SpellID: 10928} tick Crit for 330.000 healing. (Threat: 85.000)
[7.00] [Target Dummy 2 (#3)] Aura faded: {SpellID: 10928}
"""


def _heal_result():

    result = _result(HEAL_LOG)
    me = result.raid_metrics.parties[0].players[0]
    del me.actions[:]
    a = me.actions.add()
    a.id.spell_id = 10928
    t = a.targets.add()
    t.unit_index, t.casts, t.ticks, t.crit_ticks, t.healing = 1, 10, 30, 10, 20000
    return result


def test_healers_are_measured_by_their_healing():

    row = casts.summary_of(_heal_result())["units"][0]["rows"][0]
    assert row["hps"] == 20 and row["avg"] == 500 and row["crit"] == 25.0 and "dps" not in row

    data = casts.timeline_of(_heal_result())
    assert casts.rate(data) == 0 and casts.rate(data, healing=True) == 50
    assert casts.lanes(data, str)["rows"][0]["damage"] == 0
    assert casts.lanes(data, str, healing=True)["rows"][0]["damage"] == 500
    assert casts.damage_curve(data, step=5, healing=True) == [(2.5, 34.0), (7.5, 66.0)]
    assert data["auras"] == [["s10928", "ziel", [[0.0, 7.0]]]], "läuft auf dem zweiten Ziel weiter"


def test_lanes_and_curve():

    data = casts.timeline_of(_result())
    lanes = casts.lanes(data, lambda key: key)

    assert [r["key"] for r in lanes["rows"]] == ["s20904", "s14325", "shoot", "main"]
    assert lanes["rows"][0]["damage"] == 1200 and lanes["rows"][0]["count"] == 1
    assert [s[3] for s in lanes["sequence"]] == ["s14325", "s20904"]
    assert lanes["auras"][0]["up"] == 50.0
    curve = casts.damage_curve(data, step=5)
    assert curve == [(2.5, 300.0), (7.5, 10.0)]


# --------------------------------------------------
# Namen und Symbole
# --------------------------------------------------

def test_names_are_german_and_never_invented():

    assert names.label("shoot") and names.label("s20904") == "Gezielter Schuss"
    assert names.label("s999999999") == "Zauber 999999999"
    assert names.label("i999999999") == "Gegenstand 999999999"
    assert names.label("i5", {5: "Aus dem Bestand"}) == "Aus dem Bestand"
    assert names.set_labels(["Beaststalker Armor (2pc)", "Beaststalker Armor (3pc)", "Beaststalker Armor (5pc)",
                             "Unbekanntes Set (2pc)"]) == [
        names.set_label("Beaststalker Armor (2pc)").replace("(2 Teile)", "(2, 3 und 5 Teile)"),
        "Unbekanntes Set (2 Teile)"]


def test_icons_are_fetched_once_and_only_by_name(tmp_path):

    import httpx

    asked = []

    def answer(request):
        asked.append(str(request.url))
        if "weg" in str(request.url):
            return httpx.Response(404)
        return httpx.Response(200, content=b"\xff\xd8\xff" + b"x" * 200)

    client = httpx.Client(transport=httpx.MockTransport(answer))

    assert icons.fetch("../geheim", client, tmp_path) is None and asked == []
    assert icons.fetch("inv_helmet_05", client, tmp_path) == tmp_path / "inv_helmet_05.jpg"
    assert icons.cached("inv_helmet_05", tmp_path) and asked == [icons.URL.format(name="inv_helmet_05")]
    assert icons.fetch("weg", client, tmp_path) is None and icons.missing("weg", tmp_path)


def test_a_network_hiccup_does_not_switch_the_icons_off(monkeypatch, tmp_path):

    import httpx

    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from gui.widgets import icon_store

    asked = []

    def broken(name, client, base=None):
        asked.append(name)
        raise httpx.ConnectError("weg")

    monkeypatch.setattr(icons, "folder", lambda: tmp_path)
    monkeypatch.setattr(icons, "fetch", broken)
    store = icon_store.IconStore()

    def settle():
        thread = store._thread
        if thread is not None:
            thread.join(5)
        app.processEvents()

    assert store.pixmap("inv_helmet_05") is None
    settle()
    assert store.pixmap("inv_helmet_05") is None and asked == ["inv_helmet_05"], "in der Pause fragt niemand"
    store._pause_until = 0.0
    store.pixmap("inv_helmet_05")
    settle()
    assert asked == ["inv_helmet_05"] * 2, "danach wird wieder gefragt"


# --------------------------------------------------
# Foto
# --------------------------------------------------

def _shots(folder, first, second, shift=0, white=255, black=0, glow=False, stage=True, off=0, down=0):
    from PIL import Image, ImageDraw

    folder.mkdir(parents=True, exist_ok=True)
    for shade, at, move in ((black, first, 0), (white, second, shift)):
        image = Image.new("RGB", (800, 600), (40, 60, 90))                 # das Spiel drumherum
        draw = ImageDraw.Draw(image)
        if not stage:
            image.save(folder / time.strftime("WoWScrnShot_%m%d%y_%H%M%S.png", time.localtime(at)))
            continue
        draw.rectangle((200 + off, 60 + down, 599 + off, 539 + down), fill=(shade,) * 3)  # die Bühne
        move += off
        if glow:                                                           # leuchtende Waffe: Licht kommt dazu
            draw.rectangle((230, 100, 339, 399), fill=tuple(min(255, shade + v) for v in (200, 110, 25)))
        draw.rectangle((340 + move, 120, 459 + move, 519), fill=(180, 90, 30))
        # halb durchsichtig: 50 % Rot über dem Hintergrund
        mixed = (100 + shade // 2, shade // 2, shade // 2)
        draw.rectangle((460 + move, 200, 499 + move, 399), fill=mixed)
        image.save(folder / time.strftime("WoWScrnShot_%m%d%y_%H%M%S.png", time.localtime(at)))


PHOTO = {"v": 1, "l": 0.25, "t": 0.1, "r": 0.75, "b": 0.9}


def test_the_photo_is_cut_out_of_two_screenshots(tmp_path):

    from PIL import Image

    now = int(time.time()) - 100
    _shots(tmp_path / "Screenshots", now, now + 2)
    photo = portrait.parse(dict(PHOTO, first=now + 1, second=now + 3))

    assert portrait.update("Testa-Realm", photo, tmp_path, tmp_path) == ""
    with Image.open(portrait.stored("Testa-Realm", tmp_path)) as image:
        assert image.mode == "RGBA" and abs(image.height - 412) <= 2 and abs(image.width - 172) <= 2
        assert image.getpixel((60, 200)) == (180, 90, 30, 255)
        r, g, b, a = image.getpixel((146, 180))
        assert abs(a - 128) <= 3 and abs(r - 200) <= 4 and g <= 3 and b <= 3
        assert image.getpixel((2, 2))[3] == 0
    # Die Bildschirmfotos des Spielers bleiben unangetastet.
    assert len(list((tmp_path / "Screenshots").iterdir())) == 2


def test_an_unusable_photo_keeps_the_old_one(tmp_path):

    now = int(time.time()) - 100
    _shots(tmp_path / "Screenshots", now, now + 2)
    portrait.update("A", portrait.parse(dict(PHOTO, first=now, second=now + 2)), tmp_path, tmp_path)
    before = portrait.stored("A", tmp_path).read_bytes()

    # keine Dateien zur Zeit
    assert "/wc foto" in portrait.update("A", portrait.parse(dict(PHOTO, first=now + 50, second=now + 52)), tmp_path, tmp_path)
    # keine Fläche auf den Bildern: der Grund steht dabei, mit gemessener Helligkeit
    _shots(tmp_path / "Screenshots", now + 20, now + 22, stage=False)
    note = portrait.update("A", portrait.parse(dict(PHOTO, first=now + 20, second=now + 22)), tmp_path, tmp_path)
    assert "keine schwarze Fläche" in note and "63/63" in note and "/wc foto" in note

    assert portrait.stored("A", tmp_path).read_bytes() == before


@pytest.mark.parametrize("case, how", [
    ({"glow": True}, "aus beiden Bildern"),                         # galt bis 1.9.0 als Bewegung
    ({"black": 35, "white": 215}, "aus beiden Bildern"),            # Helligkeit im Spiel verstellt
    ({"off": 60}, "Fläche im Bild gesucht"),
    ({"down": 40}, "Fläche im Bild gesucht"),
    ({"shift": 60}, "nur aus dem Bild vor Schwarz"),
    ({"white": 90}, "nur aus dem Bild vor Schwarz"),
])
def test_a_photo_that_is_not_perfect_still_becomes_a_picture(tmp_path, caplog, case, how):

    from PIL import Image

    now = int(time.time()) - 100
    _shots(tmp_path / "Screenshots", now, now + 2, **case)

    with caplog.at_level("INFO"):
        assert portrait.update("A", portrait.parse(dict(PHOTO, first=now, second=now + 2)), tmp_path, tmp_path) == ""

    assert how in caplog.text
    with Image.open(portrait.stored("A", tmp_path)) as image:
        left = 110 if case.get("glow") else 0
        assert abs(image.height - (432 if left else 412)) <= 3
        r, g, b, a = image.getpixel((left + 60, 220))
        assert a == 255 and abs(r - 180) <= 45 and abs(g - 90) <= 45, "die Figur ist da und deckt"
        assert image.getpixel((2, 2))[3] == 0


@pytest.mark.parametrize("change", [{"first": None}, {"l": 1.4}, {"r": 0.26}, {"second": 1}, {"t": True}])
def test_a_broken_entry_is_no_photo(change):

    assert portrait.parse({**PHOTO, "first": 1000, "second": 1002, **change}) is None
    assert portrait.parse(None) is None


def test_the_request_carries_the_photo_without_a_request():

    from core.sim import requests

    parsed = requests.parse_requests({"sim": {"A-B": {"level": 60, "photo": dict(PHOTO, first=1000, second=1002)}}})

    assert parsed.characters[0].photo["first"] == 1000 and not parsed.characters[0].has_request


# --------------------------------------------------
# Seite
# --------------------------------------------------

@pytest.fixture
def page(monkeypatch):

    import types

    pytest.importorskip("PySide6")

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])

    # Mit den Schriften der App messen: die Ersatzschrift des Rechners kann
    # schmaler sein (1.12.0: lokal passte die Seite, in der App nicht).
    from gui.theme.fonts import install_fonts

    install_fonts()

    from gui.theme.theme_manager import init_theme

    try:
        init_theme(types.SimpleNamespace(data={}, save=lambda: None))
    except Exception:
        pass

    from gui.pages.sim import SimPage

    config = types.SimpleNamespace(data={icons.CONFIG_KEY: False}, save=lambda: None)      # Tests laden nichts
    made = SimPage(types.SimpleNamespace(state=types.SimpleNamespace(wow_path="/wow", addon_path=None), config=config))
    made._app = app
    return made


def _run(at, dps, se=2.0, **extra):

    return dict({"id": f"{at}-x", "at": at, "template": "T", "title": "Vorlage", "class": "HUNTER", "ref": "Agility",
                 "iterations": 1000, "ep": {"Agility": 1.0}, "se": {}, "ratios": [1.0], "fightText": "3 min",
                 "metrics": {"dps": {"avg": dps, "se": se}}, "gearRows": [], "fingerprint": "x"}, **extra)


def _show(page, runs, **request):

    from core.sim import service
    from core.sim.requests import SimRequest

    req = SimRequest(key="Testa-Realm", enabled=True, level=60, class_token="HUNTER", **request)
    page._on_loaded(service.SimOverview([req], {"Testa-Realm": runs[0]}, runs={"Testa-Realm": runs}))


def test_page_shows_abilities_and_the_example_fight(page):

    from gui.pages import sim

    result = _result()
    run = _run(2000, 150.0, abilities=casts.summary_of(result), casts=casts.timeline_of(result))
    _show(page, [run])

    assert not page.ability_card.isHidden() and page.ability_empty.isHidden()
    rows = [r for r in page.abilities.rows() if "name" in r]
    assert rows[0]["name"] == "Gezielter Schuss" and rows[0]["cells"] == ["100,0", "10,0×", "1.250", "25,0 %", "20,0 %"]
    assert rows[0]["shareText"] == "66,7 %"
    assert not page.timeline_card.isHidden()
    kinds = [b[0] for b in page.timeline.bands()]
    assert kinds[:2] == ["curve", "sequence"] and "aura" in kinds and kinds[-1] == "pool"

    page.resize(1300, 900)
    for view in range(page.views.count()):
        page.view_switch.setValue(view)
        page.grab()                       # jede Ansicht zeichnet ohne Ausnahme
    assert page.views.currentIndex() == sim.GEAR


def test_hero_says_not_measurable_below_two_standard_errors(page):

    _show(page, [_run(3000, 151.0), _run(2000, 150.0)])
    assert page.hero.change.value.text() == "+1,0" and page.hero.change.note.text() == "nicht messbar"

    _show(page, [_run(3000, 160.0), _run(2000, 150.0)])
    assert page.hero.change.value.text() == "+10,0" and page.hero.change.note.text() == ""

    # Anderer Kampf: kein Vergleich.
    _show(page, [_run(3000, 160.0), _run(2000, 150.0, fightText="1 min")])
    assert page.hero.change.isHidden()


def test_page_shows_healing_for_healers(page):

    from gui.pages import sim

    result = _heal_result()

    def run(at, hps):
        return _run(at, 0.0, ratios=[0.0, 1.0], metrics={"dps": {"avg": 0.0, "se": 0.0}, "hps": {"avg": hps, "se": 0.5}},
                    abilities=casts.summary_of(result), casts=casts.timeline_of(result))

    new, old = run(3000, 380.0), run(2000, 360.0)
    _show(page, [new, old])

    assert page.hero.main.caption.text() == "Heilung pro Sekunde" and page.hero.main.value.text() == "380,0"
    assert page.hero.change.value.text() == "+20,0"
    assert page.runs.topLevelItem(0).text(2) == "380,0", "nicht 0 Schaden"
    assert page.abilities.rows()[0]["cells"][0] == "20,0" and page.abilities.rows()[0]["cells"][2] == "500"
    assert "50,0 Heilung pro Sekunde – im Mittel sind es 380,0" in page.timeline_note.text()
    assert page.timeline.measured == "Heilung"
    assert "mehr Heilung" in sim.compare_line(new, old)


def test_page_fits_the_smallest_window(page):

    from gui.theme import tokens

    result = _result()
    _show(page, [_run(2000, 150.0, abilities=casts.summary_of(result), casts=casts.timeline_of(result))])
    room = tokens.WINDOW_MIN[0] - tokens.NAV_WIDTH_EXPANDED - 2 * 32 - 10      # 10: der senkrechte Rollbalken der App
    page.resize(tokens.WINDOW_MIN[0] - tokens.NAV_WIDTH_EXPANDED, 640)
    page.show()
    for view in (0, 1, 3, 4, 5, 6, 7, 8):          # Talente (2) brauchen mehr und rollen waagerecht
        page.view_switch.setValue(view)
        for _ in range(4):
            page._app.processEvents()
        content = page.views.parentWidget()
        assert content.minimumSizeHint().width() <= room, view
    tight = page.view_switch
    assert tight.width() <= room and all(b.width() >= b.fontMetrics().horizontalAdvance(b.text()) for b in tight._buttons), "Reiter abgeschnitten"
    narrow = tight._padding
    page.resize(1400, 640)
    for _ in range(4):
        page._app.processEvents()
    assert tight._padding > narrow, "bei viel Platz bleiben die Reiter eng"
    page.hide()


# --------------------------------------------------
# 1.8.2: die angelegte Ausrüstung steht sofort da, nicht erst nach dem nächsten Sim
# --------------------------------------------------

HEAD_OLD, HEAD_NEW = "item:280019:0:0:0:0:0:0:0:60", "item:16677:0:0:0:0:0:0:0:60"
NECK, FEET = "item:19377:0:0:0:0:0:0:0:60", "item:280017:0:0:0:0:0:0:0:60"


def _geared(at, dps, fingerprint="x", **strings):

    names = {HEAD_OLD: "Dinokragenhelm", NECK: "Sonnenprismaanhänger", FEET: "Achtklauenkettenstiefel"}
    return _run(at, dps, fingerprint=fingerprint, gearStrings=strings, gearRows=[
        {"slot": s, "id": int(t.split(":")[1]), "item": t, "known": True, "name": "English", "ilvl": 63,
         "game": {"name": names.get(t, "?"), "quality": 3}} for s, t in strings.items()])


def test_worn_gear_shows_before_the_next_sim(page):

    run = _geared(2000, 599.5, HeadSlot=HEAD_OLD, NeckSlot=NECK, FeetSlot=FEET)
    older = _geared(1000, 590.0, "y", HeadSlot=HEAD_OLD)

    _show(page, [run, older], version=1, updated=3000, fingerprint="neu", talents={1: 1},
          gear={"HeadSlot": HEAD_NEW, "NeckSlot": NECK},
          items={"HeadSlot": {"name": "Bestienjägerkappe", "quality": 3, "ilvl": 63}})

    head, neck, feet = (page.doll.tiles[s] for s in ("HeadSlot", "NeckSlot", "FeetSlot"))
    assert head.name.text() == "Bestienjägerkappe" and head.caption.text() == "Kopf · neu"
    assert "Vorher: Dinokragenhelm" in head.toolTip()
    assert neck.name.text() == "Sonnenprismaanhänger" and neck.caption.text() == "Hals"
    assert neck.sub.text().startswith("Stufe 63")                # was wowsims dazu sagte, bleibt
    assert feet.name.text() == "leer" and feet.caption.text() == "Füße · abgelegt"
    assert "Stand aus dem Spiel" in page.doll.lines.text()

    # Die Liste unter „Details“ und ein älterer Lauf bleiben bei dem, womit gerechnet wurde.
    assert page.gear.topLevelItem(0).text(1) == "Dinokragenhelm"
    page.runs.setCurrentItem(page.runs.topLevelItem(1))
    assert head.name.text() == "Dinokragenhelm" and head.caption.text() == "Kopf"
    assert "nicht die angelegte" in page.doll.lines.text()


def test_a_slot_the_client_had_not_loaded_is_not_empty(page):

    run = _geared(2000, 599.5, HeadSlot=HEAD_OLD, NeckSlot=NECK)
    _show(page, [run], version=1, updated=3000, fingerprint="neu", talents={1: 1},
          gear={"NeckSlot": NECK}, unknown=["HeadSlot"])

    head = page.doll.tiles["HeadSlot"]
    assert head.name.text() == "Dinokragenhelm" and head.caption.text() == "Kopf · nicht geladen"


def test_items_without_a_wowsims_icon_take_the_one_of_the_client():

    assert names.item_icon(280019) == "inv_helmet_56" and names.item_icon(280017) == "inv_boots_fabric_01"


def test_reading_again_while_reading_is_not_lost(page, monkeypatch):

    import threading
    import time
    import types

    from gui.controllers import saved_loader

    monkeypatch.setattr(saved_loader, "_files_stamp", lambda path: ("gleich",))
    gate, calls = threading.Event(), []

    def load(wow_path, addon_path):
        calls.append(1)
        gate.wait(5)
        return types.SimpleNamespace(error="")

    loader = saved_loader.SavedDataLoader(page.manager, load, lambda: types.SimpleNamespace(error=""), "Test")
    loader.request()
    loader.request(force=True)                   # „Neu einlesen“ während des Lesens
    gate.set()
    end = time.time() + 5
    while len(calls) < 2 and time.time() < end:
        page._app.processEvents()
        time.sleep(0.01)
    assert len(calls) == 2
