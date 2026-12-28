"""
Sims mit wowsims (docs/sim-bridge.md, Phase 2) - ohne den echten Server.

Geprüft wird, was ohne Netz und ohne wowsims geht: Anfragen lesen,
Talente in die Schreibweise von wowsims bringen, eine Vorlage wählen,
die Anfrage bauen, das Ergebnis verdichten und die Datei fürs Addon
schreiben. Der Server ist eine Attrappe, die ein echtes
`StatWeightsResult` zurückgibt.
"""

from __future__ import annotations

import pytest

pytest.importorskip("google.protobuf")

from core.sim import build as sim_build  # noqa: E402
from core.sim import catalog, results, service, wowsims  # noqa: E402
from core.sim import items as sim_items  # noqa: E402
from core.sim.pb import api_pb2, common_pb2  # noqa: E402
from core.sim.requests import SimRequest, merge, parse_requests  # noqa: E402


RET = "TestRetribution__0__default__Default__raid"


def ranks_of(template: catalog.Template) -> dict:
    """Talente einer Vorlage so, wie WeintCodex sie meldet: definitionID -> Rang."""

    ranks = {}
    pieces = template.talents.split("-")
    for ti, tree in enumerate(catalog.trees(template.cls)):
        piece = pieces[ti] if ti < len(pieces) else ""
        for i, (definition, _max) in enumerate(tree["talents"]):
            if i < len(piece) and piece[i] != "0":
                ranks[definition] = int(piece[i])
    return ranks


def saved(**request) -> dict:
    base = {
        "v": 1, "updated": 100, "level": 60, "class": "PALADIN", "race": "Human",
        "gear": {"HeadSlot": "item:1001:0:0:0:0:0:0:0:60"},
        "empty": {1: "ShirtSlot"}, "unknown": {},
        "talents": {}, "professions": {"mining": {"rank": 300, "max": 300}},
        "fingerprint": "f1",
    }
    base.update(request)
    return {"sim": {"Testa-Realm": {"enabled": True, "request": base}}}


# --------------------------------------------------
# Anfragen
# --------------------------------------------------

def test_requests_are_read_like_lua_reader_delivers_them():

    reqs = parse_requests(saved(talents={101: 3, 102: 2}))

    req = reqs.get("Testa-Realm")

    assert req.name == "Testa" and req.realm == "Realm"
    assert req.enabled is True and req.has_request
    assert req.gear == {"HeadSlot": "item:1001:0:0:0:0:0:0:0:60"}
    assert req.empty == ["ShirtSlot"]
    assert req.talents == {101: 3, 102: 2}
    assert req.professions == {"mining": {"rank": 300, "max": 300}}
    assert req.problems() == []


def test_what_the_game_says_about_items_is_read_but_only_what_it_answered():
    """Addon ab 1.1.22.0: Name, Qualität, Stufe, Verzauberungstext je Platz."""

    req = parse_requests(saved(items={
        "HeadSlot": {"n": "Löwenherzhelm", "q": 4, "l": 63, "e": "+8 Beweglichkeit"},
        "NeckSlot": {"q": 0, "l": 0},          # Stufe 0 = keine Antwort, Qualität 0 = schlecht
        "LegsSlot": "kaputt",
    })).get("Testa-Realm")

    assert req.items["HeadSlot"] == {"name": "Löwenherzhelm", "quality": 4, "ilvl": 63, "enchant": "+8 Beweglichkeit"}
    assert req.items["NeckSlot"] == {"quality": 0}
    assert "LegsSlot" not in req.items
    assert parse_requests(saved()).get("Testa-Realm").items == {}      # älteres Addon


def test_talent_names_from_the_game_are_read_but_only_what_it_answered():
    """Addon ab 1.1.22.0: Name und Beschreibung aller Talente der Klasse."""

    req = parse_requests(saved(talentInfo={
        134422: {"n": "Tödliche Aspekte", "d": "Erhöht den Schaden um 1%."},
        "134438": {"n": ""},                    # leere Antwort = keine
        "x": {"n": "kaputt"},
        134437: "kaputt",
    })).get("Testa-Realm")

    assert req.talent_info == {134422: {"name": "Tödliche Aspekte", "text": "Erhöht den Schaden um 1%."}}
    assert parse_requests(saved()).get("Testa-Realm").talent_info == {}


def test_talent_rules_are_the_rules_of_the_game():
    from core.sim import talents as T

    cls = "hunter"
    trees = T.trees(cls)
    assert [len(t) for t in trees] == [16, 16, 18]
    empty = [[0] * len(t) for t in trees]

    # Reihe 0 frei, Reihe 1 braucht 5 Punkte darüber
    row1 = next(i for i, t in enumerate(trees[1]) if t.row == 1)
    ok, why = T.can_add(cls, empty, 1, row1)
    assert not ok and "5 Punkte" in why
    pts = empty
    first = [i for i, t in enumerate(trees[1]) if t.row == 0]
    while sum(pts[1]) < 5:
        i = next(i for i in first if pts[1][i] < trees[1][i].max_rank)
        pts = T.add(cls, pts, 1, i)
    assert T.can_add(cls, pts, 1, row1)[0]
    pts = T.add(cls, pts, 1, row1)
    # ein Punkt oben, auf dem Reihe 1 steht, lässt sich nicht nehmen
    took = next(i for i in first if pts[1][i])
    ok, why = T.can_remove(cls, pts, 1, took)
    assert not ok and "weiter unten" in why
    assert T.remove(cls, pts, 1, took) is pts

    # Voraussetzung: Pfeil auf Höchstrang
    child = next(i for i, t in enumerate(trees[1]) if t.prereq >= 0)
    t = trees[1][child]
    full = [list(x) for x in empty]
    filled = 0
    for i, o in sorted(enumerate(trees[1]), key=lambda x: x[1].row):
        if o.row < t.row and i != t.prereq:
            full[1][i] = o.max_rank
            filled += o.max_rank
    assert sum(full[1]) >= t.row * 5
    ok, why = T.can_add(cls, full, 1, child)
    assert not ok and "Pfeil" in why
    # Punkte, die das Spiel nicht zuließe, sind „gebrochen“
    bad = [list(x) for x in empty]
    bad[1][child] = 1
    assert T.broken(cls, bad)[1][child] and not T.is_valid(cls, bad)

    # 51 Punkte und nicht mehr
    template = next(x for x in catalog.templates() if x.cls == cls)
    pts = catalog._digits(cls, template.talents)
    assert T.is_valid(cls, pts) and T.total(pts) == T.MAX_POINTS
    assert any(not T.can_add(cls, pts, ti, i)[0] and "51" in T.can_add(cls, pts, ti, i)[1]
               for ti, tree in enumerate(trees) for i, o in enumerate(tree) if pts[ti][i] < o.max_rank)
    assert T.ranks_of(cls, T.points_of(cls, ranks_of(template))) == ranks_of(template)


def test_every_template_obeys_the_talent_rules():
    from core.sim import talents as T

    for t in catalog.templates():
        pts = catalog._digits(t.cls, t.talents)
        assert T.is_valid(t.cls, pts), t.id


def test_talent_names_fall_back_to_wowsims_and_say_so():
    from core.sim import talents as T

    tree = T.trees("hunter")[0]
    names, german = T.names("hunter", {tree[0].definition: {"name": "Tödliche Aspekte"}})
    assert names[0][0] == "Tödliche Aspekte" and names[0][1] == tree[1].english and not german
    assert T.description({}, tree[0]) == ""
    all_names = {t.definition: {"name": "x"} for tr in T.trees("hunter") for t in tr}
    assert T.names("hunter", all_names)[1] is True


def test_item_value_shows_the_way_and_knows_what_it_does_not_know():

    from core.sim import value

    table = {
        "items": {
            "1": "8|1|0||||Agility=20,Stamina=10",
            "2": "8|13|4|50.5|||Strength=5",
            "3": "8|1|0||40|e|",
            "4": "8|12|0|||s|Stamina=5",
        },
        "suffixes": {"7": "Agility=2500"},
    }
    ep = {"Agility": 2.0, "Strength": 1.0, "MainHandDps": 3.0}
    se = {"Agility": 0.1}

    head = value.item_value(table, 1, 0, "HeadSlot", ep, se)
    assert head["value"] == 40.0 and head["unweighted"] == ["Stamina"]
    assert head["parts"] == [{"stat": "Agility", "amount": 20.0, "weight": 2.0, "value": 40.0}]
    assert round(head["se"], 3) == 2.0

    # Waffen-DPS nur in der Waffenhand, wie im Addon
    weapon = value.item_value(table, 2, 0, "MainHandSlot", ep)
    assert weapon["value"] == 50.5 * 3.0 + 5.0
    assert value.item_value(table, 2, 0, "Trinket0Slot", ep)["value"] == 5.0

    # Zufallssuffix wie wowsims: round(2500 * 40 / 10000) = 10
    suffix = value.item_value(table, 3, -7, "HeadSlot", ep)
    assert suffix["value"] == 20.0 and not suffix["unknownSuffix"] and suffix["effect"]
    assert value.item_value(table, 3, 99, "HeadSlot", ep)["unknownSuffix"]

    assert value.item_value(table, 4, 0, "Trinket0Slot", ep)["set"]
    assert value.item_value(table, 5, 0, "HeadSlot", ep) is None          # unbekannt, nicht 0


def test_character_stats_from_wowsims_without_zeros():

    from core.sim import history

    result = api_pb2.ComputeStatsResult()
    me = result.raid_stats.parties.add().players.add()
    me.talents_stats.stats.extend([0.0] * 40)
    me.final_stats.stats.extend([0.0] * 40)
    me.final_stats.pseudo_stats.extend([0.0] * 30)
    me.talents_stats.stats[common_pb2.StatAgility] = 364
    me.final_stats.stats[common_pb2.StatAgility] = 552
    me.final_stats.stats[common_pb2.StatSpellDamage] = 33
    me.final_stats.pseudo_stats[common_pb2.PseudoStatMeleeCritPercent] = 28.43
    me.sets.append("Devilsaur Armor (2pc)")

    stats = history.stats_of(result)

    assert stats["plain"] == {"Agility": 364.0}
    assert stats["final"] == {"Agility": 552.0, "SpellDamage": 33.0}
    assert stats["pct"] == {"MeleeCritPercent": 28.43}
    assert stats["sets"] == ["Devilsaur Armor (2pc)"]
    assert history.stats_of(api_pb2.ComputeStatsResult()) == {}


def test_unknown_is_not_empty():
    """Kein Talent gelesen (nil) ist etwas anderes als keine Talente ({})."""

    raw = saved()
    del raw["sim"]["Testa-Realm"]["request"]["talents"]

    req = parse_requests(raw).get("Testa-Realm")

    assert req.talents is None
    assert any("Talente" in p for p in req.problems())

    assert parse_requests(saved()).get("Testa-Realm").talents == {}


def test_low_level_and_unloaded_items_are_problems():

    req = parse_requests(saved(level=58, unknown={1: "HandsSlot"})).get("Testa-Realm")

    text = " ".join(req.problems())

    assert "60" in text and "Hands" in text


def test_unknown_level_is_never_level_60():

    req = parse_requests(saved()).get("Testa-Realm")
    req.level = None

    assert not req.at_level and any("Stufe unbekannt" in p for p in req.problems())


def test_level_without_a_request_comes_from_the_entry():

    data = {"sim": {"Zweit-Realm": {"enabled": False, "level": 60},
                    "Dritt-Realm": {"enabled": False, "level": 42}}}
    reqs = parse_requests(data)

    assert reqs.get("Zweit-Realm").at_level and not reqs.get("Zweit-Realm").has_request
    assert not reqs.get("Dritt-Realm").at_level


def test_switched_off_character_has_no_request():

    reqs = parse_requests({"sim": {"Aus-Realm": {"enabled": False}}})

    req = reqs.get("Aus-Realm")

    assert req.enabled is False and not req.has_request and req.problems()


def test_newest_request_wins_across_accounts():

    old = parse_requests(saved(updated=10, fingerprint="alt"))
    new = parse_requests(saved(updated=20, fingerprint="neu"))

    assert merge([new, old]).get("Testa-Realm").fingerprint == "neu"
    assert merge([old, new]).get("Testa-Realm").fingerprint == "neu"


# --------------------------------------------------
# Talente und Vorlagen
# --------------------------------------------------

def test_every_template_survives_the_talent_round_trip():
    """Talente aus dem Spiel -> Zeichenkette von wowsims, für alle Vorlagen."""

    for template in catalog.templates():

        result = catalog.talent_string(template.cls, ranks_of(template))

        assert result.string == template.talents.rstrip("0-"), template.id
        assert not result.unknown and not result.capped


def test_choose_picks_the_template_with_the_same_talents():

    template = catalog.template(RET)

    chosen, why = catalog.choose("PALADIN", catalog.talent_string("paladin", ranks_of(template)))

    assert chosen.id == RET and why == ""

    solo, _ = catalog.choose("PALADIN", catalog.talent_string("paladin", ranks_of(template)), solo=True)

    assert solo.variant == "solo"


def test_tanks_get_the_template_with_a_healing_model():

    prot = next(t for t in catalog.templates() if t.spec == "SpecProtectionWarrior" and t.variant == "tank")

    chosen, _ = catalog.choose("WARRIOR", catalog.talent_string("warrior", ranks_of(prot)))

    assert chosen.variant == "tank"


def test_template_titles_say_what_the_template_sets():
    """1.5.0: keine Testnamen von wowsims ("turret", "aff_wrack" ...) in der Auswahl."""

    seen = {}
    for t in catalog.templates():
        title = t.title
        for word in ("turret", "aff_wrack", "deepFire", "ffb", "testing", "adaptive", "brand", "Default"):
            assert word not in title, (t.id, title)
        # Schwerpunkt ja, genaue Verteilung der Vorlage nein - die steht in built_for.
        assert any(ch.isdigit() for ch in title) is False, title
        assert t.built_for and any(ch.isdigit() for ch in t.built_for), t.id
        seen.setdefault((t.cls, t.variant, title), []).append(t.id)
    assert all(len(v) == 1 for v in seen.values()), [v for v in seen.values() if len(v) > 1]

    pets = catalog.template("TestHunterPets__0__turret__Default__raid")
    assert pets.title == "Jäger · Tierherrschaft – bleibt auf Distanz"          # kein Tier im Namen (1.5.0)
    mm = catalog.template("TestHunter__0__default__Default__raid")
    assert mm.title == "Jäger · Treffsicherheit – bleibt auf Distanz"     # Tier kommt aus dem Spiel (1.5.0)
    assert mm.built_for == "Treffsicherheit 46 · Überleben 5"


def test_fight_defaults_come_from_the_template():

    from core.sim import fight

    raid = fight.defaults_of(catalog.template(RET))
    assert (raid.duration, raid.targets, raid.level) == (180, 1, 63)
    assert raid.raid_buffs and raid.party_buffs and raid.debuffs and raid.consumables

    solo = fight.defaults_of(catalog.template(RET.replace("__raid", "__solo")))
    assert (solo.duration, solo.level) == (60, 60)
    assert not solo.raid_buffs and not solo.party_buffs and not solo.debuffs
    assert "Stufe 63" in fight.describe(raid) and "ohne Buffs" in fight.describe(solo)


def test_custom_fight_changes_the_request_and_is_remembered():

    from core.sim import fight

    template = catalog.template(RET)
    f = fight.Fight(duration=90, targets=3, level=62, raid_buffs=False, party_buffs=False,
                    debuffs=True, consumables=False)
    built = sim_build.build(request_for(template), template, fake_db(), 1000, fight=f)
    sw = built.request

    assert sw.encounter.duration == 90 and len(sw.encounter.targets) == 3
    assert all(t.level == 62 for t in sw.encounter.targets)
    assert not sw.HasField("raid_buffs") and not sw.HasField("party_buffs")
    assert not sw.player.HasField("buffs") and not sw.player.HasField("consumables")
    assert sw.HasField("debuffs")

    rec = results.record(request_for(template), built, {"ref": "AttackPower", "ep": {}, "se": {}}, 1000)
    assert rec["custom"] is True and rec["fight"]["level"] == 62
    assert "(eigener Kampf)" in rec["title"] and "3 Ziele" in rec["fightText"]

    # Ohne eigenen Kampf: der der Vorlage, so im Ergebnis genannt.
    plain = sim_build.build(request_for(template), template, fake_db(), 1000)
    rec = results.record(request_for(template), plain, {"ref": "AttackPower", "ep": {}, "se": {}}, 1000)
    assert rec["custom"] is False and "(Schlachtzug)" in rec["title"] and rec["fight"]["duration"] == 180

    # Tanks: weitere Ziele würden alle auf den Tank schlagen - einer.
    tank = next(t for t in catalog.templates() if t.variant == "tank")
    built = sim_build.build(request_for(tank), tank, fake_db(), 1000, fight=fight.Fight(targets=4))
    assert len(built.request.encounter.targets) == 1 and any("Tank" in w for w in built.warnings)


def test_restoration_druid_says_why_there_is_no_sim():

    trees = catalog.trees("druid")

    resto = {d: m for d, m in trees[2]["talents"][:6]}

    chosen, why = catalog.choose("DRUID", catalog.talent_string("druid", resto))

    assert chosen is None and "Wiederherstellung" in why


def test_unknown_definition_ids_are_reported_not_guessed():

    result = catalog.talent_string("paladin", {999999999: 3})

    assert result.unknown == [999999999]


# --------------------------------------------------
# Anfrage bauen
# --------------------------------------------------

def test_item_strings():

    assert sim_build.parse_item_string("item:19019:1900:0:0:0:0:0:0:60") == (19019, 1900, 0)
    assert sim_build.parse_item_string("item:15200:0:0:0:0:0:-1035:0:60")[2] == -1035
    assert sim_build.parse_item_string("Unsinn") is None


def fake_db() -> sim_build.ItemDatabase:

    return sim_build.ItemDatabase.from_json({
        "items": [{"id": 1001, "name": "Helm", "type": 1}],
        "enchants": [{"effectId": 7, "name": "Glanz"}],
        "randomSuffixes": [],
        "consumables": [{"id": 1, "name": "Trank"}],
        "spellEffects": [],
    })


def request_for(template: catalog.Template, **extra) -> SimRequest:

    fields = dict(
        key="Testa-Realm", version=1, level=60, class_token="PALADIN", race="Human",
        gear={"HeadSlot": "item:1001:7:0:0:0:0:0:0:60", "FeetSlot": "item:4242:0:0:0:0:0:0:0:60"},
        talents=ranks_of(template), professions={"mining": {"rank": 300, "max": 300}},
        fingerprint="f1",
    )
    fields.update(extra)
    return SimRequest(**fields)


def test_build_takes_gear_and_talents_and_warns_about_unknown_items():

    template = catalog.template(RET)

    built = sim_build.build(request_for(template), template, fake_db(), 1000)

    player = built.request.player

    assert player.talents_string == template.talents.rstrip("0-")
    assert player.race == common_pb2.RaceHuman
    assert player.equipment.items[0].id == 1001 and player.equipment.items[0].enchant == 7
    assert player.equipment.items[9].id == 0          # Füße: wowsims kennt 4242 nicht
    assert any("4242" in w for w in built.warnings)
    assert built.request.sim_options.iterations == 1000
    assert [i.id for i in player.database.items] .count(1001) == 1
    assert len(player.database.consumables) == 1


def test_unknown_race_falls_back_and_says_so():

    template = catalog.template(RET)

    built = sim_build.build(request_for(template, race="Nightborne"), template, fake_db(), 1000)

    assert built.race_fallback and any("Volk" in w or "Nightborne" in w for w in built.warnings)


# --------------------------------------------------
# Ergebnis
# --------------------------------------------------

def fake_result(request) -> api_pb2.StatWeightsResult:

    result = api_pb2.StatWeightsResult()

    n = max(request.stats_to_weigh) + 1 if request.stats_to_weigh else 1

    values = [0.0] * n
    devs = [0.0] * n
    counts = [0] * n

    for index in request.stats_to_weigh:
        values[index] = 1.0 + index / 10
        devs[index] = 2.0
        counts[index] = 400

    result.dps.ep_values.stats.extend(values)
    result.dps.ep_values_stdev.stats.extend(devs)
    result.sample_counts.stats.extend(counts)

    return result


def test_summary_uses_names_ratios_and_standard_errors():

    template = catalog.template(RET)

    built = sim_build.build(request_for(template), template, fake_db(), 1000)

    summary = results.summarize(fake_result(built.request), built.request, template)

    assert summary["ref"] == "AttackPower"
    assert summary["ep"]["Strength"] == pytest.approx(1.0 + common_pb2.StatStrength / 10)
    assert summary["se"]["Strength"] == pytest.approx(2.0 / 20)


def test_addon_file_is_written_once_and_only_into_an_addon(tmp_path):

    (tmp_path / "data").mkdir()

    rec = {"fingerprint": "f1", "at": 5, "ep": {"Strength": 2.5}, "se": {"Strength": 0.01},
           "ref": "AttackPower", "request": "intern"}

    assert results.write_addon_file(tmp_path, {"Testa-Realm": rec}, items={})

    text = (tmp_path / "data" / results.FILE_NAME).read_text(encoding="utf-8")

    assert "WeintCodex_CompanionSim = {" in text
    assert '["Testa-Realm"]' in text and '["Strength"] = 2.5' in text
    assert "intern" not in text                      # nur, was das Addon braucht

    stamp = (tmp_path / "data" / results.FILE_NAME).stat().st_mtime_ns

    assert results.write_addon_file(tmp_path, {"Testa-Realm": rec}, items={})
    assert (tmp_path / "data" / results.FILE_NAME).stat().st_mtime_ns == stamp

    assert not results.write_addon_file(tmp_path / "fehlt", {"Testa-Realm": rec})
    assert not results.write_addon_file(None, {})


# --------------------------------------------------
# Phase 3: Gegenstandswerte fürs Addon
# --------------------------------------------------

def test_who_can_wear_what_follows_wowsims():

    plate = {"type": 1, "armorType": 4}
    assert sim_items.can_wear(plate, sim_items.CLASS_IDS["WARRIOR"])
    assert not sim_items.can_wear(plate, sim_items.CLASS_IDS["HUNTER"])

    two_hand_sword = {"type": 13, "weaponType": 9, "handType": 4}
    assert sim_items.can_wear(two_hand_sword, sim_items.CLASS_IDS["PALADIN"])
    assert not sim_items.can_wear(two_hand_sword, sim_items.CLASS_IDS["ROGUE"])
    assert sim_items.can_wear({**two_hand_sword, "handType": 1}, sim_items.CLASS_IDS["ROGUE"])

    wand = {"type": 14, "rangedWeaponType": 5}
    assert sim_items.can_wear(wand, sim_items.CLASS_IDS["MAGE"])
    assert not sim_items.can_wear(wand, sim_items.CLASS_IDS["WARRIOR"])

    only_priests = {"type": 1, "armorType": 1, "classAllowlist": [5]}
    assert not sim_items.can_wear(only_priests, sim_items.CLASS_IDS["MAGE"])
    assert not sim_items.can_wear({"type": 0}, sim_items.CLASS_IDS["MAGE"])


def test_item_table_encodes_values_suffixes_and_marks():

    main = {
        "items": [
            {"id": 10, "type": 1, "armorType": 4, "setName": "Set",
             "scalingOptions": {"0": {"stats": {"0": 12, "2": 8}}}},
            {"id": 11, "type": 13, "weaponType": 9, "handType": 4, "itemEffects": [{"id": 1}],
             "scalingOptions": {"0": {"unroundedDps": 55.25, "stats": {}}}},
            {"id": 12, "type": 2, "randomSuffixOptions": [-7],
             "scalingOptions": {"0": {"randPropPoints": 30, "stats": {}}}},
            {"id": 13, "type": 1, "armorType": 1},            # nichts zu wiegen
            {"id": 14, "type": 1, "armorType": 1, "scalingOptions": {"0": {"stats": {"3": 5}}}},
        ],
        "randomSuffixes": [{"id": -7, "stats": [0, 0, 5000]}, {"id": -8, "stats": [1]}],
    }
    leftover = {"items": [{"id": 10, "type": 1, "armorType": 1,
                           "scalingOptions": {"0": {"stats": {"3": 99}}}}]}

    table = sim_items.build_table(main, leftover, ["warrior"])
    warrior = 1 << sim_items.CLASS_IDS["WARRIOR"]

    assert table["classes"] == ["WARRIOR"]
    assert table["items"][10] == f"{warrior}|1|0|||s|Strength=12,Stamina=8"   # erste Quelle gilt
    assert table["items"][11] == f"{warrior}|13|4|55.25||e|"
    assert table["items"][12] == f"{warrior}|2|0||30||"
    assert 13 not in table["items"]                       # ohne Werte kein Eintrag
    assert 14 in table["items"]                           # Stoff trägt auch der Krieger
    assert table["suffixes"] == {-7: "Stamina=5000"}       # nur gebrauchte Suffixe

    assert sim_items.build_table(main, None, ["mage"])["items"].keys() == {12, 14}   # Hals: jeder


def test_tank_results_keep_threat_and_survival_apart():

    tank = next(t for t in catalog.templates() if t.variant == "tank")
    assert any(tank.ratios[i] for i, m in enumerate(results.METRICS) if m in results.DEFENSIVE)

    from core.sim.pb import api_pb2 as pb

    request = pb.StatWeightsRequest()
    request.stats_to_weigh.append(common_pb2.StatStamina)
    request.ep_reference_stat = common_pb2.StatArmor
    result = pb.StatWeightsResult()
    for metric in ("dps", "tps", "dtps", "tmi", "p_death"):
        unit = getattr(result, metric, None)
        if unit is None:
            continue
        values = [0.0] * (common_pb2.StatStamina + 1)
        values[common_pb2.StatStamina] = 1.0
        unit.ep_values.stats.extend(values)
        unit.ep_values_stdev.stats.extend(values)
    result.sample_counts.stats.extend([100] * (common_pb2.StatStamina + 1))

    summary = results.summarize(result, request, tank)

    assert set(summary["split"]) == {"off", "def", "offSe", "defSe"}

    dps = catalog.template(RET)
    assert "split" not in results.summarize(fake_result(request), request, dps)


def test_addon_file_carries_only_items_a_simmed_class_can_wear():

    paladin, mage = 1 << sim_items.CLASS_IDS["PALADIN"], 1 << sim_items.CLASS_IDS["MAGE"]
    table = {
        "items": {"5": f"{paladin}|1|0|||s|Strength=3", "6": f"{mage}|1|0|||s|Intellect=3"},
        "suffixes": {"-7": "Stamina=5000"},
    }
    rec = {"fingerprint": "f1", "at": 5, "ep": {"Strength": 2.5}, "se": {}, "ref": "AttackPower",
           "class": "PALADIN", "gear": {"HeadSlot": 5}, "split": None}

    text = results.render({"Testa-Realm": rec}, written_at=1, items=table)

    assert '["5"]' in text and '["6"]' not in text
    assert '["-7"]' in text and '["HeadSlot"] = 5' in text
    assert '["class"] = "PALADIN"' in text

    # ohne Klasse kommt sie aus der Spezialisierung, sonst gibt es keine Tabelle
    assert results.class_of({"spec": "Retribution"}) in ("PALADIN", "")
    assert '["items"]' not in results.render({"X": {"ep": {}}}, written_at=1, items=table)


def test_gear_ids_are_numbers_from_item_strings():

    assert results.gear_ids({"HeadSlot": "item:1001:7:0:0:0:0:0:0:60", "Bad": "kaputt"}) == {"HeadSlot": 1001}


# --------------------------------------------------
# Ablauf mit Attrappe
# --------------------------------------------------

class FakeServer:

    def __init__(self, fail: str = "", fail_bulk: str = "", fail_raid: str = ""):
        self.fail = fail
        self.fail_bulk = fail_bulk
        self.fail_raid = fail_raid
        self.stopped = False
        self.bulk_request = None
        self.raid_request = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stopped = True

    def get_json(self, path):
        if path.endswith("leftover_db.json"):
            return {}
        return {
            "items": [{"id": 1001, "name": "Helm", "type": 1,
                       "scalingOptions": {"0": {"stats": {"0": 12}}}}],
            "enchants": [{"effectId": 7, "name": "Glanz"}],
            "consumables": [{"id": 1, "name": "Trank"}],
        }

    def stat_weights(self, request, on_progress=None, cancelled=None):
        if self.fail:
            raise wowsims.SimError(self.fail)
        if on_progress:
            on_progress(1, 1)
        return fake_result(request)

    def compute_stats(self, request):
        if self.fail_raid:
            raise wowsims.SimError(self.fail_raid)
        result = api_pb2.ComputeStatsResult()
        me = result.raid_stats.parties.add().players.add()
        me.talents_stats.stats.extend([0.0] * 40)
        me.final_stats.stats.extend([0.0] * 40)
        me.talents_stats.stats[common_pb2.StatStrength] = 300
        me.final_stats.stats[common_pb2.StatStrength] = 400
        return result

    def raid_sim(self, request, on_progress=None, cancelled=None):
        self.raid_request = request
        if self.fail_raid:
            raise wowsims.SimError(self.fail_raid)
        result = api_pb2.RaidSimResult()
        me = result.raid_metrics.parties.add().players.add()
        me.dps.avg, me.dps.stdev = 512.34, 40.0
        me.threat.avg, me.threat.stdev = 700.0, 50.0
        return result

    def bulk_sim(self, request, on_progress=None, cancelled=None):
        self.bulk_request = request
        if self.fail_bulk:
            raise wowsims.SimError(self.fail_bulk)
        return fake_bulk(request)


def fake_bulk(request) -> api_pb2.BulkSimResult:

    result = api_pb2.BulkSimResult()
    result.baseline.candidate_index = -1
    result.baseline.dps_metrics.avg = 1000.0
    for c in request.candidates:
        row = result.top_results.add()
        row.candidate_index = c.index
        row.dps_metrics.avg = 1000.0 + 10 * c.index
        row.paired_error_to_baseline = 0.5
    return result


def run_with(tmp_path, request, server):

    (tmp_path / "addon" / "data").mkdir(parents=True)

    done = {}

    run = service.SimRun(
        request, None, False, 1000, tmp_path / "addon",
        finished=lambda rec, err: done.update(rec=rec, err=err),
        server_factory=lambda: server,
        store_path=tmp_path / "sim_results.json",
        installer=lambda progress=None: None,
    )
    run.run()
    return done


def test_a_run_stores_the_result_and_writes_the_addon_file(tmp_path):

    template = catalog.template(RET)

    server = FakeServer()

    done = run_with(tmp_path, request_for(template), server)

    assert done["err"] == ""
    assert done["rec"]["fingerprint"] == "f1" and done["rec"]["template"] == RET
    assert server.stopped
    assert "Testa-Realm" in results.load_store(tmp_path / "sim_results.json")
    assert (tmp_path / "addon" / "data" / results.FILE_NAME).exists()

    # Phase 3: die Gegenstandstabelle liegt neben den Ergebnissen und geht mit ins Addon
    table = sim_items.load(tmp_path / "sim_items.json")
    assert table["classes"] == ["PALADIN"] and "1001" in table["items"]
    text = (tmp_path / "addon" / "data" / results.FILE_NAME).read_text(encoding="utf-8")
    assert '["items"]' in text and "Strength=12" in text


def test_a_run_lands_in_the_history_with_gear_talents_and_damage(tmp_path):

    from core.sim import history

    template = catalog.template(RET)
    server = FakeServer()

    done = run_with(tmp_path, request_for(template), server)

    assert done["err"] == ""
    runs = history.read(tmp_path / "sim_history.json")["Testa-Realm"]
    assert len(runs) == 1
    run = runs[0]
    # Schaden im Mittel aus einem eigenen, einfachen Sim derselben Rechnung
    assert server.raid_request.raid.parties[0].players[0].talents_string == run["talents"]
    assert run["metrics"]["dps"] == {"avg": 512.3, "se": round(40.0 / 1000 ** 0.5, 1)}
    assert "tps" not in run["metrics"]                 # Vergeltung: nur Schaden gewichtet
    # womit gerechnet wurde - mit Verzauberung und dem, was wowsims nicht kennt
    head = run["gearRows"][0]
    assert head["slot"] == "HeadSlot" and head["name"] == "Helm" and head["enchant"] == 7
    assert head["enchantName"] == "Glanz"
    feet = [r for r in run["gearRows"] if r["slot"] == "FeetSlot"][0]
    assert feet["known"] is False and "name" not in feet
    assert run["gearStrings"]["FeetSlot"].startswith("item:4242")
    assert run["talentText"].startswith("Heilig") and run["talentRanks"]
    assert run["fightText"].startswith("3 min")
    assert run["stats"]["plain"] == {"Strength": 300.0} and run["stats"]["final"] == {"Strength": 400.0}


def test_without_a_damage_measurement_there_is_no_zero(tmp_path):

    from core.sim import history

    done = run_with(tmp_path, request_for(catalog.template(RET)), FakeServer(fail_raid="kaputt"))

    assert done["err"] == ""                           # die Gewichte gelten trotzdem
    run = history.read(tmp_path / "sim_history.json")["Testa-Realm"][0]
    assert "metrics" not in run and "stats" not in run
    assert any("Schaden im Mittel nicht gemessen" in w for w in run["warnings"])


def test_a_replay_goes_to_the_history_only(tmp_path):

    import dataclasses

    from core.sim import history

    template = catalog.template(RET)
    first = run_with(tmp_path, request_for(template), FakeServer())
    lua = tmp_path / "addon" / "data" / results.FILE_NAME
    before = (results.load_store(tmp_path / "sim_results.json"), lua.read_text(encoding="utf-8"))

    old = history.read(tmp_path / "sim_history.json")["Testa-Realm"][0]
    req = dataclasses.replace(request_for(template), gear={"HeadSlot": "item:1001:0:0:0:0:0:0:0:60"},
                              fingerprint="alt")
    done = {}
    service.SimRun(req, None, False, 1000, tmp_path / "addon", replay_of=old["id"], label="Eigene Talente",
                   finished=lambda rec, err: done.update(rec=rec, err=err),
                   server_factory=lambda: FakeServer(), store_path=tmp_path / "sim_results.json",
                   installer=lambda progress=None: None).run()

    assert first["err"] == "" and done["err"] == ""
    runs = history.read(tmp_path / "sim_history.json")["Testa-Realm"]
    assert [r.get("replayOf") for r in runs] == [old["id"], None]
    assert [r.get("label") for r in runs] == ["Eigene Talente", None]
    assert runs[0]["id"] != old["id"] and "enchant" not in runs[0]["gearRows"][0]
    # Spiel und Speicher bleiben beim echten Ergebnis
    assert results.load_store(tmp_path / "sim_results.json") == before[0]
    assert lua.read_text(encoding="utf-8") == before[1]


def test_results_from_before_the_history_stay_visible(tmp_path):

    from core.sim import history

    old = {"fingerprint": "f0", "at": 5, "title": "Alt", "spec": "SpecRetributionPaladin",
           "gear": {"HeadSlot": 1001}, "ep": {"Strength": 2.0}, "talents": "", "class": "PALADIN"}
    path = tmp_path / "sim_history.json"

    shown = history.load({"Testa-Realm": old}, path)["Testa-Realm"]
    assert len(shown) == 1 and shown[0]["legacy"] and "metrics" not in shown[0]
    assert shown[0]["gearRows"] == [{"slot": "HeadSlot", "id": 1001, "known": None}]
    assert not path.exists()                           # nur gezeigt, nicht geschrieben
    assert history.is_current(shown[0], old)

    # Ein neuer Lauf ersetzt das Ergebnis - der alte bleibt im Verlauf
    (tmp_path / "addon" / "data").mkdir(parents=True)
    results.save_store({"Testa-Realm": old}, tmp_path / "sim_results.json")
    done = {}
    service.SimRun(request_for(catalog.template(RET)), None, False, 1000, tmp_path / "addon",
                   finished=lambda rec, err: done.update(rec=rec, err=err),
                   server_factory=lambda: FakeServer(), store_path=tmp_path / "sim_results.json",
                   installer=lambda progress=None: None).run()
    runs = history.read(path)["Testa-Realm"]
    assert [bool(r.get("legacy")) for r in runs] == [False, True]


def test_history_keeps_at_most_the_limit(tmp_path):

    from core.sim import history

    path = tmp_path / "h.json"
    for i in range(history.LIMIT + 5):
        history.add("A-B", {"id": str(i), "at": i}, path)
    runs = history.read(path)["A-B"]
    assert len(runs) == history.LIMIT and runs[0]["id"] == str(history.LIMIT + 4)


CANDIDATES = [
    {"item": "item:1001:0:0:0:0:0:0:0:60", "slot": "HeadSlot", "clear": ""},
    {"item": "item:1002:0:0:0:0:0:0:0:60", "slot": "MainHandSlot", "clear": "SecondaryHandSlot"},
    {"item": "item:7777:0:0:0:0:0:0:0:60", "slot": "HeadSlot", "clear": ""},
]


class BulkServer(FakeServer):

    def get_json(self, path):
        data = super().get_json(path)
        if data:
            data["items"].append({"id": 1002, "name": "Zweihänder", "type": 13, "handType": 4})
        return data


def test_bulk_measures_candidates_against_the_baseline(tmp_path):

    template = catalog.template(RET)
    server = BulkServer()

    done = run_with(tmp_path, request_for(template, candidates=CANDIDATES), server)

    assert done["err"] == ""
    sent = server.bulk_request
    assert [c.index for c in sent.candidates] == [1, 2]                  # 7777 kennt wowsims nicht
    assert sent.candidates[0].gear.items[0].id == 1001
    assert sent.candidates[1].gear.items[14].id == 1002
    assert sent.candidates[1].gear.items[15].id == 0                      # Zweihand: Schildhand leer
    assert sent.all_results and sent.top_results == 2

    bulk = done["rec"]["bulk"]
    assert bulk["1001:0"] == {"slot": "HeadSlot", "pct": 1.0, "se": 0.05}
    assert bulk["1002:0"]["pct"] == 2.0
    assert any("7777" in w for w in done["rec"]["warnings"])

    text = (tmp_path / "addon" / "data" / results.FILE_NAME).read_text(encoding="utf-8")
    assert '["bulk"]' in text and '["1001:0"]' in text


def test_a_failing_bulk_keeps_the_weights(tmp_path):

    template = catalog.template(RET)

    done = run_with(tmp_path, request_for(template, candidates=CANDIDATES), BulkServer(fail_bulk="kaputt"))

    assert done["err"] == "" and done["rec"]["ep"]
    assert "bulk" not in done["rec"]
    assert any("Bulk-Sim fehlgeschlagen" in w for w in done["rec"]["warnings"])


def test_bulk_only_for_damage_templates(tmp_path):

    tank = next(t for t in catalog.templates() if t.variant == "tank")
    assert not sim_build.is_damage_template(tank)
    assert sim_build.is_damage_template(catalog.template(RET))


def test_candidates_are_read_from_the_request():

    parsed = parse_requests(saved(candidates={
        1: {"item": "item:5:0:0:0:0:0:0:0:60", "slot": "HeadSlot"},
        2: {"item": "item:6", "slot": "MainHandSlot", "clear": "SecondaryHandSlot"},
        3: {"slot": "HeadSlot"},                                             # ohne Gegenstand: weg
    }))
    req = parsed.get("Testa-Realm")

    assert req.candidates == [
        {"item": "item:5:0:0:0:0:0:0:0:60", "slot": "HeadSlot", "clear": ""},
        {"item": "item:6", "slot": "MainHandSlot", "clear": "SecondaryHandSlot"},
    ]


def test_a_failing_sim_reports_and_stores_nothing(tmp_path):

    template = catalog.template(RET)

    done = run_with(tmp_path, request_for(template), FakeServer(fail="kaputt"))

    assert done["rec"] is None and "kaputt" in done["err"]
    assert results.load_store(tmp_path / "sim_results.json") == {}


def test_an_incomplete_request_never_starts_wowsims(tmp_path):

    template = catalog.template(RET)

    def no_server():
        raise AssertionError("darf nicht starten")

    done = {}
    service.SimRun(
        request_for(template, level=59), None, False, 1000, tmp_path,
        finished=lambda rec, err: done.update(rec=rec, err=err),
        server_factory=no_server, store_path=tmp_path / "s.json",
        installer=lambda progress=None: None,
    ).run()

    assert done["rec"] is None and "60" in done["err"]


def test_stale_means_the_gear_changed():

    template = catalog.template(RET)

    req = request_for(template)

    assert not service.stale(req, {"fingerprint": "f1"})
    assert service.stale(req, {"fingerprint": "alt"})
    assert not service.stale(req, None)


# --------------------------------------------------
# wowsims selbst
# --------------------------------------------------

def test_every_release_asset_has_a_pinned_checksum():

    for system in ("Windows", "Linux", "Darwin"):
        for machine in ("x86_64", "arm64"):
            name = wowsims.asset_name(system, machine)
            assert name in wowsims.CHECKSUMS
            assert len(wowsims.CHECKSUMS[name]) == 64

    assert wowsims.asset_name("Linux", "i686") is None


def test_announce_does_nothing_where_wowsims_cannot_run(tmp_path, monkeypatch):

    (tmp_path / "data").mkdir()

    monkeypatch.setattr(wowsims, "supported", lambda: False)

    assert not service.announce(tmp_path)
    assert not (tmp_path / "data" / results.FILE_NAME).exists()


# --------------------------------------------------
# Seite (offscreen)
# --------------------------------------------------

def test_page_lists_requests_shows_results_and_marks_stale():

    import os
    import types

    pytest.importorskip("PySide6")

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])

    from gui.theme.theme_manager import init_theme

    try:
        init_theme(types.SimpleNamespace(data={}, save=lambda: None))
    except Exception:
        pass

    from gui.pages.sim import SimPage, ratio_text

    manager = types.SimpleNamespace(state=types.SimpleNamespace(wow_path="/wow", addon_path=None))

    page = SimPage(manager)

    assert page.stack.currentIndex() == 0          # noch nichts gelesen: Leerzustand

    # Noch kein Sim: die Charakteransicht zeigt die Ausrüstung aus der Anfrage
    fresh = request_for(catalog.template(RET), items={"HeadSlot": {"name": "Kopf aus dem Spiel", "quality": 3}})
    page._on_loaded(service.SimOverview([fresh], {}))
    assert page.doll.tiles["HeadSlot"].name.text() == "Kopf aus dem Spiel"
    assert "kennt wowsims nicht" not in page.doll.tiles["FeetSlot"].name.text()
    assert "Noch kein Sim" in page.doll.foot.text()

    template = catalog.template(RET)

    req = request_for(template)

    record = {"fingerprint": "alt", "at": 1, "title": template.title, "iterations": 5000,
              "ref": "AttackPower", "ratios": [1, 0, 0, 0, 0, 0],
              "ep": {"Strength": 2.5, "AttackPower": 1.0}, "se": {"Strength": 0.01},
              "warnings": [], "wowsims": "v1.0.74"}

    page._on_loaded(service.SimOverview([req], {"Testa-Realm": record}))

    assert page.stack.currentIndex() == 1
    assert page.tree.topLevelItemCount() == 1
    assert page.tree.topLevelItem(0).text(1) == "Paladin"
    assert page.tree.topLevelItem(0).text(3) == "veraltet"
    assert page.template_box.count() > 1 and page.template_box.itemData(0) is None
    assert page.template_box.itemText(0).startswith("Automatisch: " + template.title)
    assert page.start_button.isEnabled()
    assert page.weights.topLevelItem(0).text(0) == "Stärke"
    assert "neu rechnen" in page.result_head.text()
    assert ratio_text([0, 0, 0.6, 0, 1.15, 0]) == "Bedrohung × 0.6 + Tankgefahr (TMI) × 1.15"

    # 1.5.0: Art des Kampfes - eigener Kampf zeigt die Felder, startet mit den
    # Werten der Vorlage und gibt sie an den Sim weiter.
    assert page.fight_line.text().startswith("Kampf: 3 min")
    assert "\nVorlage: " + template.title in page.fight_line.text()
    assert page.custom_fight() is None and page.custom.isHidden()
    page.kind_box.setCurrentIndex(page.kind_box.findData("custom"))
    assert not page.custom.isHidden()
    f = page.custom_fight()
    assert f is not None and f.level == 63 and f.raid_buffs
    page.custom.level_box.setCurrentIndex(page.custom.level_box.findData(62))
    before = len(f.picks)
    page.custom._owners["DRUID"].click()
    f = page.custom_fight()
    assert f.level == 62 and "raid.markOfTheWild" not in f.picks and len(f.picks) < before
    assert "Stufe 62" in page.fight_line.text()
    page.kind_box.setCurrentIndex(page.kind_box.findData("solo"))
    assert page.custom_fight() is None and "Stufe 60" in page.fight_line.text()
    page.kind_box.setCurrentIndex(page.kind_box.findData("raid"))

    # Erst ab Stufe 60: darunter und mit unbekannter Stufe ist die Seite gesperrt.
    page._on_loaded(service.SimOverview([request_for(template, level=59)], {}))

    assert page.stack.currentIndex() == 0 and "Stufe 60" in page.empty.title.text()

    page._on_loaded(service.SimOverview([request_for(template, level=None)], {}))

    assert page.stack.currentIndex() == 0 and "Stufe 60" in page.empty.title.text()

    # Ein 60er ohne Anfrage (abgelehnt) steht da, ein 59er daneben nicht.
    off = SimRequest(key="Zweit-Realm", enabled=False, level=60)
    page._on_loaded(service.SimOverview([request_for(template, level=59), off], {}))

    assert page.stack.currentIndex() == 1 and page.tree.topLevelItemCount() == 1
    assert page.tree.topLevelItem(0).text(2) == "ausgeschaltet"

    assert app is not None


def test_page_shows_the_history_with_gear_and_replays_older_runs():

    import os
    import types

    pytest.importorskip("PySide6")

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841

    from gui.theme.theme_manager import init_theme

    try:
        init_theme(types.SimpleNamespace(data={}, save=lambda: None))
    except Exception:
        pass

    from gui.pages.sim import SimPage, metric_text

    template = catalog.template(RET)
    req = request_for(template)
    base = {"title": template.title + " (Schlachtzug)", "iterations": 5000, "ref": "AttackPower",
            "ratios": [1, 0, 0, 0, 0, 0], "ep": {"Strength": 2.5, "AttackPower": 1.0}, "se": {},
            "warnings": [], "wowsims": "v1.0.74", "class": "PALADIN", "talents": "", "fightText": "3 min · 1 Ziel"}
    now = dict(base, id="20-f1", at=20, fingerprint="f1", metrics={"dps": {"avg": 1234.5, "se": 2.0}},
               gearRows=[{"slot": "HeadSlot", "id": 1001, "known": True, "name": "Helm", "enchant": 7,
                          "enchantName": "Glanz", "ilvl": 63},
                         {"slot": "LegsSlot", "id": 1002, "known": True, "name": "Legs", "ilvl": 60,
                          "game": {"name": "Beinschienen des Spiels", "quality": 4, "enchant": "+8 Ausdauer"}}],
               stats={"plain": {"Strength": 300.0}, "final": {"Strength": 400.0}, "pct": {"MeleeCritPercent": 5.5},
                      "sets": []},
               gearStrings={"HeadSlot": "item:1001:7:0:0:0:0:0:0:60"}, talentRanks={"1": 1})
    older = dict(base, id="10-f0", at=10, fingerprint="f0",
                 gearRows=[{"slot": "HeadSlot", "id": 1001, "known": True, "name": "Helm"},
                           {"slot": "FeetSlot", "id": 4242, "known": False}],
                 gearStrings={"HeadSlot": "item:1001:0:0:0:0:0:0:0:60"}, talentRanks={"1": 1})
    legacy = dict(base, id="5-x", at=5, fingerprint="x", legacy=True,
                  gearRows=[{"slot": "HeadSlot", "id": 1001, "known": None}])
    store = {"Testa-Realm": {"fingerprint": "f1", "at": 20}}

    page = SimPage(types.SimpleNamespace(state=types.SimpleNamespace(wow_path="/wow", addon_path=None)))
    page._on_loaded(service.SimOverview([req], store, runs={"Testa-Realm": [now, older, legacy]},
                                        names={1001: "Helm der Probe"},
                                        items={"items": {"1002": "2|7|0||||Strength=10,Stamina=4"}}))

    assert page.runs.topLevelItemCount() == 3
    first = page.runs.topLevelItem(0)
    assert first.text(2) == "1.234,5" and first.font(0).bold()          # steht im Spiel
    assert page.runs.topLevelItem(2).text(2) == "–"                      # nicht gemessen, nicht 0
    assert "Schaden pro Sekunde: 1.234,5 ± 2,0" in page.result_head.text()
    assert "steht im Spiel" in page.result_head.text()
    assert page.gear.topLevelItem(0).text(1) == "Helm der Probe"          # deutscher Name aus dem Bestand
    assert page.gear.topLevelItem(0).text(3) == "Glanz"
    assert not page.replay_button.isEnabled()                            # angelegte Ausrüstung

    # 1.5.0: Charakteransicht - das Spiel vor dem Bestand vor wowsims, Wert mit Rechenweg
    from gui.theme.wow_colors import QUALITY_TEXT

    assert page.views.currentIndex() == 4                                # erste Ansicht
    legs = page.doll.tiles["LegsSlot"]
    assert legs.name.text() == "Beinschienen des Spiels"
    assert legs.name._color == QUALITY_TEXT[4]
    assert legs.sub.text() == "Stufe 60 · +8 Ausdauer"
    assert legs.value.text() == "25,0"                # 10 Stärke × 2,5
    assert "Stärke: 10 × 2,50 = 25,0" in legs.toolTip() and "Ohne Gewicht im Sim: Ausdauer" in legs.toolTip()
    head = page.doll.tiles["HeadSlot"]
    assert head.name.text() == "Helm der Probe" and head.value.text() == "" and head.value.isHidden()
    assert "Kein Wert" in head.toolTip()                                  # Tabelle kennt ihn nicht
    assert page.doll.tiles["FeetSlot"].name.text() == "leer"
    assert page.hero.main.value.text() == "1.234,5" and page.hero.main.note.text() == "± 2,0"
    # 1.8.0: vor 1.8.0 gerechnet - es steht da, warum nichts da ist, keine leere Tabelle.
    assert page.ability_card.isHidden() and "1.8.0" in page.ability_empty.label.text()
    assert page.timeline_card.isHidden() and "nicht gespeichert" in page.timeline_empty.label.text()
    texts = [label.text() for label in page.doll._stat_labels]
    assert "Stärke" in texts and "300" in texts and "400" in texts and "5,5 %" in texts

    page.runs.setCurrentItem(page.runs.topLevelItem(1))
    assert "Älterer Lauf" in page.result_head.text()
    assert "nicht gemessen" in page.result_head.text()
    assert "kennt wowsims nicht" in page.gear.topLevelItem(1).text(1)
    assert page.replay_button.isEnabled()
    replay = page._replay_request()
    assert replay.gear == older["gearStrings"] and replay.talents == {1: 1} and replay.fingerprint == "f0"
    assert replay.candidates == []

    page.runs.setCurrentItem(page.runs.topLevelItem(2))
    assert "vor Companion 1.5.0" in page.result_head.text()
    assert page.gear.topLevelItem(0).text(3) == "nicht gemerkt"
    assert not page.replay_button.isEnabled()

    page.view_switch.setValue(2)
    assert page.views.currentIndex() == 2
    assert page.talents_text.text().startswith("ohne Talente")
    assert metric_text({}, "dps") == "" and metric_text({"dps": {"avg": 0.0}}, "dps") == "0,0"


def test_page_shows_talents_and_sims_with_changed_ones():

    import os
    import types

    pytest.importorskip("PySide6")

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841

    from gui.theme.theme_manager import init_theme

    try:
        init_theme(types.SimpleNamespace(data={}, save=lambda: None))
    except Exception:
        pass

    from PySide6.QtCore import Qt

    from core.sim import talents as T
    from gui.pages.sim import SimPage

    template = catalog.template(RET)
    trees = T.trees("paladin")
    first = trees[0][0]
    req = request_for(template, talent_info={first.definition: {"name": "Göttliche Stärke", "text": "Mehr Stärke."}})
    run = {"id": "20-f1", "at": 20, "fingerprint": "f1", "title": template.title, "iterations": 5000,
           "class": "PALADIN", "talents": template.talents, "talentText": "Vergeltung",
           "gearStrings": dict(req.gear), "talentRanks": {str(k): v for k, v in ranks_of(template).items()},
           "gearRows": [], "ep": {}, "se": {}, "ratios": [], "ref": "AttackPower", "warnings": []}
    run["metrics"] = {"dps": {"avg": 834.0, "se": 1.0}}
    own = dict(run, id="30-w", at=30, replayOf="20-f1", label="Eigene Talente",
               talentText="Heilig 5 · Vergeltung 46", metrics={"dps": {"avg": 835.9, "se": 1.0}})

    page = SimPage(types.SimpleNamespace(state=types.SimpleNamespace(wow_path="/wow", addon_path=None)))
    page._on_loaded(service.SimOverview([req], {"Testa-Realm": {"fingerprint": "f1", "at": 20}},
                                        runs={"Testa-Realm": [own, run]}))

    # Die Auswahl nennt den Schwerpunkt der Vorlage, darunter steht, womit gerechnet wird.
    assert "Gerechnet wird mit deinen Talenten (Heilig 14 · Schutz 6 · Vergeltung 31)" in page.fight_line.text()
    assert "gebaut ist sie für" in page.fight_line.text()
    assert page.template_box.itemData(1, Qt.ToolTipRole).startswith("Gebaut für ")
    assert page.runs.topLevelItem(0).text(1) == "Eigene Talente: Heilig 5 · Vergeltung 46"
    assert "Eigene Talente: Heilig 5 · Vergeltung 46 – die Vorlage gibt nur Drehung" in page.result_head.text()
    assert "Gegenüber dem Ausgangslauf: +1,9 ± 1,4" in page.result_head.text()
    assert "kein messbarer Unterschied" in page.result_head.text()
    page.runs.setCurrentItem(page.runs.topLevelItem(1))
    page.view_switch.setValue(2)
    editor = page.talent_editor

    assert editor.cls == "paladin" and editor.points == catalog._digits("paladin", template.talents)
    assert editor.head.text().startswith("51 von 51 Punkten")
    assert editor.titles[2].text().startswith("VERGELTUNG")
    assert editor.views[0].names[0] == "Göttliche Stärke"                 # aus dem Spiel
    assert editor.views[0].names[1] == trees[0][1].english                 # sonst wowsims
    assert "Englisch aus wowsims" in editor.note.text()
    assert "Mehr Stärke." in editor.views[0].tips[0] and "Rang 1" in editor.views[0].tips[0]
    assert "Vorlage für diese Talente" in editor.head.text()
    assert not editor.reset_button.isEnabled() and editor.sim_button.isEnabled()

    # Alle 51 verteilt: kein Punkt mehr, erst einen nehmen
    ti, i = next((ti, i) for ti, tr in enumerate(trees) for i, t in enumerate(tr)
                 if editor.points[ti][i] and T.can_remove("paladin", editor.points, ti, i)[0])
    editor._on_change(ti, i, -1)
    assert editor.head.text().startswith("50 von 51") and "1 weniger als im Lauf" in editor.head.text()
    assert editor.reset_button.isEnabled()
    locked = next(j for j, t in enumerate(trees[0]) if t.row == 6)
    before = editor.points
    editor._on_change(0, locked, 1)
    assert editor.points is before and "Punkte in den Reihen darüber" in editor.note.text()

    launched = {}
    page._launch = lambda r, replay_of="", label="": launched.update(req=r, replay_of=replay_of, label=label)
    editor.sim_button.click()
    assert launched["label"] == "Eigene Talente" and launched["replay_of"] == "20-f1"
    assert launched["req"].talents == editor.ranks() and launched["req"].gear == run["gearStrings"]
    assert launched["req"].candidates == [] and launched["req"].fingerprint == ""

    editor.reset()
    assert editor.points == editor.base and not editor.reset_button.isEnabled()
    editor.clear()
    assert editor.head.text().startswith("0 von 51") and not editor.sim_button.isEnabled()

    from gui.pages.sim import compare_line

    assert "weniger Schaden" in compare_line({"metrics": {"dps": {"avg": 700.0, "se": 1.0}}},
                                             {"metrics": {"dps": {"avg": 834.0, "se": 1.0}}})
    assert compare_line({"metrics": {}}, {"metrics": {"dps": {"avg": 1.0}}}) == ""   # nicht gemessen, keine 0


# --------------------------------------------------
# 1.5.0: Begleiter, Munition und Köcher des Jägers
# --------------------------------------------------

MM = "TestHunter__0__default__Default__raid"
PETS = "TestHunterPets__0__turret__Default__raid"


def hunter_request(template, hunter, lone_wolf: bool | None = None):
    from core.sim import talents as T

    ranks = ranks_of(template)
    if lone_wolf is not None:
        for tree in T.trees("hunter"):
            for t in tree:
                if t.english == "Lone Wolf":
                    if lone_wolf:
                        ranks[t.definition] = 1
                    else:
                        ranks.pop(t.definition, None)
    return request_for(template, class_token="HUNTER", talents=ranks, hunter=hunter)


def hunter_options(built):
    return built.request.player.hunter.options.class_options


def test_hunter_info_is_read_but_only_what_the_game_answered():

    reqs = parse_requests(saved(**{"class": "HUNTER", "hunter": {
        "pet": {"f": "Cat", "n": "Katze", "away": True}, "ammo": 18042, "ammoN": "Pfeil mit Thoriumspitze",
        "quiver": False}}))
    h = reqs.characters[0].hunter
    assert h["pet"] == {"family": "Cat", "name": "Katze", "away": True}
    assert h["ammo"] == 18042 and h["ammoName"] == "Pfeil mit Thoriumspitze"
    assert h["quiver"] is False and "quiverName" not in h            # leer ist nicht unbekannt

    h = parse_requests(saved(**{"class": "HUNTER", "hunter": {}})).characters[0].hunter
    assert h == {"pet": None, "ammo": None, "quiver": None}          # nichts beantwortet: unbekannt
    assert parse_requests(saved()).characters[0].hunter is None       # älteres Addon / kein Jäger


def test_hunter_pet_ammo_and_quiver_come_from_the_game():

    from core.sim.pb import hunter_pb2

    O = hunter_pb2.HunterOptions
    template = catalog.template(MM)
    assert catalog._class_options(template.request).get("petType") in (None, "PetNone")

    # Tier draußen, ohne Einsamer Wolf: die Katze kommt in die Vorlage ohne Tier.
    game = {"pet": {"family": "Cat", "name": "Katze", "away": False}, "ammo": 18042, "quiver": 18714,
            "ammoName": "Pfeil mit Thoriumspitze"}
    built = sim_build.build(hunter_request(template, game, lone_wolf=False), template, fake_db(), 100)
    opts = hunter_options(built)
    assert opts.pet_type == O.Cat and opts.pet_uptime == 1
    assert opts.ammo == O.ThoriumHeadedArrow and opts.quiver_bonus == O.AncientSinewWrappedLamina
    assert built.hunter["pet"] == "Cat"
    assert "mit Katze (wie im Spiel)" in built.hunter["text"]
    assert "Begleiter-Vorlage von wowsims" in built.hunter["text"]  # Tempo nicht aus dem Spiel
    assert "Munition: Pfeil mit Thoriumspitze" in built.hunter["text"]

    # Kein Tier draußen, aber Einsamer Wolf: ohne Tier.
    away = dict(game, pet={"family": "Cat", "name": "Katze", "away": True})
    built = sim_build.build(hunter_request(template, away, lone_wolf=True), template, fake_db(), 100)
    assert hunter_options(built).pet_type == O.PetNone and "Einsamer Wolf" in built.hunter["text"]
    # ... ohne Einsamer Wolf: das zuletzt gesehene.
    built = sim_build.build(hunter_request(template, away, lone_wolf=False), template, fake_db(), 100)
    assert hunter_options(built).pet_type == O.Cat and "zuletzt im Spiel gesehen" in built.hunter["text"]

    # Unbekannte Tierart, Munition und Köcher: gemeldet, nicht ersetzt.
    odd = {"pet": {"family": "", "name": "Drache", "away": False}, "ammo": 11284, "quiver": 4500}
    built = sim_build.build(hunter_request(template, odd, lone_wolf=False), template, fake_db(), 100)
    opts = hunter_options(built)
    assert opts.pet_type == O.PetNone and opts.ammo == O.AmmoNone and opts.quiver_bonus == O.QuiverNone
    assert any("„Drache“ kennt wowsims nicht" in w for w in built.warnings)
    assert any("Gegenstand 11284" in w for w in built.warnings)
    assert any("Gegenstand 4500" in w for w in built.warnings)

    # Leerer Munitionsplatz ist keine Munition, keine Angabe lässt die Vorlage stehen.
    built = sim_build.build(hunter_request(template, {"pet": None, "ammo": False, "quiver": None}, lone_wolf=False),
                            template, fake_db(), 100)
    opts = hunter_options(built)
    assert opts.ammo == O.AmmoNone and opts.quiver_bonus == O.AncientSinewWrappedLamina
    assert "Munition: keine angelegt" in built.hunter["text"]
    assert "im Spiel noch kein Tier gesehen" in built.hunter["text"]

    # Älteres Addon: alles wie die Vorlage, und das steht dabei.
    built = sim_build.build(hunter_request(template, None), template, fake_db(), 100)
    assert hunter_options(built).ammo == O.ThoriumHeadedArrow
    assert "WeintCodex ab 1.1.23.0" in built.hunter["text"]

    # Selbst gewählt schlägt das Spiel.
    built = sim_build.build(hunter_request(template, game, lone_wolf=False), template, fake_db(), 100, pet="none")
    assert hunter_options(built).pet_type == O.PetNone and "keiner (selbst gewählt)" in built.hunter["text"]
    built = sim_build.build(hunter_request(template, game, lone_wolf=False), template, fake_db(), 100, pet="Wolf")
    assert hunter_options(built).pet_type == O.Wolf and "mit Wolf (selbst gewählt)" in built.hunter["text"]

    # Begleiter-Vorlage: Munition aus dem Spiel, ihr eigenes Tempo bleibt.
    pets = catalog.template(PETS)
    built = sim_build.build(hunter_request(pets, game, lone_wolf=False), pets, fake_db(), 100)
    opts = hunter_options(built)
    assert opts.pet_type == O.Cat and opts.ammo == O.ThoriumHeadedArrow
    assert "Begleiter-Vorlage von wowsims" not in built.hunter["text"]

    # Andere Klassen bleiben unberührt.
    ret = catalog.template(RET)
    assert sim_build.build(request_for(ret), ret, fake_db(), 100).hunter is None


def test_hunter_choice_is_remembered_in_the_history(tmp_path):

    template = catalog.template(MM)
    game = {"pet": {"family": "Cat", "name": "Katze", "away": False}, "ammo": 18042, "quiver": False}
    req = hunter_request(template, game, lone_wolf=False)
    (tmp_path / "addon" / "data").mkdir(parents=True)
    done = {}
    run = service.SimRun(req, MM, False, 1000, tmp_path / "addon", pet="game",
                         finished=lambda rec, err: done.update(rec=rec, err=err),
                         server_factory=lambda: FakeServer(), store_path=tmp_path / "sim_results.json",
                         installer=lambda progress=None: None)
    run.run()
    assert done["err"] == ""
    assert done["rec"]["hunter"]["pet"] == "Cat"
    from core.sim import history

    item = history.read(history.path_next_to(tmp_path / "sim_results.json"))["Testa-Realm"][0]
    assert "mit Katze (wie im Spiel)" in item["hunter"]["text"]


def test_page_offers_the_pet_only_to_hunters_and_says_what_it_uses():

    import os
    import types

    pytest.importorskip("PySide6")

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841

    from gui.theme.theme_manager import init_theme

    try:
        init_theme(types.SimpleNamespace(data={}, save=lambda: None))
    except Exception:
        pass

    from gui.pages.sim import SimPage

    template = catalog.template(MM)
    game = {"pet": {"family": "Cat", "name": "Katze", "away": False}, "ammo": 18042, "quiver": False,
            "ammoName": "Pfeil mit Thoriumspitze"}
    req = hunter_request(template, game, lone_wolf=False)
    page = SimPage(types.SimpleNamespace(state=types.SimpleNamespace(wow_path="/wow", addon_path=None)))
    page._on_loaded(service.SimOverview([req], {}))
    page._update_buttons()

    assert not page.pet_box.isHidden()
    assert "Begleiter: mit Katze (wie im Spiel)" in page.fight_line.text()
    assert "Munition: Pfeil mit Thoriumspitze" in page.fight_line.text()
    assert "Köcher: keine angelegt" in page.fight_line.text()
    page.pet_box.setCurrentIndex(page.pet_box.findData("none"))
    assert "Begleiter: keiner (selbst gewählt)" in page.fight_line.text()

    ret = catalog.template(RET)
    page._on_loaded(service.SimOverview([request_for(ret)], {}))
    page._update_buttons()
    assert page.pet_box.isHidden()
    assert "Begleiter:" not in page.fight_line.text()


# --------------------------------------------------
# 1.6.0: im Spiel bereitgelegt (Codex ab 1.1.24.0, `asked`)
# --------------------------------------------------

from core.sim import watch as sim_watch  # noqa: E402


class _Config:
    def __init__(self, data=None):
        self.data = dict(data or {})


def test_asked_is_read_and_missing_or_zero_is_none():

    assert parse_requests(saved(asked=1700)).get("Testa-Realm").asked == 1700
    assert parse_requests(saved()).get("Testa-Realm").asked is None
    assert parse_requests(saved(asked=0)).get("Testa-Realm").asked is None
    assert parse_requests(saved(asked="x")).get("Testa-Realm").asked is None


def test_only_a_new_button_press_is_announced_not_every_request():

    plain = parse_requests(saved()).characters
    # Eine Anfrage ohne Knopfdruck (Abmelden, Teilewechsel): keine Meldung.
    assert sim_watch.due(plain, {}) == []

    asked = parse_requests(saved(asked=1700)).characters
    due = sim_watch.due(asked, {})
    assert [r.key for r in due] == ["Testa-Realm"]

    seen = sim_watch.mark({}, due)
    assert seen == {"Testa-Realm": 1700}
    # Derselbe Knopfdruck nur einmal ...
    assert sim_watch.due(asked, seen) == []
    # ... ein neuer wieder.
    assert [r.key for r in sim_watch.due(parse_requests(saved(asked=1800)).characters, seen)] == ["Testa-Realm"]


def test_switched_off_or_low_level_is_never_announced():

    low = parse_requests(saved(asked=1700, level=59)).characters
    assert sim_watch.due(low, {}) == []

    data = saved(asked=1700)
    data["sim"]["Testa-Realm"]["enabled"] = False
    assert sim_watch.due(parse_requests(data).characters, {}) == []


def test_message_says_what_is_missing_instead_of_offering_a_run():

    ok = parse_requests(saved(asked=1700)).get("Testa-Realm")
    text, ready = sim_watch.message(ok)
    assert ready and "Testa" in text and "Realm" in text

    broken = parse_requests(saved(asked=1700, unknown={1: "HeadSlot"})).get("Testa-Realm")
    text, ready = sim_watch.message(broken)
    assert not ready and "unvollständig" in text


def test_auto_run_is_off_by_default():

    assert sim_watch.auto_run(_Config()) is False
    assert sim_watch.auto_run(_Config({sim_watch.AUTO_KEY: True})) is True
    assert sim_watch.seen_of(_Config({sim_watch.SEEN_KEY: "kaputt"})) == {}


def test_hunter_reaches_the_addon_file():

    rec = {"fingerprint": "f1", "at": 1, "ep": {}, "hunter": {"pet": "cat", "text": "Katze"}}
    assert results._for_addon(rec)["hunter"] == {"pet": "cat", "text": "Katze"}
    assert "hunter" not in results._for_addon({"fingerprint": "f1"})


def test_page_starts_a_sim_for_a_request_from_a_message(monkeypatch):

    import os
    import types

    pytest.importorskip("PySide6")

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841

    from gui.pages import sim as sim_page

    started = []

    class FakeRun:
        def __init__(self, req, template, *args, **kwargs):
            started.append((req.key, template))

        def start(self):
            pass

    monkeypatch.setattr(sim_page.service, "SimRun", FakeRun)
    monkeypatch.setattr(sim_page.wowsims, "supported", lambda: True)

    config = _Config()
    config.save = lambda: None
    manager = types.SimpleNamespace(state=types.SimpleNamespace(wow_path="/wow", addon_path=None), config=config)

    page = sim_page.SimPage(manager)

    other = request_for(catalog.template(RET), key="Zweit-Realm")
    broken = request_for(catalog.template(RET), key="Kaputt-Realm", unknown=["HeadSlot"])
    req = request_for(catalog.template(RET))
    page.loader.result = service.SimOverview([other, req, broken], {})
    page._on_loaded(page.loader.result)

    # Unvollständig: kein Start, aber ausgewählt.
    assert page.start_for("Kaputt-Realm") is False and started == []
    assert page._selected_key() == "Kaputt-Realm"
    # Bereit: genau dieser Charakter, mit der Vorlage der Seite.
    assert page.start_for("Testa-Realm") is True
    assert started == [("Testa-Realm", page.template_box.currentData())]
    # Läuft schon einer: kein zweiter.
    assert page.start_for("Zweit-Realm") is False
    # Unbekannt: nichts.
    page.run = None
    assert page.start_for("Niemand-Realm") is False

    # Der Haken wird gemerkt, ab Werk aus.
    assert page.auto_box.isChecked() is False
    page.auto_box.setChecked(True)
    assert config.data[sim_watch.AUTO_KEY] is True


def test_window_announces_a_button_press_once_and_offers_to_run(monkeypatch):

    import os
    import types

    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from gui.main_window import MainWindow

    saves, toasts, tray, opened = [], [], [], []

    class Toast:
        def __init__(self):
            self.actionTriggered = types.SimpleNamespace(connect=lambda fn: opened.append(fn))

    config = _Config()
    config.save = lambda: saves.append(dict(config.data))
    stub = types.SimpleNamespace(
        manager=types.SimpleNamespace(config=config, logger=None),
        notify=lambda text, variant="ok", action="": toasts.append((text, variant, action)) or Toast(),
        _announce_in_tray=tray.append,
        _ensure_page=lambda page_id: None,
        _open_sim_page=lambda key, run=False: None,
    )
    data = service.SimOverview([request_for(catalog.template(RET), asked=1700, enabled=True)], {})

    MainWindow._announce_sim(stub, data)
    assert len(toasts) == 1 and toasts[0][2] == "Rechnen" and len(tray) == 1 and len(opened) == 1
    assert config.data[sim_watch.SEEN_KEY] == {"Testa-Realm": 1700} and saves

    # Dieselbe Datei noch einmal gelesen: keine zweite Meldung.
    MainWindow._announce_sim(stub, data)
    assert len(toasts) == 1

    # Mit "sofort rechnen", aber die Seite startet nicht: doch die Frage.
    config.data[sim_watch.AUTO_KEY] = True
    data = service.SimOverview([request_for(catalog.template(RET), asked=1800, enabled=True)], {})
    MainWindow._announce_sim(stub, data)
    assert len(toasts) == 2 and toasts[1][2] == "Rechnen"

    # Seite startet: Meldung ohne Frage.
    stub._ensure_page = lambda page_id: types.SimpleNamespace(start_for=lambda key: True)
    data = service.SimOverview([request_for(catalog.template(RET), asked=1900, enabled=True)], {})
    MainWindow._announce_sim(stub, data)
    assert len(toasts) == 3 and toasts[2][2] == "" and "läuft" in toasts[2][0]


# --------------------------------------------------
# 1.6.0: Sim-Profile je Charakter (Codex ab 1.1.24.0)
# --------------------------------------------------

from core.sim import profiles as sim_profiles  # noqa: E402


def test_tfp_is_read_and_goes_into_the_result():

    assert parse_requests(saved(tfp="t1")).get("Testa-Realm").tfp == "t1"
    assert parse_requests(saved()).get("Testa-Realm").tfp == ""
    assert parse_requests(saved(tfp=5)).get("Testa-Realm").tfp == ""


def test_profiles_put_replace_by_name_and_the_newest_is_the_default():

    a = {"fingerprint": "f1", "tfp": "t1", "at": 1, "ep": {}}
    b = {"fingerprint": "f2", "tfp": "t2", "at": 2, "ep": {}}
    data, store = sim_profiles.put({}, {}, "K", a, "Vergeltung")
    data, store = sim_profiles.put(data, store, "K", b, "Schutz")
    assert [sim_profiles.name_of(r) for r in sim_profiles.of(data, store, "K")] == ["Schutz", "Vergeltung"]
    assert sim_profiles.active_name(store, "K") == "Schutz"
    # gleicher Name (andere Schreibung) ersetzt, nie doppelt
    c = dict(a, at=3)
    data, store = sim_profiles.put(data, store, "K", c, "vergeltung")
    names = [sim_profiles.name_of(r) for r in sim_profiles.of(data, store, "K")]
    assert names == ["vergeltung", "Schutz"]


def test_an_old_result_becomes_a_profile_instead_of_vanishing():

    old = {"fingerprint": "f0", "at": 1, "title": "Vergeltung (Schlachtzug)", "ep": {}}
    store = {"K": old}
    assert [sim_profiles.name_of(r) for r in sim_profiles.of({}, store, "K")] == ["Vergeltung (Schlachtzug)"]
    data, store = sim_profiles.put({}, store, "K", {"fingerprint": "f1", "tfp": "t1", "at": 2}, "Schutz")
    assert len(sim_profiles.of(data, store, "K")) == 2


def test_the_profile_that_applies_follows_the_talents_like_in_codex():

    req = types_request(tfp="t2")
    data, store = sim_profiles.put({}, {}, "K", {"fingerprint": "f1", "tfp": "t1", "at": 1}, "A")
    data, store = sim_profiles.put(data, store, "K", {"fingerprint": "f2", "tfp": "t2", "at": 2}, "B")
    store = sim_profiles.activate(data, store, "K", "A")
    # passt genau eines: dieses, nicht der Standard
    assert sim_profiles.name_of(sim_profiles.for_request(data, store, "K", req)) == "B"
    # passt keines: der Standard
    assert sim_profiles.name_of(sim_profiles.for_request(data, store, "K", types_request(tfp="t9"))) == "A"
    # Talente unbekannt (älteres Addon): der Standard
    assert sim_profiles.name_of(sim_profiles.for_request(data, store, "K", types_request(tfp=""))) == "A"
    # passen mehrere: der Standard, wenn darunter
    data, store = sim_profiles.put(data, store, "K", {"fingerprint": "f3", "tfp": "t2", "at": 3}, "C")
    store = sim_profiles.activate(data, store, "K", "B")
    assert sim_profiles.name_of(sim_profiles.for_request(data, store, "K", req)) == "B"


def types_request(**kw):
    import types

    return types.SimpleNamespace(**kw)


def test_suggest_never_overwrites_a_profile_with_other_talents():

    data, store = sim_profiles.put({}, {}, "K", {"fingerprint": "f1", "tfp": "t1", "at": 1}, "Vergeltung")
    # dieselben Talente: dasselbe Profil (wird ersetzt)
    assert sim_profiles.suggest(data, store, "K", types_request(tfp="t1"), "Vergeltung") == "Vergeltung"
    # andere Talente, gleicher Hauptbaum: durchnummeriert
    assert sim_profiles.suggest(data, store, "K", types_request(tfp="t2"), "Vergeltung") == "Vergeltung 2"
    assert sim_profiles.suggest(data, store, "K", types_request(tfp="t2"), "Schutz") == "Schutz"


def test_rename_and_delete_keep_a_default():

    data, store = sim_profiles.put({}, {}, "K", {"fingerprint": "f1", "tfp": "t1", "at": 1}, "A")
    data, store = sim_profiles.put(data, store, "K", {"fingerprint": "f2", "tfp": "t2", "at": 2}, "B")
    with pytest.raises(ValueError):
        sim_profiles.rename(data, store, "K", "A", "b")
    with pytest.raises(ValueError):
        sim_profiles.rename(data, store, "K", "A", "   ")
    data, store = sim_profiles.rename(data, store, "K", "B", "Zwei")
    assert sim_profiles.active_name(store, "K") == "Zwei"
    data, store = sim_profiles.delete(data, store, "K", "Zwei")
    assert sim_profiles.active_name(store, "K") == "A"
    data, store = sim_profiles.delete(data, store, "K", "A")
    assert "K" not in store and "K" not in data
    with pytest.raises(KeyError):
        sim_profiles.delete(data, store, "K", "A")


def test_the_addon_file_lists_profiles_only_where_there_is_more_than_one():

    a = {"fingerprint": "f1", "tfp": "t1", "at": 1, "ep": {"Strength": 1}, "class": "PALADIN"}
    data, store = sim_profiles.put({}, {}, "K", a, "A")
    text = results.render(store, written_at=0, profiles=data)
    assert '["profiles"]' not in text and '["profile"] = "A"' in text and '["tfp"] = "t1"' in text
    data, store = sim_profiles.put(data, store, "K", dict(a, fingerprint="f2", tfp="t2", at=2), "B")
    text = results.render(store, written_at=0, profiles=data)
    assert '["profiles"]' in text and text.count('["profile"]') == 3


def test_a_run_is_saved_as_a_profile_named_after_the_main_tree(tmp_path):

    template = catalog.template(RET)
    done = run_with(tmp_path, request_for(template, tfp="t1"), FakeServer())
    assert done["err"] == ""
    data = sim_profiles.load(tmp_path / "sim_profiles.json")
    (rec,) = data["Testa-Realm"]
    assert rec["profile"] == service.default_profile_name(request_for(template)) and rec["tfp"] == "t1"
    assert rec["profile"] in ("Heilig", "Schutz", "Vergeltung")
    assert results.load_store(tmp_path / "sim_results.json")["Testa-Realm"]["profile"] == rec["profile"]
    text = (tmp_path / "addon" / "data" / results.FILE_NAME).read_text(encoding="utf-8")
    assert f'["profile"] = "{rec["profile"]}"' in text


def test_page_lists_profiles_and_changes_them(monkeypatch):

    import os
    import types

    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841

    from gui.pages import sim as sim_page

    monkeypatch.setattr(sim_page.wowsims, "supported", lambda: True)
    disk = {"store": {}, "profiles": {}, "written": []}
    monkeypatch.setattr(sim_page.sim_results, "load_store", lambda: dict(disk["store"]))
    monkeypatch.setattr(sim_page.sim_results, "save_store", lambda s: disk.update(store=s))
    monkeypatch.setattr(sim_page.sim_profiles, "load", lambda: dict(disk["profiles"]))
    monkeypatch.setattr(sim_page.sim_profiles, "save", lambda d: disk.update(profiles=d))
    monkeypatch.setattr(sim_page.sim_results, "write_addon_file",
                        lambda path, store, profiles=None: disk["written"].append(profiles) or True)

    template = catalog.template(RET)
    req = request_for(template, tfp="t2")
    a = {"fingerprint": "f1", "tfp": "t1", "at": 1, "ep": {}, "talents": template.talents}
    data, store = sim_profiles.put({}, {}, "Testa-Realm", a, "Vergeltung")
    data, store = sim_profiles.put(data, store, "Testa-Realm", dict(a, fingerprint="f2", tfp="t2", at=2), "Schutz")
    store = sim_profiles.activate(data, store, "Testa-Realm", "Vergeltung")
    disk.update(store=store, profiles=data)

    manager = types.SimpleNamespace(state=types.SimpleNamespace(wow_path="/wow", addon_path="/addon"))
    page = sim_page.SimPage(manager)
    page._on_loaded(service.SimOverview([req], store, profiles=data))

    assert page.profile_card.isVisible() or not page.isVisible()
    rows = {page.profile_tree.topLevelItem(i).text(0): page.profile_tree.topLevelItem(i).text(3)
            for i in range(page.profile_tree.topLevelItemCount())}
    assert rows["Vergeltung"] == "Standard"
    assert "passt zur Skillung" in rows["Schutz"] and "gilt jetzt" in rows["Schutz"]
    # Vorschlag für den nächsten Sim: das Profil mit denselben Talenten
    assert page.profile_box.currentText() == "Schutz"

    # Standard umstellen, umbenennen, löschen - Datei fürs Addon jedes Mal neu
    page.profile_tree.setCurrentItem(page.profile_tree.findItems("Schutz", sim_page.Qt.MatchExactly)[0])
    page._profile_make_default()
    assert sim_profiles.active_name(disk["store"], "Testa-Realm") == "Schutz"
    page.profile_tree.setCurrentItem(page.profile_tree.findItems("Schutz", sim_page.Qt.MatchExactly)[0])
    page._profile_rename("Tank")
    assert sim_profiles.active_name(disk["store"], "Testa-Realm") == "Tank"
    page.profile_tree.setCurrentItem(page.profile_tree.findItems("Tank", sim_page.Qt.MatchExactly)[0])
    page._profile_delete(confirmed=True)
    assert sim_profiles.active_name(disk["store"], "Testa-Realm") == "Vergeltung"
    assert len(disk["written"]) == 3
    assert page.profile_tree.topLevelItemCount() == 1


# --------------------------------------------------
# 1.7.0: fällig ohne Knopf (Codex ab 1.1.29.0) und was sich geändert hat
# --------------------------------------------------

from core.sim import change as sim_change  # noqa: E402


def saved_due(due, **request) -> dict:
    data = saved(**request)
    data["sim"]["Testa-Realm"]["due"] = due
    return data


DUE = {"at": 1700, "why": {1: "gear"}, "slots": {1: "HeadSlot", 2: "Finger0Slot"}}


def test_due_is_read_and_a_broken_one_is_not_a_reason():

    req = parse_requests(saved_due(DUE)).get("Testa-Realm")
    assert req.due == {"at": 1700, "why": ["gear"], "slots": ["HeadSlot", "Finger0Slot"]}

    for broken in (None, "x", {"at": 0, "why": {1: "gear"}}, {"at": 5, "why": {}}, {"why": {1: "gear"}}):
        assert parse_requests(saved_due(broken)).get("Testa-Realm").due is None


def test_due_is_done_only_by_a_newer_sim_of_the_same_request():

    req = parse_requests(saved_due(DUE)).get("Testa-Realm")

    assert sim_change.due_of(req, None) == req.due
    assert sim_change.due_of(req, {"fingerprint": "alt", "at": 9000}) == req.due
    # Gleiche Ausrüstung, aber vor dem Grund gerechnet (neuere wowsims-Fassung): offen.
    assert sim_change.due_of(req, {"fingerprint": "f1", "at": 1600}) == req.due
    assert sim_change.due_of(req, {"fingerprint": "f1", "at": 1700}) is None

    req.enabled = False
    assert sim_change.due_of(req, None) is None
    low = parse_requests(saved_due(DUE, level=59)).get("Testa-Realm")
    assert sim_change.due_of(low, None) is None


def test_due_text_names_slots_and_never_guesses_an_unknown_reason():

    assert sim_change.due_text({"why": ["gear", "talents"], "slots": ["HeadSlot", "Finger0Slot"]}) \
        == "2 Teile gewechselt (Kopf, Finger 1), Talente geändert"
    assert sim_change.due_text({"why": ["gear"], "slots": ["HeadSlot"]}) == "1 Teil gewechselt (Kopf)"
    assert sim_change.due_text({"why": ["mondphase"], "slots": []}) == ""


def test_due_is_announced_once_and_not_on_top_of_the_button():

    chars = parse_requests(saved_due(DUE)).characters
    data = service.SimOverview(chars, {})
    news = sim_watch.due_unseen(data, {})
    assert [r.key for r, _ in news] == ["Testa-Realm"]
    seen = sim_watch.mark_due({}, news)
    assert seen == {"Testa-Realm": 1700} and sim_watch.due_unseen(data, seen) == []

    text, ready = sim_watch.due_message(*news[0])
    assert ready and "neuer Sim empfohlen" in text and "Kopf, Finger 1" in text

    # Danach den Knopf gedrückt: der meldet sich selbst.
    pressed = service.SimOverview(parse_requests(saved_due(DUE, asked=1800)).characters, {})
    assert sim_watch.due_unseen(pressed, {}) == []
    # Ein Knopfdruck von früher deckt den neuen Grund nicht ab.
    earlier = service.SimOverview(parse_requests(saved_due(DUE, asked=1500)).characters, {})
    assert len(sim_watch.due_unseen(earlier, {})) == 1

    assert sim_watch.auto_due(_Config()) is False
    assert sim_watch.auto_due(_Config({sim_watch.AUTO_KEY: True})) is False


def _worn(**gear):
    return SimRequest(key="Testa-Realm", version=1, level=60, enabled=True, fingerprint="neu",
                      gear={k: f"item:{v}" for k, v in gear.items()})


def test_gear_changes_by_slot_and_swapped_rings_are_no_change():

    rec = {"fingerprint": "alt", "at": 1, "gear": {"HeadSlot": 1, "Finger0Slot": 10, "Finger1Slot": 11}}

    assert sim_change.gear_changes(_worn(HeadSlot=1, Finger0Slot=11, Finger1Slot=10), rec) == []

    got = sim_change.gear_changes(_worn(HeadSlot=2, Finger0Slot=11, Finger1Slot=12), rec, names={2: "Helm"})
    assert [(c["slot"], c["before"], c["after"]) for c in got] == [
        ("HeadSlot", "Nummer 1", "Helm"), ("Finger1Slot", "Nummer 10", "Nummer 12")]
    assert sim_change.describe(got).startswith("Kopf: Nummer 1 → Helm")

    # Abgelegt ist leer - ein nicht geladener Platz aber unbekannt.
    req = _worn(Finger0Slot=10, Finger1Slot=11)
    assert [c["after"] for c in sim_change.gear_changes(req, rec)] == [""]
    req.unknown = ["HeadSlot"]
    assert sim_change.gear_changes(req, rec) == []

    # Ohne gemerkte Ausrüstung: keine Aussage, nicht "alles neu".
    assert sim_change.gear_changes(req, {"fingerprint": "alt"}) == []


def test_an_enchant_shows_only_when_the_run_remembers_it():

    rec = {"fingerprint": "alt", "at": 1, "gear": {"HeadSlot": 1}}
    req = SimRequest(key="Testa-Realm", version=1, level=60, enabled=True, fingerprint="neu",
                     gear={"HeadSlot": "item:1:99"})
    assert sim_change.gear_changes(req, rec) == []
    run = {"fingerprint": "alt", "at": 1, "gearStrings": {"HeadSlot": "item:1:7"}}
    got = sim_change.gear_changes(req, rec, run)
    assert [c["kind"] for c in got] == ["detail"] and "Verzauberung" in sim_change.describe(got)


def test_talents_changed_is_unknown_without_talents():

    req = SimRequest(key="Testa-Realm", tfp="t2", talents={1: 2})
    assert sim_change.talents_changed(req, {"tfp": "t1"}) is True
    assert sim_change.talents_changed(req, {"tfp": "t2"}) is False
    assert sim_change.talents_changed(req, {"at": 1}) is None
    assert sim_change.talents_changed(req, {"at": 1}, {"talentRanks": {"1": 2}}) is False


def test_window_announces_a_due_sim_and_runs_it_only_with_its_own_switch(monkeypatch):

    import os
    import types

    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from gui.main_window import MainWindow

    toasts, started, badges = [], [], []

    class Toast:
        def __init__(self):
            self.actionTriggered = types.SimpleNamespace(connect=lambda fn: None)

    config = _Config({sim_watch.AUTO_KEY: True})
    config.save = lambda: None
    page = types.SimpleNamespace(start_for=lambda key: started.append(key) or True)
    stub = types.SimpleNamespace(
        manager=types.SimpleNamespace(config=config, logger=None),
        notify=lambda text, variant="ok", action="": toasts.append((text, action)) or Toast(),
        _announce_in_tray=lambda text: None,
        _ensure_page=lambda page_id: page,
        _open_sim_page=lambda key, run=False: None,
        nav=types.SimpleNamespace(setSimBadge=badges.append),
    )

    def overview(at, store=None):
        req = request_for(catalog.template(RET), enabled=True)
        req.due = {"at": at, "why": ["gear"], "slots": ["HeadSlot"]}
        return service.SimOverview([req], store or {})

    # "Bereitgelegte sofort rechnen" gilt nur dem Knopf.
    MainWindow._announce_sim(stub, overview(1700))
    assert started == [] and toasts[0][1] == "Rechnen" and "Kopf" in toasts[0][0]
    MainWindow._announce_sim(stub, overview(1700))
    assert len(toasts) == 1

    config.data[sim_watch.AUTO_DUE_KEY] = True
    MainWindow._announce_sim(stub, overview(1800))
    assert started == ["Testa-Realm"] and toasts[1][1] == "" and "läuft" in toasts[1][0]

    # Die Zahl verschwindet, sobald gerechnet ist - auch ohne neuen Spielstand.
    stub._sim_loader = types.SimpleNamespace(result=overview(1800))
    MainWindow._mark_sim_due(stub)
    stub._sim_loader.result.store["Testa-Realm"] = {"fingerprint": "f1", "at": 1900}
    MainWindow._mark_sim_due(stub)
    assert badges == [1, 0]


def test_page_shows_what_changed_and_no_longer_claims_everyone_waits(monkeypatch):

    import os
    import types

    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841

    from gui.pages import sim as sim_page

    monkeypatch.setattr(sim_page.wowsims, "supported", lambda: True)

    config = _Config()
    config.save = lambda: None
    manager = types.SimpleNamespace(state=types.SimpleNamespace(wow_path="/wow", addon_path=None), config=config)
    page = sim_page.SimPage(manager)

    req = request_for(catalog.template(RET), enabled=True)
    rec = {"fingerprint": "f1", "at": 1900, "title": "Vergeltung", "gear": {"HeadSlot": 1001, "FeetSlot": 4242}}

    def show(record):
        page.loader.result = service.SimOverview([req], {req.key: record})
        page._on_loaded(page.loader.result)

    show(rec)
    assert page.change_text(req) == "" and not page.change_note.isVisibleTo(page)
    assert "wartet" not in page._title()

    show(dict(rec, fingerprint="alt", gear={"HeadSlot": 7, "FeetSlot": 4242}))
    assert page.tree.topLevelItem(0).text(3) == "veraltet (1 Teil)"
    assert page.change_note.text().startswith("Seit dem letzten Sim geändert. Kopf: Nummer 7")

    req.due = {"at": 2000, "why": ["gear"], "slots": ["HeadSlot"]}
    show(dict(rec, fingerprint="alt", gear={"HeadSlot": 7, "FeetSlot": 4242}))
    assert page.tree.topLevelItem(0).text(3) == "neuer empfohlen"
    assert page.change_note.text().startswith("Neuer Sim empfohlen.") and "fällig" in page._title()

    page.auto_due_box.setChecked(True)
    assert config.data[sim_watch.AUTO_DUE_KEY] is True and sim_watch.AUTO_KEY not in config.data


def test_overview_lists_a_due_sim_from_what_is_already_read():

    import types

    pytest.importorskip("PySide6")

    from gui.pages.overview import OverviewPage

    emitted = []
    req = request_for(catalog.template(RET), enabled=True)
    req.due = {"at": 5, "why": ["gear"], "slots": ["HeadSlot"]}
    stub = types.SimpleNamespace(manager=types.SimpleNamespace(), _open_sim=lambda: emitted.append(1))
    assert OverviewPage._sim_tasks(stub) == []
    stub.manager._sim_loader = types.SimpleNamespace(result=service.SimOverview([req], {}))
    (task,) = OverviewPage._sim_tasks(stub)
    assert "Testa" in task.title and task.detail == "1 Teil gewechselt (Kopf)" and task.action
    task.on_action()
    assert emitted == [1]
