"""
Sim-Einstellungen (1.9.0): Unterstützung je Skillung, Gruppe und Buffs,
Schlachtzugbosse, gespeicherte Kämpfe und Verzauberungen.
"""

import os
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.sim import (  # noqa: E402
    bosses, build, catalog, enchant_run, enchants, fight, fights, options, profiles, service,
)
from core.sim.pb import api_pb2, common_pb2  # noqa: E402
from tests.test_sim import RET, request_for  # noqa: E402

TANK = "TestProtectionWarrior__0__default__Default__tank"
FURY = "TestDpsWarrior__0__fury__Default__raid"
HOLY = "TestCodexHealerPriest__0__holy_testing__Default__raid"

ONYXIA = {"path": "Onyxia's Lair/Onyxia",
          "targets": [{"target": {"id": 10184, "name": "Onyxia", "level": 63, "mobType": 3, "minBaseDamage": 4642.05}}],
          "healingModel": {"hps": 1689, "cadenceSeconds": 0.24}}


class Config:

    def __init__(self):
        self.data, self.saves = {}, 0

    def save(self):
        self.saves += 1


def _db(encounters=()):
    return build.ItemDatabase.from_json({
        "items": [
            {"id": 1, "name": "Helm", "type": 1},
            {"id": 2, "name": "Axt", "type": 13, "weaponType": 1, "handType": 1},
        ],
        "enchants": [
            {"effectId": 11, "name": "Big Strength", "spellId": 901, "type": 1, "phase": 1, "stats": [8],
             "sources": [{"rep": {"repFactionId": 1}}]},
            {"effectId": 12, "name": "Small Strength", "spellId": 902, "type": 1, "phase": 1, "stats": [5]},
            {"effectId": 13, "name": "Naxx", "spellId": 903, "type": 1, "phase": 2, "stats": [30]},
            {"effectId": 14, "name": "Agility", "itemId": 904, "type": 1, "phase": 1, "stats": [0, 5],
             "sources": [{"quest": {"id": 1}}]},
            {"effectId": 15, "name": "Mage only", "spellId": 905, "type": 1, "phase": 1, "stats": [9],
             "classAllowlist": [8]},
        ],
        "encounters": list(encounters),
    }, {"enchants": [{"effectId": 99, "name": "Leftover", "spellId": 999, "type": 1, "phase": 1, "stats": [99]}]})


def _request(template, **extra):
    return request_for(template, class_token={v: k for k, v in catalog.CLASS_FILES.items()}[template.cls],
                       gear=extra.pop("gear", {"HeadSlot": "item:1:12:0:0:0:0:0:0:60"}), **extra)


# -------------------------------------------------- Unterstützung

def test_support_follows_what_wowsims_says(monkeypatch):
    """Der Hinweis kommt aus den Daten: kann wowsims mehr, verschwindet er von selbst."""

    table = catalog.support_table()
    assert set(table) == set(catalog.CLASS_FILES)
    assert "Wiederherstellung (Druide)" in catalog.without_sim()
    assert catalog.support("priest", 1).level == catalog.TEST and catalog.support("priest", 1).notable

    done = {spec: "launched" for spec in catalog.SPEC_TREES}
    monkeypatch.setattr(catalog, "_spec_status", lambda: done)
    catalog.support.cache_clear()
    try:
        assert catalog.support("priest", 1).level == catalog.FULL and not catalog.support("priest", 1).text
        # Fertig, aber (noch) keine Vorlage für den Baum: rechnen ja, mit Hinweis.
        assert catalog.support("druid", 2).level == catalog.NEAR and catalog.without_sim() == []
    finally:
        catalog.support.cache_clear()


# -------------------------------------------------- Bosse

def test_every_boss_has_a_measured_duration_and_a_unique_key():

    seen = set()
    for raid in bosses.RAIDS:
        for boss in raid.bosses:
            key = f"{raid.id}/{boss.id}"
            assert key not in seen and bosses.find(key) == (raid, boss)
            seen.add(key)
            assert 60 <= boss.seconds <= 900 and boss.kills >= 50, key
        assert min(b.seconds for b in raid.bosses) <= raid.seconds <= max(b.seconds for b in raid.bosses)
    assert bosses.find("gibt/esnicht") == (None, None) and bosses.label("quatsch") == ""


def test_boss_fight_starts_with_the_boss():

    f = fight.start_of(catalog.template(FURY), fight.BOSS, "WARRIOR")
    assert (f.boss, f.duration, f.level, f.mob) == ("onyxias_lair/onyxia", 555, 63, "Dragonkin")
    assert fight.describe(f).startswith("Onyxia · 9:15 min") and fight.title_of(f) == "Onyxia"
    fight.set_boss(f, "hyjal_summit")
    assert f.duration == bosses.raid("hyjal_summit").seconds and f.mob == "" and fight.title_of(f) == "Hyjal Summit"


def _built(template_id, f, encounters=(ONYXIA,)):
    t = catalog.template(template_id)
    return build.build(_request(t), t, _db(encounters), 100, fight=f)


def test_tank_meets_the_real_onyxia_and_weighs_fire_resistance():

    t = catalog.template(TANK)
    built = _built(TANK, fight.start_of(t, fight.BOSS, "WARRIOR"))
    target = built.request.encounter.targets[0]
    assert target.id == 10184 and round(target.min_base_damage) == 4642
    assert built.request.player.healing_model.hps == 1689
    assert common_pb2.Stat.StatFireResistance in built.request.stats_to_weigh
    assert any("Onyxia" in w for w in built.warnings)


def test_damage_dealers_get_no_fire_resistance_weight():
    """Ihr Schaden trifft nur den Tank - ein Gewicht wäre eine erfundene Null."""

    t = catalog.template(FURY)
    built = _built(FURY, fight.start_of(t, fight.BOSS, "WARRIOR"))
    assert common_pb2.Stat.StatFireResistance not in built.request.stats_to_weigh
    assert built.request.encounter.targets[0].id != 10184 and built.request.encounter.duration == 555


def test_tank_is_told_when_wowsims_does_not_know_the_boss():

    f = fight.start_of(catalog.template(TANK), fight.BOSS, "WARRIOR")
    fight.set_boss(f, "barrow_deeps/amethrax")
    assert any("bildet wowsims nicht nach" in w for w in _built(TANK, f).warnings)


def test_resistance_buffs_only_where_they_count():

    assert "raid.shadowProtection" not in options.picks_of(catalog.template(FURY))
    assert not options.RESISTS & set(options.brings("PALADIN", options.CASTER))
    assert 13457 in options.choices("defensivePotId", catalog.template(TANK))
    assert 13457 not in options.choices("defensivePotId", catalog.template(FURY))
    assert 15 < bosses.resisted(100) * 100 < 17 and bosses.resisted(0) == 0


# -------------------------------------------------- Gruppe und Buffs

def test_dungeon_starts_with_the_own_class_only():

    t = catalog.template(RET)
    f = fight.start_of(t, fight.DUNGEON, "PALADIN")
    assert f.group == ["PALADIN"] and f.duration == fight.DUNGEON_DURATION and f.level == 62
    assert {options.BY_KEY[k].owner for k in f.picks} == {"PALADIN"}
    more = options.join(f.picks, "DRUID", options.role_of(t))
    assert "raid.markOfTheWild" in more and options.leave(more, "DRUID") == f.picks


def test_picks_reach_the_request():

    t = catalog.template(FURY)
    f = fight.start_of(t, fight.CUSTOM, "WARRIOR")
    f.picks = ["raid.battleShout", "debuff.sunderArmor"]
    raid = build.raid_request(_built(FURY, f)).raid
    assert raid.buffs.battle_shout and not raid.buffs.mark_of_the_wild
    assert raid.debuffs.sunder_armor and not raid.debuffs.faerie_fire


# -------------------------------------------------- Merken

def test_named_fights_are_kept_per_character_and_role():

    config, tank, fury = Config(), catalog.template(TANK), catalog.template(FURY)
    f = fight.start_of(tank, fight.BOSS, "WARRIOR")
    f.picks = options.ordered(f.picks + ["raid.fireResistanceTotem"])
    kind = fights.save_as(config, "A-R", "  Ony   mit Totem ", tank, f)
    assert kind == "saved:Ony mit Totem" == fights.kind_of(config, "A-R")
    assert fights.names(config, "A-R") == ["Ony mit Totem"] and fights.names(config, "B-R") == []
    back = fights.fight_of(config, "A-R", kind, tank)
    assert back.kind == fight.BOSS and "raid.fireResistanceTotem" in back.picks and back.name == "Ony mit Totem"
    # Andere Rolle: gleicher Gegner, aber deren eigene Buffs.
    other = fights.fight_of(config, "A-R", kind, fury, "WARRIOR")
    assert other.boss == f.boss and other.duration == f.duration and "raid.fireResistanceTotem" not in other.picks
    # Änderungen bleiben am gespeicherten Kampf.
    back.duration = 300
    fights.remember(config, "A-R", kind, tank, back)
    assert fights.fight_of(config, "A-R", kind, tank).duration == 300
    fights.delete(config, "A-R", "Ony mit Totem")
    assert fights.kind_of(config, "A-R") == fight.RAID and fights.names(config, "A-R") == []


def test_broken_config_is_the_usual_raid():

    config = Config()
    for value in (None, 3, {"A-R": 7}, {"A-R": {"kind": 5}}, {"A-R": {"kind": "saved:weg", "saved": 1}}):
        config.data = {"sim_fights": value}
        assert fights.kind_of(config, "A-R") == fight.RAID and fights.names(config, "A-R") == []


def test_a_boss_sim_never_replaces_the_usual_profile():

    t = catalog.template(TANK)
    req = types.SimpleNamespace(tfp="T1")
    usual = {"profile": "Schutz", "tfp": "T1", "at": 1, "fight": fight.defaults_of(t).as_dict()}
    ony = fight.start_of(t, fight.BOSS, "WARRIOR")
    data, store = {"A-R": [usual]}, {"A-R": usual}
    assert profiles.suggest(data, store, "A-R", req, "Schutz") == "Schutz"
    name = profiles.suggest(data, store, "A-R", req, "Schutz", ony)
    assert name == "Schutz – Onyxia"
    data, store = profiles.put(data, store, "A-R", {"tfp": "T1", "at": 2, "fight": ony.as_dict()}, name)
    assert len(data["A-R"]) == 2
    # ... und der übliche danach nicht den für Onyxia; ein zweiter für Onyxia ersetzt den ersten.
    assert profiles.suggest(data, store, "A-R", req, "Schutz") == "Schutz"
    assert profiles.suggest(data, store, "A-R", req, "Schutz", ony) == name


# -------------------------------------------------- Verzauberungen

def _plan():
    t = catalog.template(FURY)
    db, req = _db(), _request(t)
    return enchants.plan(build.build(req, t, db, 100), req, db), db, req


def test_enchant_plan_offers_only_what_can_be_worn():

    plan, _db_, _req = _plan()
    head = plan.slots["HeadSlot"]
    # 13 kommt später ins Spiel, 15 ist für Magier, 99 steht nur in den Resten.
    assert {e.effect for e in head["options"]} == {11, 12, 14} and head["now"] == 12
    assert {e.effect: e.origin for e in head["options"]} == {11: "Verzauberkunst (Rezept: Ruf)", 12: "Verzauberkunst",
                                                            14: "Quest"}
    assert sorted(plan.keys.values()) == [("HeadSlot", 0), ("HeadSlot", 11), ("HeadSlot", 14)]
    assert plan.request.rank_to_baseline and plan.request.base_request.sim_options.precision.target_error_pct > 0
    assert plan.metric == "dps"
    assert enchants.metric_of(catalog.template(HOLY)) == "hps" and enchants.metric_of(catalog.template(TANK)) == "tps"


def _answer(plan, diffs, base=1000.0):
    out = api_pb2.BulkSimResult()
    out.baseline.dps_metrics.avg = base
    for index, key in plan.keys.items():
        if key[1] in diffs:
            row = out.top_results.add()
            row.candidate_index = index
            row.paired_diff_to_baseline, row.paired_error_to_baseline = diffs[key[1]]
    return out


def test_enchant_result_says_better_only_when_it_is_measured():

    plan, _db_, _req = _plan()
    info = enchants.summarize(_answer(plan, {11: (10, 1), 14: (3, 4), 0: (-20, 1)}), plan)["slots"]["HeadSlot"]
    kind, best = enchants.verdict(info)
    assert kind == "better" and best["effect"] == 11 and best["pct"] == 1.0
    assert not enchants.clear(next(r for r in info["rows"] if r["effect"] == 14))
    # Nicht gemessen heißt: Zeile fehlt - nie 0.
    info = enchants.summarize(_answer(plan, {14: (3, 4)}), plan)["slots"]["HeadSlot"]
    assert 11 not in {r["effect"] for r in info["rows"]} and enchants.verdict(info)[0] == "best"
    # Weniger erlittener Schaden ist ein Plus.
    plan.metric = "dtps"
    info = enchants.summarize(_answer(plan, {11: (-10, 1)}), plan)["slots"]["HeadSlot"]
    assert enchants.verdict(info)[1]["pct"] == 1.0


class _Server:

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def get_json(self, path):
        if "leftover" in path:
            return {}
        db = _db()
        return {"items": list(db.items.values()), "enchants": db.enchant_rows}

    def bulk_sim(self, request, **_kw):
        out = api_pb2.BulkSimResult()
        out.baseline.dps_metrics.avg = 500
        for cand in request.candidates:
            row = out.top_results.add()
            row.candidate_index = cand.index
            row.paired_diff_to_baseline, row.paired_error_to_baseline = 5, 0.5
        return out


def _run(tmp_path, **extra):
    t = catalog.template(FURY)
    done = []
    run = enchant_run.EnchantRun(_request(t, **extra), t.id, False, 100, None, server_factory=_Server,
                                 installer=lambda progress=None: None, store_path=tmp_path / "sim_results.json",
                                 finished=lambda rec, error: done.append((rec, error)))
    run.run()
    return done[0]


def test_enchant_run_keeps_its_result_apart_from_the_sims(tmp_path):

    rec, error = _run(tmp_path)
    assert error == "" and rec["slots"]["HeadSlot"]["rows"] and rec["fightText"].startswith("3 min")
    assert enchant_run.load(tmp_path / "sim_enchants.json")["Testa-Realm"]["at"] == rec["at"]
    assert not (tmp_path / "sim_results.json").exists()          # nichts fürs Addon
    same = _request(catalog.template(FURY))
    assert enchant_run.changed_slots(rec, same) == []
    same.gear = {"HeadSlot": "item:1:11:0:0:0:0:0:0:60"}
    assert enchant_run.changed_slots(rec, same) == ["HeadSlot"]


def test_enchant_run_says_when_there_is_nothing_to_measure(tmp_path):

    rec, error = _run(tmp_path, gear={"HeadSlot": "item:777:0:0:0:0:0:0:0:60"})
    assert rec is None and "keine Verzauberungen" in error
    (tmp_path / "sim_enchants.json").write_text("kaputt", encoding="utf-8")
    assert enchant_run.load(tmp_path / "sim_enchants.json") == {}


# -------------------------------------------------- Die Seite

@pytest.fixture
def page(tmp_path, monkeypatch):

    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from gui.pages import sim
    from gui.theme.theme_manager import init_theme

    init_theme(types.SimpleNamespace(data={}, save=lambda: None))
    monkeypatch.setattr(sim.wowsims, "supported", lambda: True)
    state = types.SimpleNamespace(wow_path="/wow", addon_path=None)
    p = sim.SimPage(types.SimpleNamespace(state=state, config=Config()))
    p._app = app
    yield p
    p.deleteLater()


def test_page_picks_a_boss_and_saves_the_fight(page):

    t = catalog.template(TANK)
    page._on_loaded(service.SimOverview([_request(t)], {}))
    page.kind_box.setCurrentIndex(page.kind_box.findData(fight.BOSS))
    assert "Onyxia" in page.fight_short.text() and "Feuerwiderstand" in page.custom.note.text()
    assert page.profile_box.currentText().endswith("– Onyxia")
    # Feuerwiderstand steht nur beim Tank gegen einen nachgebildeten Boss zur Wahl.
    totem = page.custom._chips["raid.fireResistanceTotem"]
    assert not totem.isHidden()
    totem.click()
    page._save_fight(name="Ony Feuer")
    assert page.kind_box.currentText() == "Ony Feuer" and page.profile_box.currentText().endswith("– Ony Feuer")
    assert "raid.fireResistanceTotem" in page.custom_fight().picks
    # Neu gelesen: noch gewählt. Gelöscht: wieder die Vorlage.
    page.refresh()
    assert page.kind_box.currentText() == "Ony Feuer"
    page.custom.delete_button.click()
    assert page._kind() == fight.RAID and page.kind_box.findText("Ony Feuer") < 0
    page.kind_box.setCurrentIndex(page.kind_box.findData(fight.BOSS))
    page.custom.raid_box.setCurrentIndex(page.custom.raid_box.findData("hyjal_summit"))
    assert page.custom_fight().boss == "hyjal_summit"


def test_page_keeps_a_profile_name_someone_typed(page):

    page._on_loaded(service.SimOverview([_request(catalog.template(FURY))], {}))
    page.profile_box.setEditText("Mein Name")
    page.kind_box.setCurrentIndex(page.kind_box.findData(fight.DUNGEON))
    assert page.profile_box.currentText() == "Mein Name"


def test_page_shows_the_measured_enchants(page):

    t = catalog.template(FURY)
    req = _request(t)
    plan, _db_, _req = _plan()
    rec = dict(enchants.summarize(_answer(plan, {11: (10, 1), 14: (1, 4), 0: (-20, 1)}), plan), at=1, tank=False,
               fightText="3 min", gear=dict(req.gear))
    page._on_loaded(service.SimOverview([req], {}, enchants={req.key: rec}))
    row = page.enchant_view.tree.topLevelItem(0)
    assert row.text(0) == "Kopf" and row.text(2) == "+1,0 %" and row.text(3) == "Verzauberkunst (Rezept: Ruf)"
    assert row.child(row.childCount() - 1).text(1) == "1 weitere ohne messbaren Unterschied"
    assert "neu messen" not in page.enchant_view.note.text()
    req.gear = {"HeadSlot": "item:1:11:0:0:0:0:0:0:60"}
    page._show_enchants()
    assert "Kopf" in page.enchant_view.note.text() and "neu messen" in page.enchant_view.note.text()
    page._on_loaded(service.SimOverview([req], {}))
    assert page.enchant_view.tree.isHidden()


def test_page_offers_no_sim_where_wowsims_has_none(page):

    cls, tree = next((c, i) for c, rows in catalog.support_table().items() for i, r in enumerate(rows)
                     if r == catalog.NONE)
    ranks = {d: m for d, m in catalog.trees(catalog.CLASS_FILES[cls])[tree]["talents"]}
    page._on_loaded(service.SimOverview([request_for(catalog.template(RET), class_token=cls, talents=ranks)], {}))
    assert not page.start_button.isEnabled() and not page.support_note.isHidden()
    assert not page.enchant_view.button.isEnabled()
