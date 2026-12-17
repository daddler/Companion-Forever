"""
Was ein angelegter Gegenstand nach den Gewichten eines Sims wert ist
(1.0.15, Charakteransicht) - als Rechenweg, nicht nur als Zahl.

Dieselbe Rechnung wie im Addon (`modules/simresults.lua`, `SR.Score`):
Summe aus Menge × Gewicht je Wert, Zufallssuffix wie wowsims
(`round(Anteil * Punkte / 10000)`), Waffen-DPS nur in Waffenhand,
Schildhand (wenn eine Waffe) und Distanz. Die Werte der Gegenstände
stehen in der Tabelle aus `core/sim/items.py` (aus der Datenbank von
wowsims); was dort fehlt, hat keinen Wert - `None`, nie 0.

Nicht mitgerechnet, wie im Addon: Verzauberungen (ihre Werte kennt die
Tabelle nicht), Effekte (Procs, Benutzen) und Setboni - beides steckt
in keinem Statgewicht. Das Ergebnis sagt, was davon zutrifft.
"""

from __future__ import annotations

import math
import re

_PAIR = re.compile(r"([A-Za-z_]+)=([-\d.]+)")

WEAPON_EP = {"main": "MainHandDps", "off": "OffHandDps", "ranged": "RangedDps"}


def _stats(text: str) -> dict:
    return {name: float(amount) for name, amount in _PAIR.findall(text or "")}


def parse(text: str) -> dict | None:
    """Zeile der Tabelle -> {type, hand, dps, rpp, effect, set, stats} oder None."""

    parts = str(text or "").split("|", 6)
    if len(parts) != 7:
        return None
    _mask, typ, hand, dps, rpp, flags, stats = parts
    try:
        return {
            "type": int(typ or 0), "hand": int(hand or 0),
            "dps": float(dps) if dps else None, "rpp": int(rpp) if rpp else None,
            "effect": "e" in flags, "set": "s" in flags, "stats": _stats(stats),
        }
    except ValueError:
        return None


def role_of(slot: str, entry: dict) -> str | None:
    """Wo Waffen-DPS zählt - wie im Addon nur an Waffenplätzen."""

    if not entry.get("dps"):
        return None
    if slot == "MainHandSlot":
        return "main"
    if slot == "SecondaryHandSlot" and entry.get("type") == 13:
        return "off"
    if slot == "RangedSlot":
        return "ranged"
    return None


def item_value(table: dict, item_id: int, suffix: int, slot: str, ep: dict, se: dict | None = None) -> dict | None:
    """
    {"value", "se", "parts": [{"stat", "amount", "weight", "value"}],
     "unweighted": [Wert, ...], "unknownSuffix", "effect", "set"} -
    oder None, wenn die Tabelle den Gegenstand nicht kennt.
    """

    text = (table.get("items") or {}).get(str(item_id))
    entry = parse(text) if text else None
    if entry is None:
        return None
    stats = dict(entry["stats"])
    unknown_suffix = False
    if entry["rpp"] and suffix:
        suffixes = table.get("suffixes") or {}
        alloc = suffixes.get(str(suffix)) or suffixes.get(str(-suffix))
        if alloc is not None:
            for name, share in _stats(alloc).items():
                stats[name] = stats.get(name, 0) + math.floor(share * entry["rpp"] / 10000 + 0.5)
        else:
            unknown_suffix = True
    elif entry["rpp"]:
        unknown_suffix = True

    se = se or {}
    parts, unweighted = [], []
    total, var = 0.0, 0.0
    amounts = dict(stats)
    role = role_of(slot, entry)
    if role:
        amounts[WEAPON_EP[role]] = entry["dps"]
    for name, amount in amounts.items():
        if not amount:
            continue
        weight = ep.get(name)
        if not isinstance(weight, (int, float)):
            unweighted.append(name)
            continue
        part = weight * amount
        total += part
        err = se.get(name)
        if isinstance(err, (int, float)):
            var += (err * amount) ** 2
        parts.append({"stat": name, "amount": amount, "weight": weight, "value": part})
    parts.sort(key=lambda p: -abs(p["value"]))
    return {
        "value": total, "se": math.sqrt(var), "parts": parts, "unweighted": sorted(unweighted),
        "unknownSuffix": unknown_suffix, "effect": entry["effect"], "set": entry["set"],
    }
