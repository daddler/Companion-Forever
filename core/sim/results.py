"""
Sim-Ergebnisse: verdichten, merken, an das Addon zurückgeben.

* **Verdichten.** wowsims liefert EP je Kennzahl (DPS, HPS, TPS, DTPS,
  TMI, Todesrisiko) mit Streuung je Durchlauf. Zusammengefasst wird wie
  in wowsims selbst (ui/sim/proto/stats.ts, scaledEpValue): Summe aus
  Verhältnis × EP je Kennzahl, die Verhältnisse aus der Vorlage. Der
  Standardfehler ist Streuung / √(Stichproben je Wert); über mehrere
  Kennzahlen als unabhängig zusammengefasst (eine Näherung - für
  DPS-Specs mit nur einer Kennzahl exakt).
* **Merken.** Die Companion hält ihre Ergebnisse selbst
  (`sim_results.json` im eigenen Ordner) und schreibt die Datei für das
  Addon jedes Mal ganz daraus. Ein Addon-Update entpackt die leere
  Auslieferungsdatei über unsere - beim nächsten Schreiben ist alles
  wieder da.
* **Zurückgeben.** `data/companion_sim.lua` im Addon-Ordner, wie die
  Live-Brücke: erst schreiben, dann umbenennen. Vertrag:
  docs/sim-bridge.md.
"""

from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

from core.lua_table import to_lua
from core.paths import Paths
from core.version import VERSION


CONTRACT_VERSION = 1
FILE_NAME = "companion_sim.lua"
METRICS = ["dps", "hps", "tps", "dtps", "tmi", "p_death"]

HEADER = """--------------------------------------------------
-- WeintCodex :: Sim-Ergebnisse von der Companion (Rückweg)
--
-- DIESE DATEI SCHREIBT DIE COMPANION. Von Hand geändert wird sie beim
-- nächsten Schreiben wieder überschrieben. Vertrag: docs/sim-bridge.md
-- in Companion-Forever. Gerechnet mit wowsims/forever (MIT).
--------------------------------------------------
"""


def _stat_name(enum, index: int, prefix: str) -> str | None:
    try:
        name = enum.Name(index)
    except ValueError:
        return None
    return name[len(prefix):] if name.startswith(prefix) else name


# Kennzahlen, die bei Tanks "Überleben" sind; der Rest ist Schaden,
# Heilung oder Bedrohung. Getrennt, weil Codex beides einzeln zeigt
# (Entscheidung des Besitzers, Dezember 2026: Rüstung bleibt Bezug).
DEFENSIVE = {"dtps", "tmi", "p_death"}


def summarize(result, request, template) -> dict:
    """StatWeightsResult + Anfrage -> ep/se je Wert (nur die gewichteten)."""

    from core.sim.pb import common_pb2

    ratios = list(template.ratios) + [0] * 6
    ep, se = {}, {}
    part_ep = {"off": {}, "def": {}}
    part_se = {"off": {}, "def": {}}

    def collect(indices, getter, counts, enum, prefix):
        for index in indices:
            name = _stat_name(enum, index, prefix)
            if not name:
                continue
            total, var = 0.0, 0.0
            parts = {"off": [0.0, 0.0], "def": [0.0, 0.0]}
            n = counts[index] if index < len(counts) else 0
            for m, metric in enumerate(METRICS):
                ratio = ratios[m]
                if not ratio or not result.HasField(metric):
                    continue
                part = parts["def" if metric in DEFENSIVE else "off"]
                values = getattr(result, metric)
                vals, devs = getter(values.ep_values), getter(values.ep_values_stdev)
                if index < len(vals):
                    total += ratio * vals[index]
                    part[0] += ratio * vals[index]
                if n and index < len(devs):
                    v = (ratio * devs[index] / math.sqrt(n)) ** 2
                    var += v
                    part[1] += v
            ep[name] = round(total, 4)
            se[name] = round(math.sqrt(var), 4) if n else None
            for key, (value, variance) in parts.items():
                part_ep[key][name] = round(value, 4)
                if n:
                    part_se[key][name] = round(math.sqrt(variance), 4)

    collect(request.stats_to_weigh, lambda u: u.stats, result.sample_counts.stats,
            common_pb2.Stat, "Stat")
    collect(request.pseudo_stats_to_weigh, lambda u: u.pseudo_stats, result.sample_counts.pseudo_stats,
            common_pb2.PseudoStat, "PseudoStat")

    out = {"ep": ep, "se": {k: v for k, v in se.items() if v is not None},
           "ref": _stat_name(common_pb2.Stat, request.ep_reference_stat, "Stat") or ""}
    has_def = any(ratios[m] for m, metric in enumerate(METRICS) if metric in DEFENSIVE)
    has_off = any(ratios[m] for m, metric in enumerate(METRICS) if metric not in DEFENSIVE)
    if has_def and has_off:
        out["split"] = {"off": part_ep["off"], "def": part_ep["def"],
                        "offSe": part_se["off"], "defSe": part_se["def"]}
    return out


def summarize_bulk(result, keys: dict) -> dict:
    """
    BulkSimResult -> {"<Nummer>:<Suffix>": {"slot", "pct", "se"}}: Unterschied
    zur Grundausrüstung in Prozent Schaden, mit dem gepaarten Fehler von
    wowsims (gleiche Zufallszahlen für beide, daher eng). Absolute DPS
    stehen bewusst nicht darin - sie hängen an Vorlage, Buffs und Dauer.
    """

    base = result.baseline.dps_metrics.avg if result.HasField("baseline") else 0.0
    out = {}
    if not base:
        return out
    for row in result.top_results:
        hit = keys.get(row.candidate_index)
        if not hit:
            continue
        key, slot = hit
        pct = (row.dps_metrics.avg - base) / base * 100
        se = row.paired_error_to_baseline / base * 100 if row.paired_error_to_baseline else None
        entry = {"slot": slot, "pct": round(pct, 3)}
        if se is not None:
            entry["se"] = round(se, 3)
        old = out.get(key)
        if old is None or entry["pct"] > old["pct"]:
            out[key] = entry
    return out


def gear_ids(gear: dict) -> dict:
    """{Platz: Gegenstandsnummer} der gesimten Ausrüstung - fürs Zählen im Addon."""

    from core.sim.build import parse_item_string

    out = {}
    for slot, text in (gear or {}).items():
        parsed = parse_item_string(text)
        if parsed and parsed[0]:
            out[slot] = parsed[0]
    return out


def record(req, built, summary: dict, iterations: int) -> dict:
    from core.sim import catalog
    from core.sim.wowsims import WOWSIMS_VERSION

    t = built.template
    warnings = list(built.warnings)
    if t.variant == "tank":
        #
        # Gemessen Dezember 2026: der Server bezieht TMI/DTPS auf Rüstung
        # (DTPSReferenceStat), die mitgelieferten Tank-Vorgaben von wowsims
        # auf Ausdauer. Werte fürs Überleben sind deshalb deutlich höher
        # als in diesen Vorgaben - das muss am Ergebnis stehen.
        #
        warnings.append(
            "Tank: Überleben ist wie in wowsims auf Rüstung bezogen. Ausdauer, "
            "Verteidigung und Ausweichen wiegen deshalb mehr als in den "
            "Vorgaben von wowsims; Werte fürs Überleben untereinander "
            "vergleichen, nicht mit Werten für Bedrohung."
        )
    from core.sim import fight as sim_fight

    custom = built.fight is not None
    fight = built.fight if custom else sim_fight.defaults_of(t)
    kind = sim_fight.title_of(fight) if custom \
        else ("allein" if t.variant == "solo" else "Schlachtzug")
    return {
        "fingerprint": req.fingerprint,
        # 1.6.0: Talentabdruck des Addons - Codex wählt damit das Profil.
        **({"tfp": req.tfp} if getattr(req, "tfp", "") else {}),
        "at": int(time.time()),
        "template": t.id,
        "title": f"{t.title} ({kind})",
        # 1.5.0: womit gerechnet wurde - Dauer, Ziele, Stufe, Buffs.
        "fight": fight.as_dict(),
        "fightText": sim_fight.describe(fight),
        "custom": custom,
        "spec": t.spec,
        "variant": t.variant,
        "talents": built.talents.string if built.talents else "",
        "iterations": int(iterations),
        "ratios": list(t.ratios),
        "ref": summary["ref"],
        "ep": summary["ep"],
        "se": summary["se"],
        "warnings": warnings,
        "split": summary.get("split"),
        "class": (req.class_token or "").upper(),
        "gear": gear_ids(req.gear),
        "raceFallback": bool(built.race_fallback),
        # 1.5.0: Tier, Munition, Köcher des Jägers - womit gerechnet wurde.
        **({"hunter": built.hunter} if getattr(built, "hunter", None) else {}),
        "wowsims": WOWSIMS_VERSION,
        "source": catalog.source(),
    }


# --------------------------------------------------
# Speicher der Companion
# --------------------------------------------------

def store_path() -> Path:
    return Paths.base() / "sim_results.json"


def load_store(path: Path | None = None) -> dict:
    path = path or store_path()
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_store(results: dict, path: Path | None = None) -> None:
    path = path or store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


# --------------------------------------------------
# Datei für das Addon
# --------------------------------------------------

def class_of(rec: dict) -> str:
    """Klassenkürzel eines Ergebnisses; ältere Ergebnisse (1.0.12) nur über die Spezialisierung."""

    from core.sim import catalog

    token = str(rec.get("class") or "").upper()
    if token:
        return token
    files = {v: k for k, v in catalog.CLASS_FILES.items()}
    return files.get(catalog.SPEC_CLASS.get(str(rec.get("spec") or ""), ""), "")


def render(results: dict, written_at: int | None = None, items: dict | None = None,
           profiles: dict | None = None) -> str:
    """
    Der ganze Rückweg. `items` ist die Gegenstandstabelle aus
    core/sim/items.py; mitgeschrieben werden nur Gegenstände, die eine
    Klasse mit Ergebnis tragen kann.
    """

    from core.sim import catalog
    from core.sim.items import CLASS_IDS
    from core.sim.wowsims import WOWSIMS_VERSION

    body = {
        "v": CONTRACT_VERSION,
        "companionVersion": VERSION,
        "wowsims": WOWSIMS_VERSION,
        "writtenAt": int(written_at if written_at is not None else time.time()),
        "results": {k: _for_addon(v) for k, v in sorted(results.items())},
        # 1.9.0: welche Skillung dieser wowsims-Stand rechnen kann - Codex
        # (ab 1.1.40.0) sagt es, bevor jemand umsonst bereitlegt.
        "support": catalog.support_table(),
    }
    #
    # 1.6.0: alle Profile je Charakter - nur, wo es mehr als das eine gibt,
    # das schon unter `results` steht (Codex ab 1.1.24.0 wählt nach Talenten).
    #
    if profiles:
        from core.sim import profiles as sim_profiles

        listed = {}
        for key in sorted(set(profiles) | set(results)):
            mine = sim_profiles.of(profiles, results, key)
            if len(mine) > 1:
                listed[key] = [dict(_for_addon(r), profile=sim_profiles.name_of(r)) for r in mine]
        if listed:
            body["profiles"] = listed
    mask = 0
    for rec in list(results.values()) + [r for v in (profiles or {}).values() for r in v]:
        class_id = CLASS_IDS.get(class_of(rec))
        if class_id:
            mask |= 1 << class_id
    table = items or {}
    if mask and table.get("items"):
        chosen = {}
        for key, text in table["items"].items():
            head = str(text).split("|", 1)[0]
            if head.isdigit() and int(head) & mask:
                chosen[str(key)] = text
        if chosen:
            body["items"] = dict(sorted(chosen.items(), key=lambda kv: int(kv[0])))
            body["suffixes"] = {str(k): v for k, v in sorted((table.get("suffixes") or {}).items(),
                                                              key=lambda kv: int(kv[0]))}
    return HEADER + "\nWeintCodex_CompanionSim = " + to_lua(body) + "\n"


def _for_addon(rec: dict) -> dict:
    """Was das Addon braucht - ohne Vorlagen-Interna."""

    keep = ("fingerprint", "at", "title", "spec", "variant", "talents", "iterations", "ref",
            "ep", "se", "split", "gear", "bulk", "warnings", "raceFallback", "wowsims", "class",
            # 1.6.0: womit der Jäger gerechnet wurde - Codex (ab 1.1.24.0) weiß
            # dann, dass das Ergebnis Tier/Munition/Köcher kannte.
            "hunter",
            # 1.6.0: Name des Profils und Talentabdruck (core/sim/profiles.py).
            "profile", "tfp")
    out = {k: rec[k] for k in keep if k in rec}
    # Leere Hinweise und "nicht ersetzt" fehlen, statt als {} / false dazustehen.
    if not out.get("warnings"):
        out.pop("warnings", None)
    if not out.get("raceFallback"):
        out.pop("raceFallback", None)
    if not out.get("bulk"):
        out.pop("bulk", None)
    return out


def _without_time(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if '["writtenAt"]' not in line)


def write_addon_file(addon_path, results: dict, items: dict | None = None, profiles: dict | None = None) -> bool:
    """
    Schreibt data/companion_sim.lua, wenn sich der Inhalt geändert hat.
    True, wenn danach der aktuelle Stand dort liegt.
    """

    if not addon_path:
        return False
    target = Path(addon_path) / "data" / FILE_NAME
    if not target.parent.is_dir():
        return False
    if items is None:
        from core.sim import items as sim_items

        items = sim_items.load()
    content = render(results, items=items, profiles=profiles)
    try:
        current = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        current = ""
    if _without_time(current) == _without_time(content):
        return True
    temporary = target.with_suffix(".lua.tmp")
    try:
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, target)
    except OSError:
        try:
            temporary.unlink()
        except OSError:
            pass
        return False
    return True
