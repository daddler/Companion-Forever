"""
Wie die Dinge im Sim auf Deutsch heißen und welches Symbol sie tragen
(1.8.0) - aus resources/wowsims/names_de.json, erzeugt von
scripts/import_client_names.py: Namen aus den Datentabellen des
Forever-Clients, Symbolnamen aus wowsims.

Was dort fehlt, bleibt unbekannt (""), damit die Seite den englischen
Namen von wowsims als solchen zeigen kann. Hier wird nichts übersetzt.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from core.resources import Resources

FILE = "resources/wowsims/names_de.json"

# Automatische Angriffe haben im Sim keine Zaubernummer.
AUTO = {"main": "Automatischer Angriff", "off": "Automatischer Angriff (Schildhand)",
        "shoot": "Automatischer Schuss"}
AUTO_ICONS = {"main": "inv_sword_04", "off": "inv_sword_04", "shoot": "ability_whirlwind"}

# Beschworene Helfer neben dem Begleiter ("Falke beschwören").
_SUMMONS = {"Hawk": "Falke"}


@lru_cache(maxsize=1)
def _data() -> dict:
    try:
        with open(Resources.path(FILE), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _pair(table: str, number) -> list:
    entry = (_data().get(table) or {}).get(str(number))
    return entry if isinstance(entry, list) and len(entry) >= 2 else ["", ""]


def spell(number) -> str:
    return _pair("spells", number)[0]


def item(number) -> str:
    return _pair("items", number)[0]


def item_english(number) -> str:
    """Der Name von wowsims - nur, wenn der Client keinen deutschen hergibt."""

    return _pair("items", number)[2] if len(_pair("items", number)) > 2 else ""


def item_icon(number) -> str:
    return _pair("items", number)[1]


def enchant(number) -> str:
    return (_data().get("enchants") or {}).get(str(number), "")


def set_label(text: str) -> str:
    """"Beaststalker Armor (2pc)" -> "Bestienjägerrüstung (2 Teile)"; unbekannte Sets bleiben, wie sie sind."""

    m = re.match(r"^(.*?)\s*\((\d+)pc\)$", text or "")
    if not m:
        return text or ""
    german = (_data().get("sets") or {}).get(m.group(1))
    return f"{german or m.group(1)} ({m.group(2)} Teile)"


def set_labels(texts: list[str]) -> list[str]:
    """Setboni zusammengefasst: ein Set nennt seine Stufen in einer Klammer, "(2, 3 und 5 Teile)"."""

    order: list[str] = []
    counts: dict[str, list[str]] = {}
    for text in texts:
        m = re.match(r"^(.*?)\s*\((\d+)pc\)$", text or "")
        name = set_label(text).rsplit(" (", 1)[0] if m else (text or "")
        if name not in counts:
            order.append(name)
            counts[name] = []
        if m:
            counts[name].append(m.group(2))
    out = []
    for name in order:
        n = counts[name]
        listed = n[0] if len(n) == 1 else ", ".join(n[:-1]) + " und " + n[-1] if n else ""
        out.append(f"{name} ({listed} Teile)" if n else name)
    return out


def set_known(text: str) -> bool:
    m = re.match(r"^(.*?)\s*\((\d+)pc\)$", text or "")
    return bool(m) and m.group(1) in (_data().get("sets") or {})


def label(key: str, fallback=None) -> str:
    """Name zu einem Schlüssel aus core/sim/casts.py. `fallback`: Nummer -> Name (Bestand des Addons)."""

    if key in AUTO:
        return AUTO[key]
    kind, number = key[:1], key[1:]
    if kind == "i":
        known = fallback.get(int(number)) if fallback and number.isdigit() else None
        return known or item(number) or item_english(number) or f"Gegenstand {number}"
    return spell(number) or f"Zauber {number}"


def icon(key: str) -> str:
    """Symbolname zu einem Schlüssel - "" wenn wowsims keinen kennt."""

    if key in AUTO_ICONS:
        return AUTO_ICONS[key]
    return _pair("items" if key[:1] == "i" else "spells", key[1:])[1]


def unit(name: str) -> str:
    """Begleiter: "Bat" -> "Fledermaus" (Tierarten aus core/sim/hunter.py), sonst wie wowsims."""

    from core.sim import hunter

    if name in _SUMMONS:
        return _SUMMONS[name]
    key = name.replace(" ", "")
    for german, family in hunter.pet_choices():
        if family == key:
            return german.removeprefix("Mit ")
    return name
