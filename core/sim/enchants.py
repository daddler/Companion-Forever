"""
Welche Verzauberung bringt am meisten? (1.9.0)

Wunsch: „welche Verzauberungen sind die besten dann?“ - beantwortet durch
Messen, nicht durch eine Liste: für jeden angelegten Gegenstand jede
Verzauberung, die wowsims dafür kennt, im Bulk-Sim gegen genau die
Ausrüstung, die der Charakter trägt. Jede für sich; alles andere bleibt.

Was zur Wahl steht, kommt aus der Datenbank von wowsims; ob eine
Verzauberung auf einen Gegenstand passt, folgt denselben Regeln wie dort
(Art, Waffengattung, Klasse, Beruf). Weggelassen wird nur, was eine andere
derselben Liste in jedem Wert erreicht oder übertrifft - daran ist nichts
zu messen.

Verzauberungen, die wowsims einer späteren Phase des Spiels zuordnet
(`phase` > 1: Zul'Gurub, Ahn'Qiraj, Naxxramas), stehen nicht zur Wahl.
Woher eine kommt (Quest, Ruf, Rezept), steht dabei, soweit wowsims es
führt; was sie kostet, weiß es nicht.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from google.protobuf import json_format

from core.sim import build as sim_build
from core.sim import names
from core.sim import wowsims
from core.sim.pb import api_pb2, common_pb2


class NothingToMeasure(wowsims.SimError):
    """Kein Fehler: Es gibt nichts zu vergleichen."""


# Gegenstandsart -> Plätze (Namen wie in SLOTS)
_TYPES = {
    "ItemTypeHead": ("HeadSlot",), "ItemTypeShoulder": ("ShoulderSlot",), "ItemTypeBack": ("BackSlot",),
    "ItemTypeChest": ("ChestSlot",), "ItemTypeWrist": ("WristSlot",), "ItemTypeHands": ("HandsSlot",),
    "ItemTypeWaist": ("WaistSlot",), "ItemTypeLegs": ("LegsSlot",), "ItemTypeFeet": ("FeetSlot",),
    "ItemTypeFinger": ("Finger0Slot", "Finger1Slot"), "ItemTypeWeapon": ("MainHandSlot", "SecondaryHandSlot"),
    "ItemTypeRanged": ("RangedSlot",),
}

SLOT_ORDER = ("HeadSlot", "ShoulderSlot", "BackSlot", "ChestSlot", "WristSlot", "HandsSlot", "WaistSlot", "LegsSlot",
              "FeetSlot", "Finger0Slot", "Finger1Slot", "MainHandSlot", "SecondaryHandSlot", "RangedSlot")

#
# So genau wird gemessen. Der Bulk-Sim ordnet, bis jeder Unterschied klar
# ist - bei hundert Kandidaten, die sich um Zehntel Prozent unterscheiden,
# dauerte das Minuten. Ein Prozent Fehler je Lauf genügt, weil gepaart
# verglichen wird; der Rest steht als Unsicherheit dabei.
#
TARGET_ERROR = 1.0
MAX_MULTIPLIER = 2

# So weit ist das Spiel (wowsims: CURRENT_PHASE in ui/constants/other.ts).
PHASE = 1

# Unterschiede unter zwei Standardfehlern sind keine (wie überall in der Companion).
SIGMA = 2.0


@dataclass(frozen=True)
class Enchant:

    effect: int

    label: str

    icon: str = ""

    note: str = ""              # Name des Gegenstands oder Zaubers, wenn er nicht schon dasteht

    origin: str = ""            # "Verzauberkunst (Rezept: Ruf)", "Quest", "Handwerk" - "" = unbekannt


@dataclass
class Plan:

    request: object = None

    keys: dict = field(default_factory=dict)        # Nummer -> (Platz, effect)

    slots: dict = field(default_factory=dict)       # Platz -> {"item", "now", "options": [Enchant]}

    metric: str = "dps"


def _enum(value, enum) -> str:
    """Name eines Werts: Die Datenbank führt Zahlen, Tests manchmal Namen."""
    if isinstance(value, str):
        return value
    try:
        return enum.Name(int(value or 0))
    except ValueError:
        return ""


def _types(row: dict) -> set:
    return {_enum(t, common_pb2.ItemType) for t in [row.get("type"), *(row.get("extraTypes") or [])]}


def fits(row: dict, item: dict, slot: str) -> bool:
    """Passt diese Zeile auf diesen Gegenstand? Regeln von wowsims (enchantAppliesToItem)."""

    if not any(slot in _TYPES.get(t, ()) for t in _types(row)):
        return False
    kind = _enum(row.get("enchantType"), common_pb2.EnchantType)
    weapon = _enum(item.get("weaponType"), common_pb2.WeaponType)
    ranged = _enum(item.get("rangedWeaponType"), common_pb2.RangedWeaponType)
    if kind == "EnchantTypeTwoHand" and _enum(item.get("handType"), common_pb2.HandType) != "HandTypeTwoHand":
        return False
    if kind == "EnchantTypeStaff" and weapon != "WeaponTypeStaff":
        return False
    if (kind == "EnchantTypeShield") != (weapon == "WeaponTypeShield"):
        return False
    if (kind == "EnchantTypeOffHand") != (weapon == "WeaponTypeOffHand"):
        return False
    if slot == "RangedSlot":
        return ranged in ("RangedWeaponTypeBow", "RangedWeaponTypeCrossbow", "RangedWeaponTypeGun")
    return True


def usable(row: dict, class_id: int, professions) -> bool:
    allowed = [int(c) if not isinstance(c, str) else common_pb2.Class.Value(c) for c in row.get("classAllowlist") or []]
    if allowed and class_id not in allowed:
        return False
    need = row.get("requiredProfession")
    return not need or _enum(need, common_pb2.Profession) in professions


def _values(row: dict) -> dict:
    """Alle festen Werte einer Zeile, für den Vergleich „in allem mindestens so gut“."""

    unit = row.get("unitStats") or row
    out = {}
    for group in ("stats", "pseudoStats"):
        given = unit.get(group) or {}
        for key, value in given.items() if isinstance(given, dict) else enumerate(given):
            if value:
                out[(group, str(key))] = float(value)
    if row.get("weaponDamage"):
        out[("weapon", "")] = float(row["weaponDamage"])
    return out


def _is_static(row: dict) -> bool:
    kind = row.get("procKind")
    return not kind or str(kind).endswith("None")


def _strongest(rows: list) -> list:
    """Ohne die, die eine andere mit festen Werten überall erreicht oder übertrifft."""

    values = [(r, _values(r)) for r in rows]
    out = []
    for i, (row, mine) in enumerate(values):
        if not _is_static(row):
            out.append(row)
            continue
        if not mine:
            continue                                # nur Wirkungen, die der Sim nicht kennt (Angeln, Reiten ...)
        beaten = any(
            j != i and other and all(other.get(k, 0) >= v for k, v in mine.items()) and (other != mine or j < i)
            for j, (rival, other) in enumerate(values) if _is_static(rival))
        if not beaten:
            out.append(row)
    return out


def label_of(row: dict) -> tuple[str, str]:
    """
    (Text, Name): "Intelligenz +10" sagt mehr als der Name des Zaubers. Steht
    der Wert im Client nur als Platzhalter, bleibt der Name.
    """

    item, spell = int(row.get("itemId") or 0), int(row.get("spellId") or 0)
    text = names.enchant(int(row.get("effectId") or 0))
    name = (item and names.item(item)) or (spell and names.spell(spell)) or ""
    # Interne Namen wie "Gegenstand +INT Bein R1" sagen niemandem etwas.
    english = row.get("name") or ""
    if name.startswith("Gegenstand +"):
        name = english
    if text and "$" not in text:
        return text, name if name and name != text else ""
    return name or english or f"#{row.get('effectId')}", ""


_WAYS = {"quest": "Quest", "rep": "Ruf", "soldBy": "Händler", "crafted": "Handwerk", "drop": "Beute",
         "trainer": "Lehrer"}


def origin_of(row: dict) -> str:
    """
    Woher man sie bekommt, soweit wowsims es führt: beim Gegenstand sein
    Weg, beim Zauber der Verzauberkunst der des Rezepts. Der bequemste
    zuerst; ohne Angabe "".
    """

    ways = {next(iter(s), "") for s in row.get("sources") or []}
    known = [text for key, text in (("trainer", _WAYS["trainer"]), *_WAYS.items()) if key in ways]
    known = list(dict.fromkeys(known))[:2]
    if row.get("itemId"):
        return ", ".join(known)
    return "Verzauberkunst" + (f" (Rezept: {', '.join(known)})" if known else "")


def _icon(row: dict) -> str:
    item, spell = int(row.get("itemId") or 0), int(row.get("spellId") or 0)
    return (item and names.item_icon(item)) or (spell and names.icon(f"s{spell}")) or ""


def _option(row: dict) -> Enchant:
    text, name = label_of(row)
    return Enchant(int(row["effectId"]), text, _icon(row), name, origin_of(row))


def options_for(req, db, slot: str, text: str) -> tuple[dict, int, list] | None:
    """(Gegenstand, jetzige Verzauberung, was in Frage kommt) - None ohne bekannten Gegenstand."""

    from core.sim.items import CLASS_IDS

    parsed = sim_build.parse_item_string(text)
    if not parsed or parsed[0] not in db.items:
        return None
    item = db.items[parsed[0]]
    known = {sim_build.PROFESSIONS[k] for k in (req.professions or {}) if k in sim_build.PROFESSIONS}
    class_id = CLASS_IDS.get(req.class_token.upper(), 0)
    rows = {}
    for row in db.enchant_rows:
        if fits(row, item, slot) and usable(row, class_id, known):
            rows.setdefault(int(row["effectId"]), row)
    chosen = _strongest([r for r in rows.values() if int(r.get("phase") or 1) <= PHASE])
    now = parsed[1] if parsed[1] in db.enchants else 0
    out = [_option(r) for r in chosen]
    if now and now not in {e.effect for e in out}:
        out.append(_option(rows.get(now) or db.enchants[now]))
    return item, now, out


def metric_of(template) -> str:
    """Wonach geordnet wird: Heilung, Bedrohung oder Schaden."""

    return "hps" if template.healer else "tps" if template.tank or template.variant == "tank" else "dps"


_METRICS = {"dps": "PrecisionMetricDps", "hps": "PrecisionMetricHps", "tps": "PrecisionMetricTps",
            "dtps": "PrecisionMetricDtps"}


def plan(built, req, db, metric: str = "") -> Plan:
    """Der Bulk-Sim: je Kandidat die angelegte Ausrüstung mit genau einer anderen Verzauberung."""

    out = Plan(metric=metric or metric_of(built.template))
    bulk = api_pb2.BulkSimRequest()
    bulk.base_request.CopyFrom(sim_build.raid_request(built))
    how = bulk.base_request.sim_options
    how.iterations = 0
    how.precision.target_error_pct = TARGET_ERROR
    how.precision.max_iteration_multiplier = MAX_MULTIPLIER
    me = bulk.base_request.raid.parties[0].players[0]
    have = {e.effect_id for e in me.database.enchants}
    index = 0
    for slot in SLOT_ORDER:
        found = options_for(req, db, slot, (req.gear or {}).get(slot, ""))
        if not found:
            continue
        item, now, options = found
        place = sim_build.SLOTS[slot]
        if not options or me.equipment.items[place].id != int(item["id"]):
            continue
        out.slots[slot] = {"item": int(item["id"]), "now": now, "options": options}
        #
        # Auch "ohne" wird gemessen: erst daran sieht man, was die jetzige
        # Verzauberung bringt.
        #
        for effect in [e.effect for e in options if e.effect != now] + ([0] if now else []):
            if effect and effect not in have:
                json_format.ParseDict(db.enchants[effect], me.database.enchants.add(), ignore_unknown_fields=True)
                have.add(effect)
            index += 1
            cand = bulk.candidates.add()
            cand.index = index
            cand.gear.CopyFrom(me.equipment)
            cand.gear.items[place].enchant = effect
            out.keys[index] = (slot, effect)
    bulk.rank_to_baseline = True
    bulk.ranking_metric = api_pb2.PrecisionMetric.Value(_METRICS[out.metric])
    how.precision.metric = bulk.ranking_metric
    out.request = bulk
    return out


def summarize(result, plan_: Plan) -> dict:
    """
    {"metric", "base", "slots": {Platz: {"item", "now", "rows": [...]}}}

    `pct` ist der Unterschied zur jetzigen Verzauberung in Prozent des
    Kennwerts (bei erlittenem Schaden: weniger ist besser, Vorzeichen
    gedreht), `se` der gepaarte Fehler. Nicht gemessen: Zeile fehlt - nie 0.
    """

    base = result.baseline.dps_metrics.avg if result.HasField("baseline") else 0.0
    out = {"metric": plan_.metric, "base": round(base, 2), "slots": {}}
    if not base:
        return out
    sign = -1.0 if plan_.metric == "dtps" else 1.0
    measured = {}
    for row in result.top_results:
        key = plan_.keys.get(row.candidate_index)
        if key:
            measured[key] = (sign * row.paired_diff_to_baseline / base * 100, row.paired_error_to_baseline / base * 100)
    for slot, info in plan_.slots.items():
        rows = []
        for option in info["options"]:
            row = {"effect": option.effect, "label": option.label, "note": option.note, "icon": option.icon,
                   "origin": option.origin}
            if option.effect == info["now"]:
                rows.append(dict(row, pct=0.0, se=0.0, now=True))
            elif (slot, option.effect) in measured:
                pct, se = measured[slot, option.effect]
                rows.append(dict(row, pct=round(pct, 3), se=round(se, 3)))
        if info["now"] and (slot, 0) in measured:
            pct, se = measured[slot, 0]
            rows.append({"effect": 0, "label": "ohne Verzauberung", "icon": "", "pct": round(pct, 3), "se": round(se, 3)})
        rows.sort(key=lambda r: -r["pct"])
        out["slots"][slot] = {"item": info["item"], "now": info["now"], "rows": rows}
    return out


def clear(row: dict) -> bool:
    """Ist der Unterschied zur jetzigen belegt?"""
    return abs(row["pct"]) > SIGMA * row["se"] and abs(row["pct"]) >= 0.05


def verdict(info: dict) -> tuple[str, dict | None]:
    """("better", Zeile), ("none", Zeile) ohne jetzige Verzauberung, ("best", jetzige) oder ("same", None)."""

    rows = info["rows"]
    best = next((r for r in rows if r["effect"]), None)
    if best is None:
        return "same", None
    if best["pct"] > 0 and clear(best):
        return ("better" if info["now"] else "none"), best
    now = next((r for r in rows if r.get("now")), None)
    return ("best", now) if now else ("same", None)


def total(summary: dict) -> float:
    """Summe der belegten Verbesserungen in Prozent - einzeln gemessen, also ein Anhalt."""

    return sum(row["pct"] for kind, row in map(verdict, summary["slots"].values()) if kind in ("better", "none"))
