"""
Aus Anfrage (Addon) und Vorlage (wowsims) die StatWeightsRequest bauen.

Der veröffentlichte wowsims-Server trägt **keine** Gegenstandsdatenbank:
er kennt nur, was die Anfrage in `player.database` mitbringt - genau
wie die Weboberfläche von wowsims (ui/sim/proto/gear.ts, toDatabase).
Die Datenbank liefert der Server selbst aus (/forever/assets/database/
db.json und leftover_db.json, derselbe Stand wie das Programm); hier
wird daraus der Auszug gebaut.

Was nicht passt, wird nicht geraten, sondern gemeldet (`warnings`):
ein Gegenstand, den wowsims nicht kennt, fehlt im Sim; eine
Verzauberung, die wowsims nicht kennt, fehlt am Gegenstand.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from google.protobuf import json_format

from core.sim import catalog
from core.sim.pb import api_pb2, common_pb2


# Platzname des Spiels -> ItemSlot von wowsims (proto/common.proto)
SLOTS = {
    "HeadSlot": 0, "NeckSlot": 1, "ShoulderSlot": 2, "BackSlot": 3, "ChestSlot": 4, "WristSlot": 5,
    "HandsSlot": 6, "WaistSlot": 7, "LegsSlot": 8, "FeetSlot": 9, "Finger0Slot": 10, "Finger1Slot": 11,
    "Trinket0Slot": 12, "Trinket1Slot": 13, "MainHandSlot": 14, "SecondaryHandSlot": 15, "RangedSlot": 16,
}

# raceFile des Clients -> Race von wowsims
RACES = {
    "Human": "RaceHuman", "Dwarf": "RaceDwarf", "NightElf": "RaceNightElf", "Gnome": "RaceGnome",
    "Orc": "RaceOrc", "Scourge": "RaceUndead", "Undead": "RaceUndead", "Tauren": "RaceTauren",
    "Troll": "RaceTroll", "BloodElf": "RaceBloodElf",
}

# Berufsschlüssel des Addons -> Profession von wowsims (nur die, die wowsims kennt)
PROFESSIONS = {
    "alchemy": "Alchemy", "blacksmithing": "Blacksmithing", "enchanting": "Enchanting",
    "engineering": "Engineering", "herbalism": "Herbalism", "inscription": "Inscription",
    "leatherworking": "Leatherworking", "mining": "Mining", "skinning": "Skinning", "tailoring": "Tailoring",
}

# Gegenstände, die die Weboberfläche für Buffs/Debuffs mitschickt
# (ui/sim/proto/buff_items.ts): Darkspear, Armor Shatter, Puncture Armor.
BUFF_ITEMS = [12802, 12798, 13204, 13286, 9485]


@dataclass
class ItemDatabase:

    items: dict = field(default_factory=dict)

    enchants: dict = field(default_factory=dict)

    # Alle Zeilen: eine Wirkung kann auf mehreren Plätzen vorkommen (core/sim/enchants.py).
    enchant_rows: list = field(default_factory=list)

    random_suffixes: dict = field(default_factory=dict)

    rand_prop_points: list = field(default_factory=list)

    consumables: list = field(default_factory=list)

    spell_effects: list = field(default_factory=list)

    encounters: list = field(default_factory=list)      # nachgebildete Kämpfe (core/sim/bosses.py)

    @classmethod
    def from_json(cls, main: dict, leftover: dict | None = None) -> "ItemDatabase":
        db = cls()
        for source in (main, leftover or {}):
            for it in source.get("items", []) or []:
                db.items.setdefault(int(it["id"]), it)
            for en in source.get("enchants", []) or []:
                db.enchants.setdefault(int(en["effectId"]), en)
                # Zur Wahl stehen nur Zeilen der Hauptliste: Die Reste führt
                # wowsims für alte Ausrüstung, ohne Fundort - darunter Dinge,
                # die niemand auftragen kann ("Waffe des Felsbeißers (Passiv)").
                if source is main:
                    db.enchant_rows.append(en)
            for rs in source.get("randomSuffixes", []) or []:
                db.random_suffixes.setdefault(int(rs["id"]), rs)
            db.rand_prop_points += source.get("itemEffectRandPropPoints", []) or []
            db.consumables += source.get("consumables", []) or []
            db.spell_effects += source.get("spellEffects", []) or []
            db.encounters += source.get("encounters", []) or []
        return db


@dataclass
class Built:

    request: object = None              # api_pb2.StatWeightsRequest

    template: catalog.Template | None = None

    talents: catalog.TalentResult | None = None

    warnings: list = field(default_factory=list)

    error: str = ""

    race_fallback: bool = False

    fight: object = None                # core/sim/fight.Fight, wenn eigener Kampf

    hunter: dict | None = None          # 1.5.0: {"pet", "text"} - womit der Jäger gerechnet wurde


def parse_item_string(text: str) -> tuple[int, int, int] | None:
    """"item:19019:1900:..." -> (id, enchant, suffix). Feld 8 ist das Zufallssuffix."""

    parts = (text or "").split(":")
    if len(parts) < 2 or parts[0] != "item":
        return None

    def num(i):
        try:
            return int(parts[i]) if i < len(parts) and parts[i] != "" else 0
        except ValueError:
            return 0

    item_id = num(1)
    if item_id <= 0:
        return None
    return item_id, num(2), num(7)


def build(req, template: catalog.Template, db: ItemDatabase, iterations: int, seed: int = 101,
          fight=None, pet: str = "game") -> Built:
    """
    `fight` (core/sim/fight.Fight): eigener Kampf statt dem der Vorlage (1.5.0).
    `pet` (1.5.0, nur Jäger): "game" = Tier wie im Spiel, "none" oder ein
    PetType von wowsims (core/sim/hunter.py).
    """
    out = Built(template=template)

    cls = template.cls
    tal = catalog.talent_string(cls, req.talents or {})
    out.talents = tal
    if tal.unknown:
        out.warnings.append(f"{len(tal.unknown)} Talent(e) kennt wowsims nicht - ohne sie gerechnet.")
    if tal.capped:
        out.warnings.append(f"{len(tal.capped)} Talent(e) über dem Höchstrang - auf den Höchstrang gesetzt.")

    sw = api_pb2.StatWeightsRequest()
    json_format.ParseDict(template.request, sw, ignore_unknown_fields=True)
    player = sw.player

    # Volk
    race = RACES.get(req.race)
    if race:
        player.race = common_pb2.Race.Value(race)
    else:
        out.race_fallback = True
        out.warnings.append(f"Volk „{req.race or 'unbekannt'}“ kennt wowsims nicht - mit dem Volk der Vorlage gerechnet.")

    player.talents_string = tal.string

    # Berufe: die zwei höchsten, die wowsims kennt
    player.profession1 = 0
    player.profession2 = 0
    player.prof1_rank = 0
    player.prof2_rank = 0
    profs = sorted(((PROFESSIONS[k], v.get("rank") or 0) for k, v in (req.professions or {}).items() if k in PROFESSIONS),
                   key=lambda x: -x[1])[:2]
    for i, (name, rank) in enumerate(profs):
        value = common_pb2.Profession.Value(name)
        if i == 0:
            player.profession1, player.prof1_rank = value, int(rank)
        else:
            player.profession2, player.prof2_rank = value, int(rank)

    # Ausrüstung und Auszug der Datenbank
    player.ClearField("equipment")
    player.ClearField("database")
    items = [common_pb2.ItemSpec() for _ in range(17)]
    used_items, used_enchants = [], []
    for slot, text in sorted(req.gear.items()):
        index = SLOTS.get(slot)
        if index is None:
            continue
        parsed = parse_item_string(text)
        if not parsed:
            out.warnings.append(f"{slot}: Gegenstand nicht lesbar.")
            continue
        item_id, enchant, suffix = parsed
        if item_id not in db.items:
            out.warnings.append(f"{slot}: Gegenstand {item_id} kennt wowsims nicht - ohne ihn gerechnet.")
            continue
        spec = items[index]
        spec.id = item_id
        used_items.append(item_id)
        if enchant:
            if enchant in db.enchants:
                spec.enchant = enchant
                used_enchants.append(enchant)
            else:
                out.warnings.append(f"{slot}: Verzauberung {enchant} kennt wowsims nicht - ohne sie gerechnet.")
        if suffix:
            found = suffix if suffix in db.random_suffixes else (-suffix if -suffix in db.random_suffixes else 0)
            if found:
                spec.random_suffix = found
            else:
                out.warnings.append(f"{slot}: Zufallswerte {suffix} kennt wowsims nicht - ohne sie gerechnet.")
    player.equipment.items.extend(items)

    # Manche Vorlagen legen im Kampf eine andere Waffe an. Die hat der
    # Charakter womöglich gar nicht - und wowsims bricht ab ("No item with
    # id"), weil sie nicht in der mitgeschickten Datenbank steht.
    if player.enable_item_swap and any(i.id for i in player.item_swap.items):
        names = [db.items[i.id].get("name") or str(i.id) for i in player.item_swap.items if i.id in db.items]
        player.enable_item_swap = False
        player.ClearField("item_swap")
        out.warnings.append("Die Vorlage wechselt im Kampf die Waffe"
                            + (f" ({', '.join(names)})" if names else "") + " - ohne den Wechsel gerechnet.")

    sdb = player.database
    for item_id in dict.fromkeys(used_items + [i for i in BUFF_ITEMS if i in db.items]):
        json_format.ParseDict(db.items[item_id], sdb.items.add(), ignore_unknown_fields=True)
    for effect in dict.fromkeys(used_enchants):
        json_format.ParseDict(db.enchants[effect], sdb.enchants.add(), ignore_unknown_fields=True)
    for rs in db.random_suffixes.values():
        json_format.ParseDict(rs, sdb.random_suffixes.add(), ignore_unknown_fields=True)
    for rp in db.rand_prop_points:
        json_format.ParseDict(rp, sdb.item_effect_rand_prop_points.add(), ignore_unknown_fields=True)
    # Ohne Verbrauchsgüter bricht der Sim ab ("consumable 0 states no on-use row").
    for co in db.consumables:
        json_format.ParseDict(co, sdb.consumables.add(), ignore_unknown_fields=True)
    for se in db.spell_effects:
        json_format.ParseDict(se, sdb.spell_effects.add(), ignore_unknown_fields=True)

    # 1.5.0: Tier, Munition und Köcher des Jägers aus dem Spiel.
    if cls == "hunter":
        from core.sim import hunter as sim_hunter

        applied = sim_hunter.apply(player.hunter.options.class_options, getattr(req, "hunter", None),
                                   req.talents, pet or sim_hunter.GAME)
        out.warnings.extend(applied.warnings)
        out.hunter = applied.as_dict()

    # 1.5.0: eigener Kampf - vor dem Kopieren in den Schlachtzug der Heiler.
    if fight is not None:
        from core.sim import fight as sim_fight

        out.warnings.extend(sim_fight.apply(sw, fight, player, tank=template.tank or template.variant == "tank",
                                            template=template, encounters=db.encounters))
        out.fight = fight

    # Heiler-Vorlagen tragen einen ganzen Schlachtzug: der Spieler steht darin vorn.
    if sw.HasField("raid") and sw.raid.parties and sw.raid.parties[0].players:
        sw.raid.parties[0].players[0].CopyFrom(player)

    sw.sim_options.iterations = int(iterations)
    sw.sim_options.random_seed = int(seed)
    out.request = sw
    return out


def raid_request(built: Built):
    """
    Dieselbe Rechnung als einfacher Sim (RaidSimRequest): ein Durchgang
    mit allen Durchläufen, ohne Gewichte. Für die Durchschnittswerte im
    Verlauf (1.5.0) und als Grundlage des Bulk-Sims.
    """

    sw = built.request
    rs = api_pb2.RaidSimRequest()
    if sw.HasField("raid") and sw.raid.parties:
        rs.raid.CopyFrom(sw.raid)
    else:
        party = rs.raid.parties.add()
        party.players.add().CopyFrom(sw.player)
        party.buffs.CopyFrom(sw.party_buffs)
        rs.raid.buffs.CopyFrom(sw.raid_buffs)
        rs.raid.debuffs.CopyFrom(sw.debuffs)
        rs.raid.tanks.extend(sw.tanks)
        rs.raid.num_active_parties = 1
    rs.encounter.CopyFrom(sw.encounter)
    rs.sim_options.CopyFrom(sw.sim_options)
    return rs


# --------------------------------------------------
# Phase 4: Bulk-Sim - Kandidaten gegen die Grundausrüstung
# --------------------------------------------------

BULK_MAX = 16          # mehr nimmt die Companion aus einer Anfrage nicht


def candidate_key(item_id: int, suffix: int) -> str:
    """Schlüssel eines Kandidaten im Rückweg: "<Nummer>:<Suffix wie im Link>"."""

    return f"{int(item_id)}:{int(suffix or 0)}"


def is_damage_template(template: catalog.Template) -> bool:
    """Der Bulk-Sim von wowsims ordnet nach Schaden - für Tanks und Heiler sagt er nichts."""

    ratios = list(template.ratios) + [0] * 6
    return bool(ratios[0]) and not any(ratios[1:6]) and not template.tank


@dataclass
class BuiltBulk:

    request: object = None              # api_pb2.BulkSimRequest

    keys: dict = field(default_factory=dict)        # Kandidatennummer -> (Schlüssel, Platz)

    warnings: list = field(default_factory=list)


def build_bulk(built: Built, candidates: list, db: ItemDatabase) -> BuiltBulk:
    """
    Ein Bulk-Sim aus der gerechneten Statgewichts-Anfrage: dieselbe
    Vorlage, derselbe Spieler, je Kandidat die Grundausrüstung mit genau
    einem anderen Gegenstand (und bei einer Zweihandwaffe ohne Schildhand).
    """

    out = BuiltBulk()
    sw = built.request
    player = sw.player
    if sw.HasField("raid") and sw.raid.parties and sw.raid.parties[0].players:
        player = sw.raid.parties[0].players[0]

    rs = raid_request(built)

    bulk = api_pb2.BulkSimRequest()
    bulk.base_request.CopyFrom(rs)
    me = bulk.base_request.raid.parties[0].players[0]
    have = {it.id for it in me.database.items}
    seen = set()
    index = 0
    for cand in candidates[:BULK_MAX]:
        parsed = parse_item_string(cand.get("item", ""))
        slot = SLOTS.get(cand.get("slot", ""))
        if not parsed or slot is None:
            out.warnings.append("Kandidat nicht lesbar - übersprungen.")
            continue
        item_id, enchant, suffix = parsed
        key = candidate_key(item_id, suffix)
        if (key, slot) in seen:
            continue
        seen.add((key, slot))
        if item_id not in db.items:
            out.warnings.append(f"Kandidat {item_id} kennt wowsims nicht - nicht gemessen.")
            continue
        spec = common_pb2.ItemSpec(id=item_id)
        if suffix:
            found = suffix if suffix in db.random_suffixes else (-suffix if -suffix in db.random_suffixes else 0)
            if not found:
                out.warnings.append(f"Kandidat {item_id}: Zufallswerte {suffix} kennt wowsims nicht - nicht gemessen.")
                continue
            spec.random_suffix = found
        if enchant and enchant in db.enchants:
            spec.enchant = enchant
            if enchant not in {e.effect_id for e in me.database.enchants}:
                json_format.ParseDict(db.enchants[enchant], me.database.enchants.add(), ignore_unknown_fields=True)
        if item_id not in have:
            json_format.ParseDict(db.items[item_id], me.database.items.add(), ignore_unknown_fields=True)
            have.add(item_id)
        index += 1
        c = bulk.candidates.add()
        c.index = index
        c.gear.CopyFrom(player.equipment)
        c.gear.items[slot].CopyFrom(spec)
        clear = SLOTS.get(cand.get("clear") or "")
        if clear is not None:
            c.gear.items[clear].Clear()
        out.keys[index] = (key, cand.get("slot", ""))
    bulk.all_results = True
    bulk.top_results = index
    out.request = bulk
    return out
