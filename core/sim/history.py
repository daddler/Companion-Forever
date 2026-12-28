"""
Verlauf der Sims je Charakter (1.5.0).

`sim_results.json` hält je Charakter nur das letzte Ergebnis - das, was
an das Addon geht. Hier steht jeder Lauf: womit gerechnet wurde
(Ausrüstung mit Verzauberung und Zufallswerten, Talente, Vorlage,
Kampf) und was herauskam (Gewichte, Schaden/Heilung/Bedrohung im Mittel).
Nichts davon geht an das Addon; die Datei liegt im eigenen Ordner der
Companion (`sim_history.json`), höchstens `LIMIT` Läufe je Charakter.

Regeln wie überall (`unknown ≠ 0`):

* Ein Lauf ohne gemessene Durchschnittswerte (Grund-Sim gescheitert,
  oder Lauf vor 1.5.0) hat **kein** `metrics` - nie DPS 0.
* Läufe vor 1.5.0 kennt nur `sim_results.json`. `load()` stellt sie als
  einen Eintrag dar (`legacy`): Ausrüstung nur als Nummern, keine
  Verzauberungen, keine Durchschnittswerte. Gespeichert wird so ein
  Eintrag erst, wenn ein neuer Lauf das Ergebnis ersetzt - sonst
  verschwände er mit ihm.
* Gegenstandsnamen stehen zum Zeitpunkt des Laufs auf Englisch aus der
  Datenbank von wowsims darin. Die Seite zeigt den deutschen Namen, wenn
  das Spiel ihn kennt (Bestand von WeintCodex), sonst diesen - und sagt
  das.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

from core.paths import Paths


LIMIT = 30

# Platzname des Spiels -> Beschriftung, in der Reihenfolge des Charakterfensters.
SLOT_LABELS = {
    "HeadSlot": "Kopf", "NeckSlot": "Hals", "ShoulderSlot": "Schultern", "BackSlot": "Rücken",
    "ChestSlot": "Brust", "WristSlot": "Handgelenke", "HandsSlot": "Hände", "WaistSlot": "Taille",
    "LegsSlot": "Beine", "FeetSlot": "Füße", "Finger0Slot": "Finger 1", "Finger1Slot": "Finger 2",
    "Trinket0Slot": "Schmuck 1", "Trinket1Slot": "Schmuck 2", "MainHandSlot": "Waffenhand",
    "SecondaryHandSlot": "Schildhand", "RangedSlot": "Distanz",
}

SLOT_ORDER = list(SLOT_LABELS)

QUALITY = {0: "Schlecht", 1: "Verbreitet", 2: "Selten", 3: "Rar", 4: "Episch", 5: "Legendär"}

# Kennzahl im Ergebnis von wowsims -> Schlüssel und Beschriftung hier
METRIC_LABELS = {
    "dps": "Schaden pro Sekunde",
    "hps": "Heilung pro Sekunde",
    "tps": "Bedrohung pro Sekunde",
    "dtps": "Erlittener Schaden pro Sekunde",
}


# --------------------------------------------------
# Aus einem Lauf
# --------------------------------------------------

def gear_rows(gear: dict, db, game: dict | None = None) -> list[dict]:
    """
    Die gesimte Ausrüstung als Zeilen: Nummer, Verzauberung, Zufallswerte
    und - soweit wowsims sie kennt - Name, Stufe, Qualität. Was wowsims
    nicht kennt, steht ohne Namen darin (`known: False`): es fehlte im Sim.
    """

    from core.sim.build import parse_item_string

    rows = []
    for slot in sorted(gear or {}, key=lambda s: SLOT_ORDER.index(s) if s in SLOT_ORDER else 99):
        parsed = parse_item_string(gear[slot])
        if not parsed:
            continue
        item_id, enchant, suffix = parsed
        row = {"slot": slot, "id": item_id, "item": gear[slot]}
        # Was das Spiel selbst sagt (Addon ab 1.1.22.0): deutscher Name,
        # Qualität, Stufe, Verzauberungstext - geht vor wowsims.
        said = (game or {}).get(slot)
        if said:
            row["game"] = dict(said)
        data = db.items.get(item_id) if db is not None else None
        # Ohne Datenbank (Anzeige vor dem ersten Sim) weiß niemand, ob wowsims ihn kennt.
        row["known"] = (data is not None) if db is not None else None
        if data:
            row["name"] = data.get("name") or ""
            if isinstance(data.get("quality"), int):
                row["quality"] = data["quality"]
            scaling = (data.get("scalingOptions") or {}).get("0") or {}
            if isinstance(scaling.get("ilvl"), int):
                row["ilvl"] = scaling["ilvl"]
        if enchant:
            row["enchant"] = enchant
            en = db.enchants.get(enchant) if db is not None else None
            if en and en.get("name"):
                row["enchantName"] = en["name"]
        if suffix:
            row["suffix"] = suffix
            rs = None
            if db is not None:
                rs = db.random_suffixes.get(suffix) or db.random_suffixes.get(-suffix)
            if rs and rs.get("name"):
                row["suffixName"] = rs["name"]
        rows.append(row)
    return rows


def worn_rows(request, run: dict | None) -> list[dict]:
    """
    Die Ausrüstung, die das Spiel zuletzt bereitgelegt hat, als Zeilen
    (1.8.2). Was wowsims über ein unverändertes Teil gesagt hat, kommt aus
    dem Lauf; über ein neues weiß bis zum nächsten Sim nur das Spiel etwas
    (`known: None`). Plätze, deren Gegenstand der Client noch nicht geladen
    hatte (`request.unknown`), zeigen den Stand des Laufs mit `notLoaded` -
    nicht geladen ist nicht leer.
    """

    rows = gear_rows(request.gear, None, getattr(request, "items", None))
    was = {row["item"]: row for row in (run or {}).get("gearRows") or [] if row.get("item")}
    for row in rows:
        for key, value in (was.get(row["item"]) or {}).items():
            if key != "slot" and row.get(key) is None:
                row[key] = value
    have = {row["slot"] for row in rows}
    for row in (run or {}).get("gearRows") or []:
        if row.get("slot") in (getattr(request, "unknown", None) or []) and row["slot"] not in have:
            rows.append(dict(row, notLoaded=True))
    return rows


def metrics_of(result, iterations: int, template) -> dict:
    """
    RaidSimResult -> {"dps": {"avg", "se"}, ...} für den Spieler (Platz 1
    der ersten Gruppe). Nur Kennzahlen, nach denen die Vorlage gewichtet,
    und immer der Schaden; der Fehler ist der Standardfehler des Mittels.
    """

    try:
        me = result.raid_metrics.parties[0].players[0]
    except (AttributeError, IndexError):
        return {}
    ratios = list(template.ratios) + [0] * 6
    wanted = {"dps": True, "hps": bool(ratios[1]), "tps": bool(ratios[2]) or template.tank,
              "dtps": bool(ratios[3]) or template.tank}
    fields = {"dps": "dps", "hps": "hps", "tps": "threat", "dtps": "dtps"}
    n = max(int(iterations or 0), 1)
    out = {}
    for key, field in fields.items():
        if not wanted[key] or not me.HasField(field):
            continue
        dist = getattr(me, field)
        out[key] = {"avg": round(dist.avg, 1), "se": round(dist.stdev / math.sqrt(n), 1)}
    return out


# Werte für die Charakteransicht (1.5.0): Reihenfolge wie im Charakterfenster.
STAT_ROWS = ["Strength", "Agility", "Stamina", "Intellect", "Spirit", "Armor", "Health", "Mana",
             "AttackPower", "RangedAttackPower", "SpellDamage", "HealingPower", "HitRating", "CritRating",
             "MP5", "DefenseRating", "DodgeRating", "ParryRating", "BlockRating", "BlockValue"]
PSEUDO_ROWS = ["MeleeHitPercent", "MeleeCritPercent", "RangedHitPercent", "RangedCritPercent",
               "SpellHitPercent", "SpellCritPercent", "DodgePercent", "ParryPercent", "BlockPercent"]


def stats_of(result) -> dict:
    """
    ComputeStatsResult -> Werte des Spielers: `plain` nach Ausrüstung und
    Talenten (ohne Buffs, wie das Charakterfenster ohne Buffs), `final` mit
    Buffs und Verbrauchsgütern des Kampfs, `pct` Prozentwerte (nur mit
    Buffs - wowsims rechnet sie nur am Ende), `sets` aktive Setboni.
    Werte von 0 fehlen; ohne Antwort ist das Ergebnis leer.
    """

    from core.sim.pb import common_pb2

    try:
        me = result.raid_stats.parties[0].players[0]
    except (AttributeError, IndexError):
        return {}
    stat = [v.name[len("Stat"):] for v in common_pb2.Stat.DESCRIPTOR.values]
    pseudo = [v.name[len("PseudoStat"):] for v in common_pb2.PseudoStat.DESCRIPTOR.values]

    def pick(values, names, wanted):
        out = {}
        for i, value in enumerate(values):
            if i < len(names) and names[i] in wanted and value:
                out[names[i]] = round(float(value), 2)
        return out

    out = {
        "plain": pick(me.talents_stats.stats, stat, STAT_ROWS),
        "final": pick(me.final_stats.stats, stat, STAT_ROWS),
        "pct": pick(me.final_stats.pseudo_stats, pseudo, PSEUDO_ROWS),
        "sets": [str(x) for x in me.sets],
    }
    return out if out["final"] else {}


def entry(rec: dict, req, built, db, metrics: dict | None, replay_of: str = "",
          stats: dict | None = None, label: str = "", abilities: dict | None = None,
          casts: dict | None = None) -> dict:
    """Ein Eintrag des Verlaufs: das Ergebnis und alles, womit gerechnet wurde."""

    from core.sim import catalog

    out = {k: rec[k] for k in ("at", "fingerprint", "template", "title", "fight", "fightText", "custom",
                               "spec", "variant", "talents", "iterations", "ratios", "ref", "ep", "se",
                               "split", "warnings", "bulk", "class", "wowsims", "hunter") if k in rec}
    out["id"] = f"{rec.get('at', 0)}-{(rec.get('fingerprint') or 'x')[:8]}" + ("-w" if replay_of else "")
    t = built.template
    out["talentText"] = catalog.tree_summary(t.cls, rec.get("talents") or "")
    out["talentRanks"] = {str(k): int(v) for k, v in (req.talents or {}).items()}
    out["race"] = req.race or ""
    out["gearRows"] = gear_rows(req.gear, db, getattr(req, "items", None))
    out["gearStrings"] = dict(req.gear or {})
    if metrics:
        out["metrics"] = metrics
    if replay_of:
        out["replayOf"] = replay_of
    if label:
        out["label"] = label
    if stats:
        out["stats"] = stats
    # 1.8.0: Fähigkeiten im Mittel und ein Beispielkampf (core/sim/casts.py).
    if abilities:
        out["abilities"] = abilities
    if casts:
        out["casts"] = casts
    return out


# --------------------------------------------------
# Speicher
# --------------------------------------------------

def path_next_to(store_path=None) -> Path:
    if store_path is not None:
        return Path(store_path).with_name("sim_history.json")
    return Paths.base() / "sim_history.json"


def read(path: Path | None = None) -> dict:
    path = path or path_next_to()
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: [e for e in v if isinstance(e, dict)] for k, v in data.items() if isinstance(v, list)}


def add(key: str, item: dict, path: Path | None = None, limit: int = LIMIT) -> list:
    path = path or path_next_to()
    data = read(path)
    runs = [e for e in data.get(key, []) if e.get("id") != item.get("id")]
    runs.insert(0, item)
    data[key] = runs[:limit]
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(temporary, path)
    return data[key]


def legacy(rec: dict) -> dict:
    """Ein Ergebnis von vor 1.5.0 als Eintrag - nur, was es wirklich weiß."""

    out = dict(rec)
    out["id"] = f"{rec.get('at', 0)}-{(rec.get('fingerprint') or 'x')[:8]}"
    out["legacy"] = True
    out["gearRows"] = [{"slot": slot, "id": item_id, "known": None}
                       for slot, item_id in sorted((rec.get("gear") or {}).items(),
                                                   key=lambda kv: SLOT_ORDER.index(kv[0]) if kv[0] in SLOT_ORDER else 99)]
    return out


def load(store: dict, path: Path | None = None) -> dict:
    """
    Verlauf je Charakter, neuester zuerst. Hat ein Charakter ein Ergebnis
    in `sim_results.json`, das hier fehlt (vor 1.5.0 gerechnet), steht es
    als `legacy` dabei.
    """

    data = read(path)
    for key, rec in (store or {}).items():
        runs = data.setdefault(key, [])
        if not any(e.get("at") == rec.get("at") and e.get("fingerprint") == rec.get("fingerprint") for e in runs):
            runs.append(legacy(rec))
            runs.sort(key=lambda e: -(e.get("at") or 0))
    return data


def is_current(item: dict, store_rec: dict | None) -> bool:
    """Ist dieser Lauf das Ergebnis, das im Spiel steht?"""

    return bool(store_rec) and not item.get("replayOf") and item.get("at") == store_rec.get("at") \
        and item.get("fingerprint") == store_rec.get("fingerprint")
