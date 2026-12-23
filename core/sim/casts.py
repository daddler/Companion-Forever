"""
Was der Sim gezaubert hat (1.8.0): die Fähigkeiten im Mittel aller
Durchläufe und **ein** Beispielkampf als Zeitstrahl.

Zwei Quellen, die nie vermischt werden:

- `summary_of(result)`: die Aktionen aus dem RaidSimResult des normalen
  Laufs - Mittelwerte über alle Durchläufe (Wirken je Kampf, Treffer,
  Krit, Schaden). Das sind Messwerte.
- `timeline_of(result)`: das Kampfprotokoll eines einzelnen Durchgangs
  (`debug_first_iteration`). Ein Beispiel, kein Mittelwert; der nächste
  Kampf fällt anders aus. Die Seite sagt das dazu.

Beides ist knapp gehalten, weil es je Lauf im Verlauf liegt
(core/sim/history.py). Namen stehen nicht darin, nur Schlüssel wie
"s14266", "i250943", "a14" - wie sie heißen, weiß core/sim/names.py.
Fehlt etwas, fehlt der Schlüssel: nie eine 0 für "nicht gemessen".
"""

from __future__ import annotations

import re

# Verhalten von wowsims (common.proto, OtherAction): nur, was eine Handlung ist.
ATTACK, SHOOT = 3, 4
_OTHER_ACTIONS = {ATTACK, SHOOT}

AURAS_MAX = 24          # Buff-Zeilen je Kampf, die wichtigsten zuerst
RESOURCE_POINTS = 160   # Stützpunkte je Ressourcenlinie

# "resisted_*" und "pierced_*" zählen Teilwiderstände und stecken schon in
# "hits"/"crits" (nachgezählt: Treffer + Krits + Verfehlt = gewirkt).
_HITS = ("hits", "glances", "glance_blocks", "blocks", "crushes")
_CRITS = ("crits", "blocked_crits")
_TICKS = ("ticks",)
_CRIT_TICKS = ("crit_ticks",)
_AVOIDED = ("misses", "dodges", "parries")

DAMAGE, HEALING = "damage", "healing"


# --------------------------------------------------
# Schlüssel
# --------------------------------------------------

def key_of(spell: int = 0, item: int = 0, other: int = 0, tag: int = 0) -> str:
    """Ein Schlüssel je Handlung. Der Zusatz (tag) zählt nur beim automatischen Angriff: 14 Waffenhand, 15 Schildhand."""

    if spell:
        return f"s{spell}"
    if item:
        return f"i{item}"
    if other in _OTHER_ACTIONS:
        return "shoot" if other == SHOOT else ("off" if tag == 15 else "main")
    return ""


# --------------------------------------------------
# Mittelwerte
# --------------------------------------------------

def _sum(targets, names) -> float:
    return sum(getattr(t, n) for t in targets for n in names)


def _unit_rows(unit, n: int, seconds: float) -> list[dict]:
    rows: dict[str, dict] = {}
    for a in unit.actions:
        key = key_of(a.id.spell_id, a.id.item_id, a.id.other_id, a.id.tag)
        if not key:
            continue
        t = a.targets
        # Schaden an sich selbst (Dämonische Rune) ist kein Schaden am Ziel.
        foes = [x for x in t if x.unit_index != unit.unit_index]
        row = rows.setdefault(key, {"k": key, "casts": 0.0, "hits": 0.0, "crits": 0.0, "ticks": 0.0,
                                    "avoided": 0.0, DAMAGE: 0.0, HEALING: 0.0})
        if not a.is_passive:
            row["casts"] += _sum(t, ("casts",))
        row["hits"] += _sum(t, _HITS)
        row["crits"] += _sum(t, _CRITS)
        row["ticks"] += _sum(t, _TICKS) + _sum(t, _CRIT_TICKS)
        row["_ct"] = row.get("_ct", 0.0) + _sum(t, _CRIT_TICKS)
        row["avoided"] += _sum(t, _AVOIDED + ("tick_misses",))
        row[DAMAGE] += _sum(foes, ("damage",))
        row["_td"] = row.get("_td", 0.0) + _sum(foes, ("tick_damage",))
        row[HEALING] += _sum(t, ("healing", "shielding"))
    out = []
    for row in rows.values():
        if not (row["casts"] or row[DAMAGE] or row[HEALING]):
            continue
        landed, crits = row["hits"] + row["crits"] + row["ticks"], row["crits"] + row["_ct"]
        if row["_td"] and row["_td"] >= row[DAMAGE] * 0.999:
            # Reiner Schaden über Zeit: der "Treffer" beim Auftragen trägt nichts bei.
            landed, crits = row["ticks"], row["_ct"]
        item = {"k": row["k"]}
        for name in ("casts", "hits", "crits", "ticks", "avoided"):
            if row[name]:
                item[name] = round(row[name] / n, 2)
        # Krit nur, wo etwas getroffen hat - sonst unbekannt, nicht 0 %.
        if landed and (row[DAMAGE] or row[HEALING]):
            item["crit"] = round(100 * crits / landed, 1)
        for name, short in ((DAMAGE, "dps"), (HEALING, "hps")):
            if row[name]:
                item[short] = round(row[name] / n / seconds, 2)
        if landed and (row[DAMAGE] or row[HEALING]):
            item["avg"] = round((row[DAMAGE] or row[HEALING]) / landed)
        out.append(item)
    out.sort(key=lambda r: (-(r.get("dps") or 0), -(r.get("hps") or 0), -(r.get("casts") or 0)))
    return out


def summary_of(result) -> dict:
    """
    RaidSimResult -> {"seconds", "units": [{"name", "dps", "rows"}],
    "auras": [{"k", "up"}]}. Erste Einheit ist der Spieler ("name": ""),
    dahinter seine Begleiter. {} , wenn nichts gemessen ist.
    """

    try:
        me = result.raid_metrics.parties[0].players[0]
    except (AttributeError, IndexError):
        return {}
    n = int(getattr(result, "iterations_done", 0) or 0)
    seconds = float(getattr(result, "avg_iteration_duration", 0) or 0)
    if n <= 0 or seconds <= 0:
        return {}

    units: dict[str, dict] = {}
    for name, unit in [("", me)] + [(p.name, p) for p in me.pets]:
        base = re.sub(r"\s+\d+$", "", name)     # "Hawk 1", "Hawk 2" sind dieselbe Beschwörung
        rows = _unit_rows(unit, n, seconds)
        if not rows:
            continue
        known = units.setdefault(base, {"name": base, "rows": []})
        known["rows"] = _merge_rows(known["rows"], rows)
    if not units:
        return {}
    for unit in units.values():
        unit["dps"] = round(sum(r.get("dps") or 0 for r in unit["rows"]), 1)

    auras = []
    for a in me.auras:
        key = key_of(a.id.spell_id, a.id.item_id)
        up = 100 * a.uptime_seconds_avg / seconds
        # Dauerbuffs (immer an) sagen nichts über die Spielweise.
        if key and 0.5 <= up < 98:
            auras.append({"k": key, "up": round(min(up, 100), 1), "procs": round(a.procs_avg, 1)})
    seen, unique = set(), []
    for a in sorted(auras, key=lambda a: -a["up"]):
        if a["k"] not in seen:
            seen.add(a["k"])
            unique.append(a)
    return {"seconds": round(seconds, 1), "units": list(units.values()), "auras": unique[:40]}


def merge_named(rows: list, label) -> list:
    """
    Zeilen mit demselben Namen zu einer: "Weihe" steht im Sim einmal als
    gewirkter Zauber und einmal als dessen Schaden. `label`: Schlüssel -> Name.
    Der Schlüssel der Zeile mit dem Schaden bleibt.
    """

    out: dict[str, dict] = {}
    for row in rows:
        name = label(row["k"])
        if name in out:
            out[name] = _merge_rows([out[name]], [dict(row, k=out[name]["k"])])[0]
        else:
            out[name] = dict(row)
    return sorted(out.values(), key=lambda r: (-(r.get("dps") or 0), -(r.get("hps") or 0), -(r.get("casts") or 0)))


def _merge_rows(have: list, new: list) -> list:
    if not have:
        return new
    by = {r["k"]: r for r in have}
    for r in new:
        old = by.get(r["k"])
        if old is None:
            by[r["k"]] = r
            continue
        landed_old = sum(old.get(x) or 0 for x in ("hits", "crits", "ticks"))
        landed_new = sum(r.get(x) or 0 for x in ("hits", "crits", "ticks"))
        both = landed_old + landed_new
        for field in ("crit", "avg"):
            if both and (field in old or field in r):
                old[field] = round(((old.get(field) or 0) * landed_old + (r.get(field) or 0) * landed_new) / both, 1)
        for field in ("casts", "hits", "crits", "ticks", "avoided", "dps", "hps"):
            if field in old or field in r:
                old[field] = round((old.get(field) or 0) + (r.get(field) or 0), 2)
    return sorted(by.values(), key=lambda r: (-(r.get("dps") or 0), -(r.get("hps") or 0), -(r.get("casts") or 0)))


# --------------------------------------------------
# Beispielkampf
# --------------------------------------------------

_LINE = re.compile(r"^\[(-?\d+(?:\.\d+)?)\] \[([^\]]*)\] (.*)$")
_UNIT = re.compile(r"^(.*?)\(#(\d+)\)(?: - (.+))?$")
_ID = r"\{(SpellID|ItemID|OtherID): (\d+)(?:, Tag: (-?\d+))?\}"
_CAST = re.compile(r"^Casting " + _ID + r" \(Cost = [\d.]+, Cast Time = ([^,]+), GCD = ([^,]+),")
_LAND = re.compile(r"^\[([^\]]*)\] " + _ID + r" (tick )?(Hit|Crit|Glance|Block|Crush|Miss|Dodge|Parry|"
                   r"Partial Block|Critical Block)\b(?:.*? for ([\d.]+) (damage|healing))?")
_AURA = re.compile(r"^Aura (gained|faded): " + _ID)
_POOL = re.compile(r"^(?:Gained|Spent) [\d.]+ (mana|energy|rage|focus) from .*?\(([\d.]+) --> ([\d.]+)\) of ([\d.]+) total")
_TIME = re.compile(r"([\d.]+)(ms|µs|ns|h|m|s)")
_UNITS = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 1e-3, "µs": 1e-6, "ns": 1e-9}

HIT, CRIT, AVOID = 0, 1, 2


def _seconds(text: str) -> float:
    """Dauer, wie Go sie schreibt: "1.5s", "500ms", "1m2.5s"."""

    return sum(float(v) * _UNITS[u] for v, u in _TIME.findall(text))


def _key(kind: str, number: str, tag: str | None) -> str:
    n, t = int(number), int(tag or 0)
    return key_of(n if kind == "SpellID" else 0, n if kind == "ItemID" else 0, n if kind == "OtherID" else 0, t)


def timeline_of(result, player_index: int = 1) -> dict:
    """
    Das Protokoll eines Kampfes ->
      {"end", "dps", "units": ["", "Bat"],
       "casts": [[t, Wirkzeit, GCD, Einheit, Schlüssel]],
       "hits":  [[t, Schaden, Art, Einheit, Schlüssel, Tick 0/1]],
       "auras": [[Schlüssel, eigene 0/1, [[von, bis], …]]],
       "pool":  {"name", "max", "points": [[t, Stand]]}}
    Art: 0 Treffer, 1 kritisch, 2 verfehlt/ausgewichen. {} ohne Protokoll.
    """

    logs = getattr(result, "logs", "") or ""
    end = float(getattr(result, "first_iteration_duration", 0) or 0)
    if not logs or end <= 0:
        return {}

    try:
        me = result.raid_metrics.parties[0].players[0]
    except (AttributeError, IndexError):
        return {}
    # Nur echte Handlungen: das Vormerken von "Raptorstoß" (Tag 1) heißt im
    # Protokoll auch "Casting", steht aber nicht unter den Aktionen.
    acts = {(a.id.spell_id, a.id.item_id, a.id.other_id, max(a.id.tag, 0)) for a in me.actions if not a.is_passive}

    units: list[str] = [""]
    casts, hits, pool = [], [], {}
    open_auras: dict[tuple, float] = {}
    auras: dict[tuple, list] = {}
    own_spells = {key_of(a.id.spell_id, a.id.item_id) for a in me.actions if not a.is_passive} - {""}

    def unit_index(label: str):
        m = _UNIT.match(label)
        if not m or int(m.group(2)) != player_index:
            return None
        name = re.sub(r"\s+\d+$", "", m.group(3) or "")
        if name not in units:
            units.append(name)
        return units.index(name)

    for raw in logs.splitlines():
        line = _LINE.match(raw)
        if not line:
            continue
        at, who, text = float(line.group(1)), line.group(2), line.group(3)
        unit = unit_index(who)

        if unit is not None:
            m = _CAST.match(text)
            if m:
                kind, num, tag = m.group(1), m.group(2), m.group(3)
                key = _key(kind, num, tag)
                ident = (int(num) if kind == "SpellID" else 0, int(num) if kind == "ItemID" else 0,
                         int(num) if kind == "OtherID" else 0, max(int(tag or 0), 0))
                if key and (unit > 0 or ident in acts):
                    casts.append([round(at, 2), round(_seconds(m.group(4)), 2), round(_seconds(m.group(5)), 2), unit, key])
                continue
            m = _LAND.match(text)
            if m and at >= 0:
                key = _key(m.group(2), m.group(3), m.group(4))
                if m.group(8) == "damage" and m.group(1) == who:
                    continue                      # Schaden an sich selbst
                if key and m.group(8) != "healing":
                    art = m.group(6)
                    amount = float(m.group(7)) if m.group(7) else 0.0
                    if art in ("Miss", "Dodge", "Parry") or not m.group(7):
                        hits.append([round(at, 2), 0, AVOID, unit, key, 1 if m.group(5) else 0])
                    else:
                        hits.append([round(at, 2), round(amount), CRIT if art.startswith("Crit") else HIT, unit, key,
                                     1 if m.group(5) else 0])
                elif key and m.group(7):
                    hits.append([round(at, 2), round(float(m.group(7))), CRIT if m.group(6) == "Crit" else HIT, unit,
                                 key, 1 if m.group(5) else 0, 1])
                continue
            if unit == 0:
                m = _POOL.match(text)
                if m:
                    name = m.group(1)
                    entry = pool.setdefault(name, {"name": name, "max": float(m.group(4)), "points": []})
                    entry["max"] = max(entry["max"], float(m.group(4)))
                    entry["points"].append([round(at, 1), round(float(m.group(3)))])
                    continue

        m = _AURA.match(text)
        if not m or int(m.group(4) or 0) < 0:      # Tag -1: Buffs, die von außen kommen
            continue
        key = _key(m.group(2), m.group(3), m.group(4))
        target = who.startswith("Target")
        if not key or not (unit is not None or (target and key in own_spells)):
            continue
        # Je Ziel getrennt mitgezählt: sonst beendet das Ablaufen am einen den Balken am anderen.
        slot = (key, "ziel" if target else ("du" if unit == 0 else "tier"), who)
        if m.group(1) == "gained":
            open_auras.setdefault(slot, at)
        else:
            start = open_auras.pop(slot, None)
            if start is not None:
                auras.setdefault(slot[:2], []).append([start, at])
    for slot, start in open_auras.items():
        auras.setdefault(slot[:2], []).append([start, end])

    rows = []
    for (key, where), spans in auras.items():
        # Auf mehreren Zielen zugleich zählt einmal: "an mindestens einem Ziel".
        spans = _joined([[round(max(a, 0.0), 2), round(min(b, end), 2)] for a, b in spans if b > 0 and b > a])
        up = sum(b - a for a, b in spans)
        # Kurzes Aufblitzen (Warteschlangen, 0 s) und Dauerbuffs sind kein Verlauf.
        if spans and up >= 1.0 and up < 0.98 * end:
            rows.append([key, where, spans])
    rows.sort(key=lambda r: ({"du": 0, "ziel": 1, "tier": 2}[r[1]], r[2][0][0]))
    if len(rows) > AURAS_MAX:
        keep = sorted(rows, key=lambda r: -sum(b - a for a, b in r[2]))[:AURAS_MAX]
        rows = [r for r in rows if r in keep]

    if not casts and not hits:
        return {}
    out = {"end": round(end, 2), "units": units, "casts": casts, "hits": hits, "auras": rows}
    out["dps"] = round(sum(h[1] for h in hits if len(h) < 7) / end, 1)
    if pool:
        # Mehrere Ressourcen (Druide): die mit den meisten Bewegungen.
        best = max(pool.values(), key=lambda p: len(p["points"]))
        best["points"] = _thin(best["points"], RESOURCE_POINTS)
        out["pool"] = best
    return out


def _joined(spans: list) -> list:
    """Überlappende Zeiträume zu einem."""

    out: list = []
    for a, b in sorted(spans):
        if out and a < out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _thin(points: list, limit: int) -> list:
    if len(points) <= limit:
        return points
    step = len(points) / limit
    return [points[int(i * step)] for i in range(limit)] + [points[-1]]


# --------------------------------------------------
# Für die Anzeige
# --------------------------------------------------

AUTO_KEYS = ("main", "off", "shoot")


def rate(example: dict, healing: bool = False) -> float:
    """Schaden (oder Heilung) pro Sekunde des Beispielkampfes."""

    end = example.get("end") or 0
    total = sum(h[1] for h in example.get("hits") or [] if (len(h) > 6) == healing)
    return round(total / end, 1) if end > 0 else 0.0


def lanes(example: dict, label, healing: bool = False) -> dict:
    """
    Der Beispielkampf in Zeilen je Name (`label`: Schlüssel -> Name):
      {"sequence": [(t, Wirkzeit, GCD, Schlüssel)],
       "rows": [{"key", "name", "unit", "kind", "casts": [(t, Wirkzeit, GCD)],
                 "hits": [(t, Betrag, Art, Tick, Heilung)], "damage", "count"}],
       "auras": [{"key", "name", "where", "spans", "up"}]}
    kind: "cast" selbst gewirkt, "auto" automatischer Angriff, "proc" kommt von
    allein. "damage" ist bei `healing` die Heilung: woran der Lauf gemessen
    wird. Reihenfolge: eigene Zauber nach Schaden, dann ohne Schaden, dann
    was von allein kommt; danach die Begleiter.
    """

    rows: dict[tuple, dict] = {}

    def row(unit: int, key: str) -> dict:
        name = label(key)
        found = rows.get((unit, name))
        if found is None:
            found = rows[(unit, name)] = {"key": key, "name": name, "unit": unit, "kind": "proc", "casts": [],
                                          "hits": [], "damage": 0, "count": 0}
        return found

    sequence = []
    for t, cast, gcd, unit, key in example.get("casts") or []:
        r = row(unit, key)
        r["casts"].append((t, cast, gcd))
        r["count"] += 1
        r["kind"] = "auto" if key in AUTO_KEYS else "cast"
        if unit == 0 and key not in AUTO_KEYS:
            sequence.append((t, cast, gcd, key))
    for hit in example.get("hits") or []:
        t, amount, art, unit, key, tick = hit[:6]
        healed = len(hit) > 6
        r = row(unit, key)
        r["hits"].append((t, amount, art, bool(tick), healed))
        if healed == healing:
            r["damage"] += amount
    order = {"cast": 0, "auto": 1, "proc": 2}
    ordered = sorted(rows.values(), key=lambda r: (r["unit"], order[r["kind"]], r["damage"] <= 0, -r["damage"],
                                                   -r["count"], r["name"]))
    # Was von allein kommt, zählt nur mit dem, woran gemessen wird: Heilung durch
    # "Richturteil des Lichts" erzählt beim Kämpfer nichts über die Spielweise.
    ordered = [r for r in ordered if r["kind"] != "proc" or r["damage"] > 0]

    end = example.get("end") or 0
    auras: dict[tuple, dict] = {}
    for key, where, spans in example.get("auras") or []:
        name = label(key)
        known = auras.setdefault((where, name), {"key": key, "name": name, "where": where, "spans": []})
        known["spans"] = sorted(known["spans"] + [tuple(x) for x in spans])
    for a in auras.values():
        a["up"] = round(100 * _covered(a["spans"]) / end, 1) if end else 0
    return {"sequence": sequence, "rows": ordered, "auras": list(auras.values())}


def _covered(spans: list) -> float:
    total, last = 0.0, None
    for a, b in spans:
        if last is None or a > last:
            total += b - a
            last = b
        elif b > last:
            total += b - last
            last = b
    return total


def damage_curve(example: dict, step: float = 2.0, healing: bool = False) -> list[tuple[float, float]]:
    """Schaden (oder Heilung) je Sekunde, gemittelt über Fenster von `step` Sekunden."""

    end = example.get("end") or 0
    if end <= 0:
        return []
    n = max(1, int(end / step + 0.999))
    buckets = [0.0] * n
    for hit in example.get("hits") or []:
        if (len(hit) > 6) == healing and 0 <= hit[0] <= end:
            buckets[min(int(hit[0] / step), n - 1)] += hit[1]
    return [((i + 0.5) * step, b / min(step, end - i * step)) for i, b in enumerate(buckets)]
