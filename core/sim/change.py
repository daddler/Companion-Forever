"""
Was hat sich seit dem letzten Sim geändert - und ist ein neuer fällig? (1.7.0)

Zwei verschiedene Fragen, bewusst getrennt:

- **Fällig** entscheidet das Addon (Codex ab 1.1.29.0, `SP.UpdateDue`): es
  kennt die Tragezeit und schreibt `sim[Name-Realm].due` mit Zeitpunkt und
  Gründen. Diese Datei prüft nur, ob der Grund durch einen neueren Sim
  schon erledigt ist - die Datei des Spiels ändert sich erst beim nächsten
  Neuladen.
- **Geändert** ist ein reiner Vergleich der bereitgelegten Ausrüstung mit
  der gesimten, für die Anzeige. Er empfiehlt nichts.

Kein Qt hier.
"""

from __future__ import annotations

from core.sim import history
from core.sim.build import parse_item_string


# Zwei Plätze, deren Teile austauschbar sind: vertauscht ist nicht gewechselt.
PAIRS = (("Finger0Slot", "Finger1Slot"), ("Trinket0Slot", "Trinket1Slot"))

# Schlüssel des Addons -> Satzteil. Ein unbekannter Schlüssel (neueres Addon)
# wird nicht geraten, sondern fehlt im Text.
WHY = {
    "first": "noch kein Sim gerechnet",
    "talents": "Talente geändert",
    "hunter": "Tier, Munition oder Köcher geändert",
    "wowsims": "neuere Fassung von wowsims",
}


def slot_label(slot: str) -> str:
    return history.SLOT_LABELS.get(slot, slot)


def _order(slot: str) -> int:
    return history.SLOT_ORDER.index(slot) if slot in history.SLOT_ORDER else 99


def run_of(runs, record: dict | None) -> dict | None:
    """Der Lauf des Verlaufs zu diesem Ergebnis - er kennt die ganzen Itemstrings."""

    for run in runs or []:
        if history.is_current(run, record):
            return run
    return None


def _name(row: dict | None) -> str:
    row = row or {}
    return (row.get("game") or {}).get("name") or row.get("name") or ""


def gear_changes(request, record: dict | None, run: dict | None = None, names: dict | None = None) -> list[dict]:
    """
    [{"slot", "label", "kind", "before", "after"}] in der Reihenfolge des
    Charakterfensters. kind: "item" (anderer Gegenstand oder leer) oder
    "detail" (derselbe Gegenstand, andere Verzauberung/Zufallswerte - nur,
    wenn der Lauf den Itemstring gemerkt hat). before/after sind Namen,
    "Nummer 123" ohne bekannten Namen, "" für leer.
    """

    if not record or request is None or not getattr(request, "gear", None):
        return []

    strings = (run or {}).get("gearStrings") or {}
    if strings:
        was = {s: parse_item_string(t) for s, t in strings.items()}
    elif isinstance(record.get("gear"), dict):
        was = {s: (int(i), None, None) for s, i in record["gear"].items() if str(i).isdigit()}
    else:
        return []
    was = {s: v for s, v in was.items() if v}
    now = {s: v for s, v in ((s, parse_item_string(t)) for s, t in request.gear.items()) if v}
    source = {s: s for s in set(was) | set(now)}

    def differs(a, b):
        return (a or (0,))[0] != (b or (0,))[0]

    unknown = set(getattr(request, "unknown", None) or [])
    for a, b in PAIRS:
        if a in unknown or b in unknown:
            continue
        straight = differs(now.get(a), was.get(a)) + differs(now.get(b), was.get(b))
        crossed = differs(now.get(a), was.get(b)) + differs(now.get(b), was.get(a))
        if crossed < straight:
            source[a], source[b] = b, a

    rows = {row.get("slot"): row for row in (run or {}).get("gearRows") or []}
    said = getattr(request, "items", None) or {}

    def known(item_id):
        name = (names or {}).get(item_id) or (names or {}).get(str(item_id))
        return name if isinstance(name, str) and name else f"Nummer {item_id}"

    out = []
    for slot in sorted(set(was) | set(now) | set(source), key=_order):
        if slot in unknown:       # nicht geladen ist nicht leer
            continue
        old, new = was.get(source.get(slot, slot)), now.get(slot)
        if differs(old, new):
            kind = "item"
        elif old and new and old[1] is not None and old[1:] != new[1:]:
            kind = "detail"
        else:
            continue
        out.append({
            "slot": slot, "label": slot_label(slot), "kind": kind,
            "before": (_name(rows.get(source.get(slot, slot))) or known(old[0])) if old else "",
            "after": ((said.get(slot) or {}).get("name") or known(new[0])) if new else "",
        })
    return out


def talents_changed(request, record: dict | None, run: dict | None = None) -> bool | None:
    """None: nicht zu sagen (der Lauf oder das Spiel nennt keine Talente)."""

    if not record or request is None:
        return None
    a, b = getattr(request, "tfp", "") or "", record.get("tfp") or ""
    if a and b:
        return a != b
    ranks = (run or {}).get("talentRanks")
    if ranks and getattr(request, "talents", None):
        return {str(k): int(v) for k, v in request.talents.items()} != ranks
    return None


def count_text(n: int) -> str:
    return f"{n} Teil" if n == 1 else f"{n} Teile"


def describe(changes: list[dict], limit: int = 6) -> str:
    """„Kopf: Alt → Neu · Finger 1: Alt → leer“."""

    bits = []
    for c in changes[:limit]:
        if c["kind"] == "detail":
            bits.append(f"{c['label']}: andere Verzauberung oder Zufallswerte")
        else:
            bits.append(f"{c['label']}: {c['before'] or 'leer'} → {c['after'] or 'leer'}")
    if len(changes) > limit:
        bits.append(f"und {len(changes) - limit} weitere")
    return " · ".join(bits)


# --------------------------------------------------
# Fällig
# --------------------------------------------------

def due_of(request, record: dict | None) -> dict | None:
    """
    Der offene Grund des Addons oder None. Erledigt ist er, wenn danach
    genau diese Anfrage gerechnet wurde.
    """

    due = getattr(request, "due", None)
    if not due or getattr(request, "enabled", None) is not True or not getattr(request, "at_level", False):
        return None
    if record and request.fingerprint and record.get("fingerprint") == request.fingerprint \
            and (record.get("at") or 0) >= due["at"]:
        return None
    return due


def due_text(due: dict) -> str:
    """„2 Teile gewechselt (Kopf, Finger 1), Talente geändert“ - leer, wenn kein Grund bekannt ist."""

    bits = []
    slots = due.get("slots") or []
    if "gear" in due["why"] and slots:
        names = [slot_label(s) for s in slots[:4]] + (["…"] if len(slots) > 4 else [])
        bits.append(f"{count_text(len(slots))} gewechselt ({', '.join(names)})")
    elif "gear" in due["why"]:
        bits.append("Ausrüstung gewechselt")
    bits += [WHY[w] for w in due["why"] if w in WHY]
    return ", ".join(bits)


def open_due(overview) -> list[tuple]:
    """[(request, due)] aller Charaktere, für die ein Sim fällig ist - nur aus Gelesenem."""

    from core.sim import profiles as sim_profiles

    out = []
    for req in getattr(overview, "characters", None) or []:
        record = sim_profiles.for_request(getattr(overview, "profiles", {}), getattr(overview, "store", {}),
                                          req.key, req)
        due = due_of(req, record)
        if due:
            out.append((req, due))
    return out
