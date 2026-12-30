"""Teile aus Taschen und Bank vergleichen (1.12.0): Vertrag, Kombinationen, Lauf, Ansicht."""

import os
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.sim import build, catalog, enchants, requests, service, topgear, topgear_run  # noqa: E402
from core.sim.pb import api_pb2  # noqa: E402
from tests.test_sim import request_for  # noqa: E402

FURY = "TestDpsWarrior__0__fury__Default__raid"
TANK = "TestProtectionWarrior__0__default__Default__tank"

LOC = {1: "HEAD", 2: "HEAD", 3: "HEAD", 10: "FINGER", 11: "FINGER", 12: "FINGER", 13: "FINGER", 20: "WEAPONMAINHAND",
       21: "SHIELD", 22: "2HWEAPON", 23: "WEAPON", 30: "CHEST", 31: "CHEST", 32: "LEGS", 40: "HEAD"}


def text(item, enchant=0):
    return f"item:{item}:{enchant}:0:0:0:0:0:0:60"


def raw(item, enchant=0, **extra):
    return {"i": text(item, enchant), "n": f"Teil {item}", "q": 3, "l": 60, "loc": "INVTYPE_" + LOC[item], **extra}


GEAR = {"HeadSlot": text(1, 12), "Finger0Slot": text(10), "Finger1Slot": text(11), "MainHandSlot": text(20),
        "SecondaryHandSlot": text(21), "ChestSlot": text(30), "LegsSlot": text(32)}


def _db():
    armor = {"armorType": 4}
    return build.ItemDatabase.from_json({
        "items": [
            {"id": 1, "name": "Helm", "type": 1, **armor}, {"id": 2, "name": "Helm 2", "type": 1, **armor},
            {"id": 3, "name": "Helm 3", "type": 1, **armor},
            {"id": 10, "name": "Ring", "type": 11}, {"id": 11, "name": "Ring 2", "type": 11},
            {"id": 12, "name": "Ring 3", "type": 11, "unique": True}, {"id": 13, "name": "Ring 4", "type": 11},
            {"id": 20, "name": "Axt", "type": 13, "weaponType": 1, "handType": 1},
            {"id": 21, "name": "Schild", "type": 13, "weaponType": 7, "handType": 3},
            {"id": 22, "name": "Zweihänder", "type": 13, "weaponType": 1, "handType": 4},
            {"id": 23, "name": "Einhänder", "type": 13, "weaponType": 1, "handType": 2},
            {"id": 30, "name": "Brust", "type": 5, **armor},
            {"id": 31, "name": "Setbrust", "type": 5, "setName": "Satz", **armor},
            {"id": 32, "name": "Setbeine", "type": 9, "setName": "Satz", **armor},
        ],
        "enchants": [{"effectId": 12, "name": "Kraft", "spellId": 902, "type": 1, "phase": 1, "stats": [5]}],
    }, {})


def _request(template=FURY, bags=(), bank=None, dual=True, gear=None):
    t = catalog.template(template)
    stock = requests._stock({"v": 1, "at": 5, "dual": dual, "bags": {i: p for i, p in enumerate(bags, 1)},
                             **({} if bank is None else {"bank": bank, "bankAt": 4})})
    return t, request_for(t, class_token="WARRIOR", gear=dict(gear or GEAR), stock=stock)


def _plan(bags, metric="", carry=True, dual=True, gear=None):
    t, req = _request(bags=bags, dual=dual, gear=gear)
    db = _db()
    return topgear.plan(build.build(req, t, db, 100), req, db, topgear.stock_of(req), metric, carry)


# -------------------------------------------------- Vertrag

def test_stock_is_read_and_a_closed_bank_stays_unknown():
    _t, req = _request(bags=[raw(2, c=2), raw(3, no=True), {"i": 5}, "x"])
    assert [p["item"] for p in req.stock["bags"]] == [text(2), text(3)] and req.stock["bank"] is None
    first, second = topgear.stock_of(req)
    assert first.count == 2 and first.group == "HeadSlot" and second.unusable
    assert requests._stock({"v": 2, "bags": []}) is None and requests._stock(None) is None
    assert requests._stock({"v": 1, "dual": "ja", "bags": {}})["dual"] is None


def test_the_same_piece_in_bags_and_bank_is_one_tile():
    _t, req = _request(bags=[raw(13)], bank=[raw(13), raw(2)])
    assert {p.id: p.count for p in topgear.stock_of(req)} == {13: 2, 2: 1}


# -------------------------------------------------- Kombinationen

def test_rings_try_every_pair_and_keep_worn_rings_on_their_finger():
    _t, req = _request(bags=[raw(13)])
    found = topgear.options("Finger", topgear.worn_of(req), topgear.stock_of(req), True)
    assert [{s: p.id for s, p in c.items()} for c in found] == [{}, {"Finger1Slot": 13}, {"Finger0Slot": 13}]
    assert topgear.combinations(req, topgear.stock_of(req)) == 2


def test_two_of_the_same_ring_only_if_the_game_allows_it():
    ids = [sorted(p.id for p in c.values()) for c in _plan([raw(12, c=2)]).options["Finger"]]
    assert [12, 12] not in ids                                   # einzigartig
    ids = [sorted(p.id for p in c.values()) for c in _plan([raw(13, c=2)]).options["Finger"]]
    assert [13, 13] in ids


def test_two_handed_empties_the_off_hand_and_one_hand_needs_dual_wield():
    both = [{s: p and p.id for s, p in c.items()} for c in _plan([raw(22), raw(23)]).options["Weapon"]]
    assert {"MainHandSlot": 22, "SecondaryHandSlot": None} in both
    assert {"SecondaryHandSlot": 23} in both and {"MainHandSlot": 23} in both
    one = [{s: p and p.id for s, p in c.items()} for c in _plan([raw(23)], dual=False).options["Weapon"]]
    assert one == [{}, {"MainHandSlot": 23}]


def test_empty_slots_can_be_filled():
    plan = _plan([raw(2)], gear={"ChestSlot": text(30)})
    assert [{s: p.id for s, p in c.items()} for c in plan.options["HeadSlot"]] == [{}, {"HeadSlot": 2}]


def test_limits_are_told_and_all_takes_what_fits():
    pieces = [topgear.Piece(text(1000 + i), loc="INVTYPE_FINGER") for i in range(12)]
    pieces += [topgear.Piece(text(2000 + i), loc="INVTYPE_HEAD") for i in range(70)]
    assert "Ringe" in topgear.too_many(pieces[:12]) and "60" in topgear.too_many(pieces[12:])
    some = topgear.most(pieces)
    assert len(some) == topgear.MAX_CHOSEN and not topgear.too_many(some)


# -------------------------------------------------- Anfrage

def test_plan_names_what_it_cannot_measure_and_carries_the_enchant():
    plan = _plan([raw(2), raw(40)])
    assert any("Teil 40" in w and "nicht gerechnet" in w for w in plan.warnings)
    request = topgear.request(plan, topgear.singles(plan))
    head = request.candidates[0].gear.items[0]
    assert head.id == 2 and head.enchant == 12 and plan.carried
    assert request.all_results and len(request.candidates) == 1
    assert len(request.candidates[0].gear.items) == len(request.base_request.raid.parties[0].players[0].equipment.items)
    bare = _plan([raw(2)], carry=False)
    assert topgear.request(bare, topgear.singles(bare)).candidates[0].gear.items[0].enchant == 0 and not bare.carried


def _row(change, pct):
    return {"pct": pct, "se": 0.1, "tie": 0, "change": change}


def test_reducing_keeps_set_pieces_and_prefers_what_is_worn():
    plan = _plan([raw(2), raw(3), raw(31), raw(13)])
    assert set(plan.sets) == {text(31), text(32)}
    worth = {2: 2.0, 3: 0.0, 31: -5.0, 13: 1.0}
    rows = [_row(c, max(worth.get(p.id, 0) for p in c.values() if p)) for c in topgear.singles(plan)]
    before = plan.total
    dropped = topgear.reduce(plan, rows, 11)
    assert dropped and plan.total <= 11 < before
    assert len(plan.options["ChestSlot"]) == 2                   # der Setbonus zeigt sich erst zusammen
    left = [{s: p.id for s, p in c.items()} for c in plan.options["HeadSlot"]]
    assert {} in left and {"HeadSlot": 3} not in left            # gleich gut wie das Getragene: weg
    assert len(topgear.loadouts(plan)) == plan.total


def test_equally_good_means_fewer_changes_first():
    a, b = {"HeadSlot": 1}, {"HeadSlot": 1, "BackSlot": 2}
    result = api_pb2.BulkSimResult()
    result.baseline.dps_metrics.avg = 1000
    for index, diff in ((2, 50.2), (1, 50.0)):
        row = result.top_results.add()
        row.candidate_index, row.paired_diff_to_baseline, row.paired_error_to_baseline = index, diff, 1
    base, rows = topgear.read(result, [a, b], "dps")
    assert base == 1000 and [r["change"] for r in rows] == [a, b]
    assert topgear.read(result, [a, b], "dtps")[1][0]["pct"] < 0  # mehr erlittener Schaden ist schlechter


# -------------------------------------------------- Lauf

class _Server:

    sizes: list = []

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def get_json(self, path):
        db = _db()
        return {} if "leftover" in path else {"items": list(db.items.values()), "enchants": db.enchant_rows}

    def bulk_sim(self, request, **_kw):
        self.sizes.append(len(request.candidates))
        out = api_pb2.BulkSimResult()
        out.baseline.dps_metrics.avg = 500
        rows = []
        for cand in request.candidates:
            ids = {i.id for i in cand.gear.items}
            rows.append((10 * (2 in ids) + 5 * (13 in ids) - 20 * (22 in ids), cand.index))
        for diff, index in sorted(rows, reverse=True)[:request.top_results]:
            row = out.top_results.add()
            row.candidate_index, row.paired_diff_to_baseline, row.paired_error_to_baseline = index, diff, 0.5
        return out


def _run(tmp_path, bags, template=FURY, metric=""):
    t, req = _request(template, bags)
    done = []
    _Server.sizes = []
    topgear_run.TopGearRun(req, t.id, False, 100, None, chosen=topgear.stock_of(req), metric=metric, server_factory=_Server,
                           installer=lambda progress=None: None, store_path=tmp_path / "sim_results.json",
                           finished=lambda rec, error: done.append((rec, error))).run()
    return done[0], req


def test_run_measures_pieces_then_loadouts_and_keeps_the_result_to_itself(tmp_path):
    (rec, error), req = _run(tmp_path, [raw(2), raw(13), raw(22)])
    assert error == "" and _Server.sizes == [4, 11] and rec["measured"] == 11 and rec["dropped"] == 0
    best = topgear.winner(rec)
    assert best["pct"] == 3.0 and best["parts"]["HeadSlot"] == text(2) and "MainHandSlot" not in best["parts"]
    assert text(13) in best["parts"].values()
    assert [r.get("now", False) for r in rec["groups"]["Weapon"]] == [True, False]
    assert topgear_run.load(tmp_path / "sim_topgear.json")[req.key]["at"] == rec["at"]
    assert not (tmp_path / "sim_results.json").exists()          # nichts fürs Addon


def test_run_with_one_place_needs_only_one_step(tmp_path):
    (rec, _e), _req = _run(tmp_path, [raw(2), raw(3)], TANK, "dtps")
    assert _Server.sizes == [2] and rec["metric"] == "dtps" and rec["tank"]


def test_run_says_when_nothing_is_left(tmp_path):
    (rec, error), _req = _run(tmp_path, [raw(40)])
    assert rec is None and "Teil 40" in error
    (tmp_path / "sim_topgear.json").write_text("[]", encoding="utf-8")
    assert topgear_run.load(tmp_path / "sim_topgear.json") == {}


# -------------------------------------------------- Ansicht

@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    from gui.theme import theme_manager

    app = QApplication.instance() or QApplication([])
    theme_manager.init_theme(types.SimpleNamespace(data={}, save=lambda: None))
    return app


def _view(app, req, rec=None):
    from gui.widgets.gear_view import GearView

    view = GearView()
    view.show_request(req, rec)
    view.set_state(True, False)
    return view


def test_view_says_why_it_is_empty(app):
    from gui.widgets import gear_view as G

    _t, req = _request()
    req.stock = None
    view = _view(app, req)
    assert view.intro.text() == G.OLD_ADDON and not view.button.isEnabled() and view.result.isHidden()
    _t, req = _request(bags=[])
    view = _view(app, req)
    assert view.intro.text() == G.NO_PIECES and G.NO_BANK in view.count.text()


def test_view_counts_remembers_and_sends_the_selection(app):
    _t, req = _request(bags=[raw(2), raw(13), raw(3, no=True)], bank=[])
    view = _view(app, req)
    sent = []
    view.measureRequested.connect(lambda *a: sent.append(a))
    assert len(view.tiles) == 2 and not view.button.isEnabled()          # Unbrauchbares steht nicht zur Wahl
    assert "nicht benutzen" in view.count.text() and "Bank" not in view.count.text()
    view.all_button.click()
    assert "2 Teile gewählt – 5 Zusammenstellungen" in view.count.text() and view.button.isEnabled()
    view.show_request(req, None)                                         # neu gezeichnet: Auswahl bleibt
    assert len(view.chosen()) == 2
    view.tiles[0].click()
    view.button.click()
    assert [p.id for p in sent[0][0]] == [view.tiles[1].piece.id] and sent[0][1] is True and sent[0][2] == ""
    view.set_state(False, False)
    assert not view.button.isEnabled()
    view.grab()


def test_view_shows_the_best_set_and_when_it_is_outdated(app, tmp_path):
    (rec, _e), req = _run(tmp_path, [raw(2), raw(13), raw(22)])
    view = _view(app, req, rec)
    result = view.result
    assert result.headline.text() == "+3,0 % Schaden" and result.swaps.count() == 2
    assert result.ranks.topLevelItem(0).text(1) == "Die Zusammenstellung von oben"
    assert result.ranks.topLevelItem(1).text(1).startswith("Wie Platz 1, aber ")
    assert "gilt nicht mehr" not in result.summary.text() and len(view.chosen()) == 3
    weapon = result.tree.topLevelItem(result.tree.topLevelItemCount() - 1)
    assert "nichts messbar Besseres" in weapon.text(1)
    req.gear = {**req.gear, "HeadSlot": text(2)}
    view.show_request(req, rec)
    assert "Kopf" in result.summary.text() and "gilt nicht mehr" in result.summary.text()
    view.grab()


def test_view_says_when_worn_is_best(app, tmp_path):
    (rec, _e), req = _run(tmp_path, [raw(22)])
    view = _view(app, req, rec)
    assert view.result.headline.text() == "Was du trägst, ist die beste Wahl." and view.result.ranks.isHidden()


def test_page_starts_the_comparison_and_shows_it(app, monkeypatch, tmp_path):
    from gui.pages import sim as page_module

    (rec, _e), req = _run(tmp_path, [raw(2)])
    page = page_module.SimPage(types.SimpleNamespace(state=types.SimpleNamespace(wow_path="/wow", addon_path=None)))
    page._on_loaded(service.SimOverview([req], {}))
    made = []

    class Run:
        def __init__(self, *args, **kwargs):
            made.append(kwargs)

        def start(self):
            pass

    monkeypatch.setattr(page_module.topgear_run, "TopGearRun", Run)
    page.gear_view.all_button.click()
    page.gear_view.button.click()
    assert [p.id for p in made[0]["chosen"]] == [2] and made[0]["carry"] is True
    assert not page.gear_view.button.isEnabled()
    page._on_finished(rec, "")
    assert page.views.currentIndex() == page_module.GEAR and not page.gear_view.result.isHidden()
    assert "Taschen" in page.status.text() and page.run is None and page.gear_view.button.isEnabled()
    assert enchants.METRICS["dps"]


def test_view_fits_the_smallest_window_even_for_tanks(app, tmp_path):
    from gui.theme import tokens

    (rec, _e), req = _run(tmp_path, [raw(2), raw(3), raw(13), raw(22)], TANK, "tps")
    view = _view(app, req, rec)
    view.set_state(True, True)
    view.resize(700, 900)
    view.show()
    for _ in range(4):
        app.processEvents()
    assert view.minimumSizeHint().width() <= tokens.WINDOW_MIN[0] - tokens.NAV_WIDTH_EXPANDED - 2 * 32
    view.hide()
