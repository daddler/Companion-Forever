"""
Kampfeinstellungen je Charakter merken (1.9.0) - in der Konfiguration.

    sim_fights = {"Name-Realm": {
        "kind": "saved:Onyxia mit Feuerwiderstand",
        "dungeon:heal": {...}, "custom:caster": {...},
        "saved": {"Onyxia mit Feuerwiderstand": {"tank": {...}}}}}

Je Rolle getrennt: wer zwischen Tank und Schaden wechselt, will nicht die
Buffs der anderen Skillung. Auch die im Spiel bereitgelegten Sims
(core/sim/watch.py) rechnen damit.

Unter eigenem Namen gespeicherte Kämpfe heißen in der Auswahl
"saved:<Name>"; was für ein Kampf es ist, steht im Kampf selbst.
"""

from __future__ import annotations

from core.sim import options
from core.sim.fight import BOSS, CUSTOM, DUNGEON, RAID, SOLO, Fight, start_of

KEY = "sim_fights"

KINDS = (RAID, BOSS, DUNGEON, SOLO, CUSTOM)

SAVED = "saved:"

MAX_NAME = 28


def clean_name(text) -> str:
    return " ".join(str(text or "").split())[:MAX_NAME].strip()


def _all(config) -> dict:
    data = getattr(config, "data", None)
    value = data.get(KEY) if isinstance(data, dict) else None
    return value if isinstance(value, dict) else {}


def _entry(config, key: str) -> dict:
    value = _all(config).get(key)
    return value if isinstance(value, dict) else {}


def _saved(config, key: str) -> dict:
    value = _entry(config, key).get("saved")
    return {n: v for n, v in value.items() if isinstance(v, dict)} if isinstance(value, dict) else {}


def _write(config, key: str, entry: dict) -> None:
    if entry != _entry(config, key):
        config.data[KEY] = dict(_all(config), **{key: entry})
        config.save()


def names(config, key: str) -> list:
    """Unter eigenem Namen gespeicherte Kämpfe, alphabetisch."""
    return sorted(_saved(config, key), key=str.casefold)


def _known(config, key: str, kind: str) -> bool:
    return kind in KINDS or (kind or "").startswith(SAVED) and kind[len(SAVED):] in _saved(config, key)


def kind_of(config, key: str) -> str:
    kind = _entry(config, key).get("kind")
    return kind if isinstance(kind, str) and _known(config, key, kind) else RAID


def fight_of(config, key: str, kind: str, template, own: str = "") -> Fight | None:
    """
    Die gemerkten Einstellungen - None, wenn es für diese Rolle keine gibt.
    Ein gespeicherter Kampf, den es nur für eine andere Rolle gibt, behält
    Gegner und Dauer und bekommt die Startwerte dieser Rolle.
    """

    role = options.role_of(template)
    if not kind.startswith(SAVED):
        raw = _entry(config, key).get(f"{kind}:{role}")
        if not isinstance(raw, dict):
            return None
        f = Fight.from_dict(raw)
        f.kind = kind
        return f
    name = kind[len(SAVED):]
    roles = {r: v for r, v in _saved(config, key).get(name, {}).items() if isinstance(v, dict)}
    if not roles:
        return None
    if role in roles:
        f = Fight.from_dict(roles[role])
    else:
        other = Fight.from_dict(next(iter(roles.values())))
        f = start_of(template, other.kind, own)
        for field in ("duration", "variation", "targets", "level", "mob", "boss"):
            setattr(f, field, getattr(other, field))
    f.name = name
    return f


def remember(config, key: str, kind: str, template=None, fight: Fight | None = None) -> None:
    if not isinstance(getattr(config, "data", None), dict) or not key or not _known(config, key, kind):
        return
    entry = dict(_entry(config, key), kind=kind)
    if fight is not None:
        role = options.role_of(template)
        if kind.startswith(SAVED):
            name = kind[len(SAVED):]
            saved = _saved(config, key)
            entry["saved"] = dict(saved, **{name: dict(saved[name], **{role: fight.as_dict()})})
        else:
            entry[f"{kind}:{role}"] = fight.as_dict()
    _write(config, key, entry)


def save_as(config, key: str, name: str, template, fight: Fight) -> str:
    """Unter `name` speichern und wählen; gibt die neue Auswahl zurück. Gleichnamiges wird ersetzt."""

    name = clean_name(name)
    if not name or not key or not isinstance(getattr(config, "data", None), dict):
        return ""
    saved = _saved(config, key)
    name = next((n for n in saved if n.casefold() == name.casefold()), name)
    fight = Fight.from_dict(dict(fight.as_dict(), name=name))
    entry = dict(_entry(config, key), kind=SAVED + name)
    entry["saved"] = dict(saved, **{name: dict(saved.get(name, {}), **{options.role_of(template): fight.as_dict()})})
    _write(config, key, entry)
    return SAVED + name


def delete(config, key: str, name: str) -> None:
    entry, saved = dict(_entry(config, key)), _saved(config, key)
    if saved.pop(name, None) is None:
        return
    entry["saved"] = saved
    if entry.get("kind") == SAVED + name:
        entry["kind"] = RAID
    _write(config, key, entry)


def forget(config, key: str, kind: str, template) -> None:
    """Zurück auf die Startwerte."""

    entry = dict(_entry(config, key))
    if entry.pop(f"{kind}:{options.role_of(template)}", None) is not None:
        _write(config, key, entry)
