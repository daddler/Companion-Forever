"""
Gegenstandswerte fürs Addon (docs/sim-bridge.md, Phase 3).

Damit WeintCodex einen Gegenstand im Tooltip bewerten kann, braucht es
seine Werte in genau der Form, in der die Gewichte gerechnet sind. Der
Client gibt sie auf Forever nicht verlässlich heraus (niemand hat seine
Schlüssel gelesen), wowsims hat sie: die Datenbank, die derselbe Server
ausliefert (`db.json`, `leftover_db.json`). Diese Datei verdichtet sie
auf eine Zeichenkette je Gegenstand:

    "<Klassenmaske>|<Typ>|<Hand>|<Waffen-DPS>|<Zufallspunkte>|<Merkmale>|<Wert>=<Menge>,..."

- Klassenmaske: Bit `1 << Class` von wowsims für jede Klasse, die den
  Gegenstand tragen kann (Rüstungsart, Waffenart, Zweihand, Distanzart,
  Klassenliste - wie `capabilities_auto_gen.ts` von wowsims).
- Typ: `ItemType` von wowsims (1 Kopf … 12 Schmuck, 13 Waffe, 14 Distanz).
- Hand: `HandType` (1 Waffenhand, 2 Einhand, 3 Schildhand, 4 Zweihand).
- Waffen-DPS: ungerundet, wie wowsims sie rechnet.
- Zufallspunkte: `randPropPoints`, nur bei Gegenständen mit Zufallssuffix;
  die Werte des Suffixes stehen in `suffixes` und werden im Addon genau
  wie in wowsims gerechnet: `round(Anteil * Punkte / 10000)`.
- Merkmale: `e` = Effekt (Proc, Benutzen), `s` = Teil eines Sets. Beides
  steckt in keinem Statgewicht; das Addon sagt das, statt es zu bewerten.
- Werte: Namen wie in `ep` (ohne `Stat`/`PseudoStat`).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

#
# Klassen von wowsims (`Class`) und was sie tragen dürfen
# (ui/sim/player/classes/capabilities_auto_gen.ts, v1.0.99).
#

CLASS_IDS = {
    "WARRIOR": 1, "PALADIN": 2, "HUNTER": 3, "ROGUE": 4, "PRIEST": 5,
    "SHAMAN": 7, "MAGE": 8, "WARLOCK": 9, "DRUID": 11,
}

# ArmorType: 1 Stoff, 2 Leder, 3 Kette, 4 Platte
ARMOR = {
    1: {1, 2, 3, 4}, 2: {1, 2, 3, 4}, 3: {1, 2, 3}, 4: {1, 2}, 5: {1},
    7: {1, 2, 3}, 8: {1}, 9: {1}, 11: {1, 2},
}

# WeaponType -> Zweihand erlaubt
# 1 Axt, 2 Dolch, 3 Faust, 4 Streitkolben, 5 Nebenhand, 6 Stangenwaffe,
# 7 Schild, 8 Stab, 9 Schwert
WEAPONS = {
    1: {1: True, 2: False, 3: False, 4: True, 5: False, 6: True, 7: False, 8: True, 9: True},
    2: {1: True, 4: True, 5: False, 6: True, 7: False, 9: True},
    3: {1: True, 2: False, 3: False, 6: True, 8: True, 9: True},
    4: {1: False, 2: False, 3: False, 4: False, 5: False, 9: False},
    5: {2: False, 4: False, 5: False, 8: True},
    7: {1: True, 2: False, 3: False, 4: True, 5: False, 7: False, 8: True},
    8: {2: False, 5: False, 8: True, 9: False},
    9: {2: False, 5: False, 8: True, 9: False},
    11: {2: False, 3: False, 4: True, 5: False, 6: True, 8: True},
}

# RangedWeaponType: 1 Bogen, 2 Armbrust, 3 Schusswaffe, 4 Wurfwaffe,
# 5 Zauberstab, 6 Götze, 7 Buchband, 8 Totem
RANGED = {
    1: {1, 2, 3, 4}, 2: {7}, 3: {1, 2, 3}, 4: {1, 2, 3, 4}, 5: {5},
    7: {8}, 8: {5}, 9: {5}, 11: {6},
}

ITEM_TYPE_WEAPON = 13
ITEM_TYPE_RANGED = 14
HAND_TWO = 4


def can_wear(item: dict, class_id: int) -> bool:
    allow = item.get("classAllowlist") or []
    if allow and class_id not in allow:
        return False
    kind = item.get("type") or 0
    if kind == 0:
        return False
    if kind == ITEM_TYPE_WEAPON:
        rule = WEAPONS.get(class_id, {})
        weapon = item.get("weaponType") or 0
        if weapon not in rule:
            return False
        return (item.get("handType") or 0) != HAND_TWO or rule[weapon]
    if kind == ITEM_TYPE_RANGED:
        return (item.get("rangedWeaponType") or 0) in RANGED.get(class_id, set())
    armor = item.get("armorType") or 0
    return armor == 0 or armor in ARMOR.get(class_id, set())


def _names():
    from core.sim.pb import common_pb2

    stats = {v: n[len("Stat"):] for n, v in common_pb2.Stat.items()}
    pseudo = {v: n[len("PseudoStat"):] for n, v in common_pb2.PseudoStat.items()}
    return stats, pseudo


def _num(value) -> str:
    text = f"{float(value):.4f}".rstrip("0").rstrip(".")
    return text or "0"


def _stats_text(stats: dict, pseudo: list, names, pseudo_names) -> str:
    parts = []
    for key, amount in sorted((stats or {}).items(), key=lambda kv: int(kv[0])):
        name = names.get(int(key))
        if name and amount:
            parts.append(f"{name}={_num(amount)}")
    for index, amount in enumerate(pseudo or []):
        name = pseudo_names.get(index)
        if name and amount:
            parts.append(f"{name}={_num(amount)}")
    return ",".join(parts)


def unit_stats(entry: dict) -> tuple[list, list]:
    """
    (Werte, Pseudowerte) einer Zeile der Datenbank.

    Bis v1.0.74 standen sie in `stats` und `pseudoStats`, seither unter
    `unitStats`. Wer nur die alte Form liest, bekommt für jeden
    Zufallssuffix nichts - und das sähe aus wie "keine Werte".
    """

    unit = entry.get("unitStats") or {}
    return (unit.get("stats") or entry.get("stats") or [],
            unit.get("pseudoStats") or entry.get("pseudoStats") or [])


def encode(item: dict, mask: int, names, pseudo_names) -> str:
    scaling = (item.get("scalingOptions") or {}).get("0") or {}
    dps = scaling.get("unroundedDps")
    if dps is None and item.get("weaponSpeed") and scaling.get("weaponDamageMax"):
        dps = (scaling.get("weaponDamageMin", 0) + scaling["weaponDamageMax"]) / 2 / item["weaponSpeed"]
    rpp = scaling.get("randPropPoints") if item.get("randomSuffixOptions") else None
    flags = ("e" if item.get("itemEffects") else "") + ("s" if item.get("setName") else "")
    return "|".join([
        str(mask),
        str(item.get("type") or 0),
        str(item.get("handType") or 0),
        _num(dps) if dps else "",
        str(int(rpp)) if rpp else "",
        flags,
        _stats_text(scaling.get("stats"), item.get("pseudoStats"), names, pseudo_names),
    ])


def build_table(main: dict, leftover: dict | None, class_tokens) -> dict:
    """
    {"items": {id: text}, "suffixes": {id: text}} für die genannten Klassen.

    Gegenstände ohne Werte und ohne Waffen-DPS und ohne Zufallssuffix
    fehlen: an ihnen gibt es nichts zu wiegen.
    """

    names, pseudo_names = _names()
    ids = sorted({CLASS_IDS[t.upper()] for t in class_tokens if t and t.upper() in CLASS_IDS})
    items, wanted_suffixes = {}, set()
    seen = set()
    for source in (main or {}, leftover or {}):
        for item in source.get("items", []) or []:
            item_id = int(item.get("id") or 0)
            if not item_id or item_id in seen:
                continue
            seen.add(item_id)
            mask = 0
            for class_id in ids:
                if can_wear(item, class_id):
                    mask |= 1 << class_id
            if not mask:
                continue
            text = encode(item, mask, names, pseudo_names)
            stats_part, dps_part, rpp_part = text.rsplit("|", 1)[1], text.split("|")[3], text.split("|")[4]
            if not stats_part and not dps_part and not rpp_part:
                continue
            items[item_id] = text
            if rpp_part:
                wanted_suffixes.update(int(s) for s in item.get("randomSuffixOptions") or [])

    suffixes = {}
    for source in (main or {}, leftover or {}):
        for suffix in source.get("randomSuffixes", []) or []:
            sid = int(suffix.get("id") or 0)
            if sid in wanted_suffixes and sid not in suffixes:
                stats, pseudo = unit_stats(suffix)
                allocation = {i: v for i, v in enumerate(stats) if v}
                suffixes[sid] = _stats_text(allocation, pseudo, names, pseudo_names)
    return {"items": items, "suffixes": suffixes, "classes": sorted(t.upper() for t in class_tokens if t)}


# --------------------------------------------------
# Ablage neben den Ergebnissen
# --------------------------------------------------

def store_path() -> Path:
    from core.paths import Paths

    return Paths.base() / "sim_items.json"


def load(path: Path | None = None) -> dict:
    path = path or store_path()
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(table: dict, path: Path | None = None) -> None:
    path = path or store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "wowsims": table.get("wowsims", ""),
        "classes": table.get("classes", []),
        "items": {str(k): v for k, v in table.get("items", {}).items()},
        "suffixes": {str(k): v for k, v in table.get("suffixes", {}).items()},
    }
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(temporary, path)
