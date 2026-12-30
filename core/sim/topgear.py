"""
Welche Teile aus Taschen und Bank sind die besten? (1.12.0)

Wunsch: „verschiedene Teile im Inventar anklicken und durchsimmen … im
Prinzip so, wie es bei Raidbots der Fall ist“. Aus den angeklickten Teilen
und der getragenen Ausrüstung entsteht jede mögliche Zusammenstellung, und
wowsims rechnet sie im Bulk-Sim gegeneinander - mit Effekten und Setboni,
die in keinem Statgewicht stecken.

Gerechnet wird in zwei Schritten:

1. Jede Änderung für sich: je Platz ein anderes Teil, bei Ringen, Schmuck
   und Waffen jedes Paar. Das ist die Rangliste je Platz.
2. Alle Kombinationen davon. Sind es mehr als `LIMITS`, fallen vorher die
   schwächsten Teile aus Schritt 1 weg; Teile eines Sets zuletzt, denn ihr
   Bonus zeigt sich erst zusammen.

Was das Addon liefert, steht in docs/sim-bridge.md (`stock`). Teile, die
wowsims nicht kennt oder die Klasse nicht trägt, werden genannt und nicht
gerechnet - nie als 0 gezählt.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from itertools import product as every
from math import prod

from google.protobuf import json_format

from core.sim import build as sim_build
from core.sim import enchants, names
from core.sim import items as sim_items
from core.sim.pb import api_pb2, common_pb2

PAIRS = {"Finger": ("Finger0Slot", "Finger1Slot"), "Trinket": ("Trinket0Slot", "Trinket1Slot"),
         "Weapon": ("MainHandSlot", "SecondaryHandSlot")}

GROUPS = {
    "HeadSlot": "Kopf", "NeckSlot": "Hals", "ShoulderSlot": "Schultern", "BackSlot": "Rücken", "ChestSlot": "Brust",
    "WristSlot": "Handgelenke", "HandsSlot": "Hände", "WaistSlot": "Taille", "LegsSlot": "Beine", "FeetSlot": "Füße",
    "Finger": "Ringe", "Trinket": "Schmuck", "Weapon": "Waffen", "RangedSlot": "Distanz",
}

# Wohin ein Gegenstand gehört, wie das Spiel es nennt ("INVTYPE_" fehlt hier).
_LOC = {
    "HEAD": "HeadSlot", "NECK": "NeckSlot", "SHOULDER": "ShoulderSlot", "CLOAK": "BackSlot", "CHEST": "ChestSlot",
    "ROBE": "ChestSlot", "WRIST": "WristSlot", "HAND": "HandsSlot", "WAIST": "WaistSlot", "LEGS": "LegsSlot",
    "FEET": "FeetSlot", "FINGER": "Finger", "TRINKET": "Trinket", "WEAPON": "Weapon", "2HWEAPON": "Weapon",
    "WEAPONMAINHAND": "Weapon", "WEAPONOFFHAND": "Weapon", "SHIELD": "Weapon", "HOLDABLE": "Weapon",
    "RANGED": "RangedSlot", "RANGEDRIGHT": "RangedSlot", "THROWN": "RangedSlot", "RELIC": "RangedSlot",
}

# ItemType von wowsims -> Gruppe (Zahlen wie in core/sim/items.py)
_TYPE = dict(enumerate(list(GROUPS), 1))

MAIN, ONE, OFF, TWO = 1, 2, 3, 4            # HandType von wowsims
_HAND = {"WEAPON": ONE, "2HWEAPON": TWO, "WEAPONMAINHAND": MAIN, "WEAPONOFFHAND": OFF, "SHIELD": OFF, "HOLDABLE": OFF}

# So viele Zusammenstellungen rechnet ein Lauf (gemessen Dezember 2026, vier
# Kerne: 1.000 in 40 s; erlittener Schaden braucht dreimal so lang).
LIMITS = {"dps": 2000, "hps": 2000, "tps": 2000, "dtps": 700}

MAX_CHOSEN = 60         # angeklickte Teile
MAX_PAIR = 8            # davon je Ringe, Schmuck, Waffen
TOP = 20                # Plätze der Rangliste
ASKED = 60              # so viele kommen von wowsims zurück; daraus die mit den wenigsten Wechseln zuerst

# Wenige Einzelvergleiche werden genauer gemessen: vierfache Zeit, halber Fehler.
FINE_UNTIL, FINE_ERROR = 25, 0.5


@dataclass(frozen=True)
class Piece:

    text: str                       # Itemstring - der Schlüssel des Teils

    name: str = ""

    quality: int | None = None

    ilvl: int | None = None

    loc: str = ""

    where: str = ""                 # "bags", "bank", "worn"

    count: int = 1

    unusable: bool = False          # der Client sagt: kann dieser Charakter nicht benutzen

    copy: int = 0                   # zweites Stück desselben Teils

    @property
    def id(self) -> int:
        parsed = sim_build.parse_item_string(self.text)
        return parsed[0] if parsed else 0

    @property
    def label(self) -> str:
        return self.name or names.item(self.id) or names.item_english(self.id) or f"Gegenstand {self.id}"

    @property
    def icon(self) -> str:
        return names.item_icon(self.id)

    @property
    def group(self) -> str:
        return _LOC.get(self.loc.removeprefix("INVTYPE_"), "")

    @property
    def hand(self) -> int:
        return _HAND.get(self.loc.removeprefix("INVTYPE_"), 0)

    def as_dict(self) -> dict:
        return {"name": self.label, "quality": self.quality, "ilvl": self.ilvl, "where": self.where, "icon": self.icon}


def worn_of(req) -> dict:
    """{Platz: Piece} der getragenen Ausrüstung."""

    out = {}
    for slot, text in (getattr(req, "gear", None) or {}).items():
        if slot not in sim_build.SLOTS or not sim_build.parse_item_string(text):
            continue
        info = (getattr(req, "items", None) or {}).get(slot) or {}
        out[slot] = Piece(text, info.get("name", ""), info.get("quality"), info.get("ilvl"), info.get("loc", ""), "worn")
    return out


def stock_of(req) -> list[Piece]:
    """Alles Anlegbare aus Taschen und Bank, je Platz das Höchste zuerst."""

    out: dict[str, Piece] = {}
    for where in ("bags", "bank"):
        for raw in (getattr(req, "stock", None) or {}).get(where) or []:
            piece = Piece(raw["item"], raw.get("name", ""), raw.get("quality"), raw.get("ilvl"), raw.get("loc", ""), where,
                          raw.get("count", 1), raw.get("unusable", False))
            if not piece.group or not piece.id:
                continue
            have = out.get(piece.text)
            out[piece.text] = replace(have, count=have.count + piece.count) if have else piece
    return sorted(out.values(), key=lambda p: (-(p.ilvl or 0), -(p.quality or 0), p.label))


def slots_of(group: str) -> tuple:
    return PAIRS.get(group, (group,))


def _change(worn: dict, target: dict) -> dict:
    """Nur, was anders ist als getragen: {Platz: Piece oder None (leer)}."""

    out = {}
    for slot, piece in target.items():
        have = worn.get(slot)
        if (piece.text if piece else None) != (have.text if have else None):
            out[slot] = piece
    return out


def _pool(slots: tuple, worn: dict, chosen: list) -> list:
    pool = [replace(worn[s], copy=-1 - i) for i, s in enumerate(slots) if s in worn]
    for piece in chosen:
        pool.append(piece)
        if piece.count > 1:
            pool.append(replace(piece, copy=1))
    return pool


def _jewelry(slots: tuple, worn: dict, chosen: list, clash) -> list:
    pool, first = _pool(slots, worn, chosen), {}
    pairs = [(a, b) for i, a in enumerate(pool) for b in pool[i + 1:] if not clash(a, b)]
    if len(pool) == 1:
        return [_change(worn, {slots[0]: pool[0], slots[1]: None})]
    for a, b in pairs:
        # Wer schon getragen wird, bleibt an seinem Finger.
        if (a.copy == -2) or (b.copy == -1):
            a, b = b, a
        change = _change(worn, {slots[0]: a, slots[1]: b})
        first.setdefault(tuple(sorted((a.text, b.text))), change)
    return list(first.values())


def _weapons(slots: tuple, worn: dict, chosen: list, clash, hand, dual: bool) -> list:
    pool, out = _pool(slots, worn, chosen), []
    offs = [p for p in pool if hand(p) == OFF or (dual and hand(p) == ONE)]
    for piece in pool:
        kind = hand(piece)
        if kind == TWO:
            out.append({slots[0]: piece, slots[1]: None})
        elif kind in (MAIN, ONE):
            pairs = [{slots[0]: piece, slots[1]: o} for o in offs if o is not piece and not clash(piece, o)]
            out += pairs or [{slots[0]: piece, slots[1]: None}]
    return [_change(worn, t) for t in out]


def options(group: str, worn: dict, chosen: list, dual: bool, clash=lambda a, b: False, hand=lambda p: p.hand) -> list:
    """Was an dieser Stelle möglich ist, als Änderungen; die erste ({}) ist das Getragene."""

    slots = slots_of(group)
    if not chosen:
        return [{}]
    if group == "Weapon":
        found = _weapons(slots, worn, chosen, clash, hand, dual)
    elif group in PAIRS:
        found = _jewelry(slots, worn, chosen, clash)
    else:
        found = [_change(worn, {group: p}) for p in chosen]
    out, seen = [{}], {()}
    for change in found:
        key = tuple(sorted((s, p.text if p else "") for s, p in change.items()))
        if key not in seen:
            seen.add(key)
            out.append(change)
    return out


def dual_wield(req, hand=lambda p: p.hand) -> bool:
    """Trägt er zwei Waffen? Das sagt das Spiel; schweigt es, zählt, was in der Schildhand liegt."""

    told = (getattr(req, "stock", None) or {}).get("dual")
    if isinstance(told, bool):
        return told
    off = worn_of(req).get("SecondaryHandSlot")
    return bool(off) and hand(off) == ONE


def grouped(chosen: list, group=lambda p: p.group) -> dict:
    out = {g: [] for g in GROUPS}
    for piece in chosen:
        if group(piece) in out:
            out[group(piece)].append(piece)
    return out


def too_many(chosen: list) -> str:
    """Warum so viele auf einmal nicht gehen - "" wenn doch."""

    if len(chosen) > MAX_CHOSEN:
        return f"Höchstens {MAX_CHOSEN} Teile auf einmal."
    for name in PAIRS:
        if len(grouped(chosen)[name]) > MAX_PAIR:
            return f"{GROUPS[name]}: höchstens {MAX_PAIR} auf einmal."
    return ""


def most(pieces: list) -> list:
    """So viele davon, wie auf einmal gehen: reihum je Platz, die höchsten zuerst."""

    rows = [ps[:MAX_PAIR] if g in PAIRS else ps for g, ps in grouped(pieces).items()]
    turns = max((len(r) for r in rows), default=0)
    return [r[i] for i in range(turns) for r in rows if i < len(r)][:MAX_CHOSEN]


def combinations(req, chosen: list) -> int:
    """So viele Zusammenstellungen ergibt die Auswahl (ohne die getragene). Geschätzt nach dem, was das Spiel sagt."""

    worn, dual = worn_of(req), dual_wield(req)
    return prod(len(options(g, worn, ps, dual)) for g, ps in grouped(chosen).items()) - 1


# --------------------------------------------------
# Für wowsims
# --------------------------------------------------

@dataclass
class Plan:

    base: object = None                             # api_pb2.BulkSimRequest ohne Kandidaten

    worn: dict = field(default_factory=dict)

    options: dict = field(default_factory=dict)     # Gruppe -> [Änderung]

    specs: dict = field(default_factory=dict)       # (Itemstring, Platz) -> ItemSpec

    sets: dict = field(default_factory=dict)        # Itemstring -> Name des Sets, wenn mehrere davon dabei sind

    warnings: list = field(default_factory=list)

    metric: str = "dps"

    carried: bool = False                           # eine Verzauberung wurde übernommen

    @property
    def total(self) -> int:
        return prod(len(o) for o in self.options.values()) - 1


def plan(built, req, db, chosen: list, metric: str = "", carry: bool = True) -> Plan:

    out = Plan(metric=metric or enchants.metric_of(built.template))
    class_id = sim_items.CLASS_IDS.get(req.class_token.upper(), 0)

    def row(piece):
        return db.items.get(piece.id) or {}

    def hand(piece):
        return int(row(piece).get("handType") or 0) or piece.hand

    def clash(a, b):
        """Tragen lässt sich nur eins davon ("einzigartig angelegt")."""
        x, y = row(a), row(b)
        if a.id == b.id:
            return bool(x.get("unique")) and not (a.copy < 0 and b.copy < 0)
        return bool(x.get("limitCategory")) and x["limitCategory"] == y.get("limitCategory") \
            and int(x.get("limitQuantity") or 1) < 2

    # Was wowsims nicht kennt, fehlt schon in der Grundausrüstung (built.warnings).
    out.worn = {s: p for s, p in worn_of(req).items() if p.id in db.items}
    usable = []
    for piece in chosen:
        item = row(piece)
        suffix = sim_build.parse_item_string(piece.text)[2]
        if not item:
            out.warnings.append(f"„{piece.label}“ kennt wowsims nicht – nicht gerechnet.")
        elif not sim_items.can_wear(item, class_id):
            out.warnings.append(f"„{piece.label}“ kann deine Klasse nicht tragen – nicht gerechnet.")
        elif suffix and suffix not in db.random_suffixes and -suffix not in db.random_suffixes:
            out.warnings.append(f"„{piece.label}“: Diese Zufallswerte kennt wowsims nicht – nicht gerechnet.")
        else:
            usable.append(piece)

    dual = dual_wield(req, hand)
    for group, pieces in grouped(usable, lambda p: _TYPE.get(row(p).get("type"), "")).items():
        found = options(group, out.worn, pieces, dual, clash, hand)
        if len(found) > 1:
            out.options[group] = found
        used = {p.text for change in found for p in change.values() if p}
        for piece in pieces:
            if piece.text not in used and piece.text not in {p.text for p in out.worn.values()}:
                why = "dafür fehlt eine Einhandwaffe" if group == "Weapon" else "passt nicht zu dem, was du trägst"
                out.warnings.append(f"„{piece.label}“: {why} – nicht gerechnet.")

    bulk = api_pb2.BulkSimRequest()
    bulk.base_request.CopyFrom(sim_build.raid_request(built))
    bulk.base_request.sim_options.iterations = 0
    bulk.ranking_metric = api_pb2.PrecisionMetric.Value(enchants.METRICS[out.metric])
    precision = bulk.base_request.sim_options.precision
    precision.metric = bulk.ranking_metric
    precision.target_error_pct = enchants.TARGET_ERROR
    precision.max_iteration_multiplier = enchants.MAX_MULTIPLIER
    me = bulk.base_request.raid.parties[0].players[0]
    have_items = {i.id for i in me.database.items}
    have_enchants = {e.effect_id for e in me.database.enchants}

    def spec(piece, slot):
        item_id, enchant, suffix = sim_build.parse_item_string(piece.text)
        made = common_pb2.ItemSpec(id=item_id)
        if suffix:
            made.random_suffix = suffix if suffix in db.random_suffixes else -suffix
        enchant = enchant if enchant in db.enchants else 0
        if not enchant and carry and piece.copy >= 0:
            now = me.equipment.items[sim_build.SLOTS[slot]].enchant
            if now and any(int(r["effectId"]) == now and enchants.fits(r, row(piece), slot) for r in db.enchant_rows):
                enchant, out.carried = now, True
        made.enchant = enchant
        if item_id not in have_items:
            json_format.ParseDict(db.items[item_id], me.database.items.add(), ignore_unknown_fields=True)
            have_items.add(item_id)
        if enchant and enchant not in have_enchants:
            json_format.ParseDict(db.enchants[enchant], me.database.enchants.add(), ignore_unknown_fields=True)
            have_enchants.add(enchant)
        return made

    of_set: dict[str, set] = {}
    for piece in [*out.worn.values(), *(p for o in out.options.values() for c in o for p in c.values() if p)]:
        if row(piece).get("setName"):
            of_set.setdefault(row(piece)["setName"], set()).add(piece.text)
    out.sets = {text: name for name, texts in of_set.items() if len(texts) > 1 for text in texts}
    for found in out.options.values():
        for change in found:
            for slot, piece in change.items():
                if piece and (piece, slot) not in out.specs:
                    out.specs[piece, slot] = spec(piece, slot)
    out.base = bulk
    return out


def request(plan_: Plan, loadouts: list, top: int = 0):
    """Ein Bulk-Sim: je Zusammenstellung die getragene Ausrüstung mit ihren Änderungen. `top` = 0: alle zurück."""

    bulk = api_pb2.BulkSimRequest()
    bulk.CopyFrom(plan_.base)
    if not top:
        if len(loadouts) <= FINE_UNTIL:
            bulk.base_request.sim_options.precision.target_error_pct = FINE_ERROR
        bulk.all_results = True
    bulk.top_results = min(top or len(loadouts), len(loadouts))
    gear = bulk.base_request.raid.parties[0].players[0].equipment
    for index, change in enumerate(loadouts, 1):
        cand = bulk.candidates.add()
        cand.index = index
        cand.gear.CopyFrom(gear)
        for slot, piece in change.items():
            place = cand.gear.items[sim_build.SLOTS[slot]]
            if piece is None:
                place.Clear()
            else:
                place.CopyFrom(plan_.specs[piece, slot])
    return bulk


def read(result, loadouts: list, metric: str) -> tuple[float, list]:
    """(Grundwert, [{"pct", "se", "tie", "change"}]), das Beste zuerst. Beim erlittenen Schaden ist weniger besser."""

    base = result.baseline.dps_metrics.avg if result.HasField("baseline") else 0.0
    if not base:
        return 0.0, []
    sign = -1.0 if metric == "dtps" else 1.0
    rows = []
    for row in result.top_results:
        if 1 <= row.candidate_index <= len(loadouts):
            rows.append({"pct": round(sign * row.paired_diff_to_baseline / base * 100, 3),
                         "se": round(row.paired_error_to_baseline / base * 100, 3), "tie": int(row.tie_group),
                         "change": loadouts[row.candidate_index - 1]})
    # Gleich gut: zuerst, wer weniger umziehen lässt - ein Umhang mit 0,0 % gehört nicht in die Empfehlung.
    rows.sort(key=lambda r: (-round(r["pct"], 1), len(r["change"]), -r["pct"]))
    return base, rows


def singles(plan_: Plan) -> list:
    return [change for found in plan_.options.values() for change in found if change]


def _key(change: dict) -> tuple:
    return tuple(sorted((s, p.text if p else "") for s, p in change.items()))


def reduce(plan_: Plan, measured: list, limit: int) -> int:
    """
    Die schwächsten Möglichkeiten streichen, bis höchstens `limit`
    Zusammenstellungen bleiben; Setteile zuletzt. Gibt zurück, wie viele
    Möglichkeiten gestrichen sind.
    """

    pct = {_key(r["change"]): r["pct"] for r in measured}

    def worth(group, change):
        pieces = change.values() if change else (plan_.worn.get(s) for s in slots_of(group))
        # Gleich gut wie das Getragene: das Getragene bleibt.
        gain = pct.get(_key(change), 0.0 if not change else -1000.0)
        return any(p and p.text in plan_.sets for p in pieces), round(gain, 1), not change, gain

    dropped = 0
    while plan_.total > limit:
        _worth, group, change = min(((worth(g, c), g, c) for g, o in plan_.options.items() if len(o) > 1 for c in o),
                                    key=lambda x: x[0])
        plan_.options[group].remove(change)
        dropped += 1
    return dropped


def loadouts(plan_: Plan) -> list:
    """Alle Zusammenstellungen außer der getragenen."""

    out = []
    for parts in every(*plan_.options.values()):
        change = {slot: piece for part in parts for slot, piece in part.items()}
        if change:
            out.append(change)
    return out


# --------------------------------------------------
# Ergebnis
# --------------------------------------------------

def _row(row: dict, pieces: dict) -> dict:
    parts = {}
    for slot, piece in row["change"].items():
        parts[slot] = piece.text if piece else None
        if piece:
            pieces.setdefault(piece.text, piece.as_dict())
    return {"pct": row["pct"], "se": row["se"], "tie": row.get("tie", 0), "parts": parts}


def summarize(plan_: Plan, options_: dict, base: float, single: list, best: list, measured: int, dropped: int,
              possible: int) -> dict:
    """`options_`: die Möglichkeiten vor dem Streichen - die Rangliste je Platz nennt alle."""

    pieces = {p.text: p.as_dict() for p in plan_.worn.values()}
    pct = {_key(r["change"]): r for r in single}
    groups = {}
    for group, found in options_.items():
        rows = [{"pct": 0.0, "se": 0.0, "now": True, "parts": {}}]
        rows += [_row(pct[_key(c)], pieces) for c in found if c and _key(c) in pct]
        rows.sort(key=lambda r: -r["pct"])
        groups[group] = rows
    return {
        "metric": plan_.metric, "base": round(base, 2), "best": [_row(r, pieces) for r in best[:TOP]], "groups": groups,
        "pieces": pieces, "worn": {s: p.text for s, p in plan_.worn.items()}, "measured": measured,
        "possible": possible, "dropped": dropped, "carried": plan_.carried,
    }


def clear(row: dict) -> bool:
    return enchants.clear(row)


def winner(rec: dict) -> dict | None:
    """Die beste Zusammenstellung, wenn sie messbar besser ist als die getragene."""

    best = rec["best"][0] if rec.get("best") else None
    return best if best and best["pct"] > 0 and clear(best) else None


def level_with(rec: dict) -> list:
    """Zusammenstellungen, die vom ersten Platz nicht zu unterscheiden sind (ohne ihn)."""

    best = rec.get("best") or []
    return [r for r in best[1:] if r["tie"] and r["tie"] == best[0]["tie"]]


def full(rec: dict, group: str, row: dict) -> dict:
    """{Platz: Itemstring oder None}: was mit dieser Zeile an allen Plätzen der Gruppe liegt."""

    return {s: row["parts"].get(s, rec["worn"].get(s)) for s in slots_of(group)}
