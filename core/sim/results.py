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


def summarize(result, request, template) -> dict:
    """StatWeightsResult + Anfrage -> ep/se je Wert (nur die gewichteten)."""

    from core.sim.pb import common_pb2

    ratios = list(template.ratios) + [0] * 6
    ep, se = {}, {}

    def collect(indices, getter, counts, enum, prefix):
        for index in indices:
            name = _stat_name(enum, index, prefix)
            if not name:
                continue
            total, var = 0.0, 0.0
            n = counts[index] if index < len(counts) else 0
            for m, metric in enumerate(METRICS):
                ratio = ratios[m]
                if not ratio or not result.HasField(metric):
                    continue
                values = getattr(result, metric)
                vals, devs = getter(values.ep_values), getter(values.ep_values_stdev)
                if index < len(vals):
                    total += ratio * vals[index]
                if n and index < len(devs):
                    var += (ratio * devs[index] / math.sqrt(n)) ** 2
            ep[name] = round(total, 4)
            se[name] = round(math.sqrt(var), 4) if n else None

    collect(request.stats_to_weigh, lambda u: u.stats, result.sample_counts.stats,
            common_pb2.Stat, "Stat")
    collect(request.pseudo_stats_to_weigh, lambda u: u.pseudo_stats, result.sample_counts.pseudo_stats,
            common_pb2.PseudoStat, "PseudoStat")

    return {"ep": ep, "se": {k: v for k, v in se.items() if v is not None},
            "ref": _stat_name(common_pb2.Stat, request.ep_reference_stat, "Stat") or ""}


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
    return {
        "fingerprint": req.fingerprint,
        "at": int(time.time()),
        "template": t.id,
        "title": t.title,
        "spec": t.spec,
        "variant": t.variant,
        "talents": built.talents.string if built.talents else "",
        "iterations": int(iterations),
        "ratios": list(t.ratios),
        "ref": summary["ref"],
        "ep": summary["ep"],
        "se": summary["se"],
        "warnings": warnings,
        "raceFallback": bool(built.race_fallback),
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

def render(results: dict, written_at: int | None = None) -> str:
    from core.sim.wowsims import WOWSIMS_VERSION

    body = {
        "v": CONTRACT_VERSION,
        "companionVersion": VERSION,
        "wowsims": WOWSIMS_VERSION,
        "writtenAt": int(written_at if written_at is not None else time.time()),
        "results": {k: _for_addon(v) for k, v in sorted(results.items())},
    }
    return HEADER + "\nWeintCodex_CompanionSim = " + to_lua(body) + "\n"


def _for_addon(rec: dict) -> dict:
    """Was das Addon braucht - ohne Vorlagen-Interna."""

    keep = ("fingerprint", "at", "title", "spec", "variant", "talents", "iterations", "ref",
            "ep", "se", "warnings", "raceFallback", "wowsims")
    out = {k: rec[k] for k in keep if k in rec}
    # Leere Hinweise und "nicht ersetzt" fehlen, statt als {} / false dazustehen.
    if not out.get("warnings"):
        out.pop("warnings", None)
    if not out.get("raceFallback"):
        out.pop("raceFallback", None)
    return out


def _without_time(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if '["writtenAt"]' not in line)


def write_addon_file(addon_path, results: dict) -> bool:
    """
    Schreibt data/companion_sim.lua, wenn sich der Inhalt geändert hat.
    True, wenn danach der aktuelle Stand dort liegt.
    """

    if not addon_path:
        return False
    target = Path(addon_path) / "data" / FILE_NAME
    if not target.parent.is_dir():
        return False
    content = render(results)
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
