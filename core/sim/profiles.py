"""
Sim-Profile je Charakter (1.6.0, Codex ab 1.1.24.0).

Wunsch des Besitzers: Sims benennen und je Charakter mehrere haben, etwa
für zwei Skillungen. Ein Profil ist ein gerechnetes Ergebnis mit Namen;
je Charakter gibt es beliebig viele, eines davon ist **Standard**.

Welches Profil im Spiel gilt, entscheidet WeintCodex **nach den Talenten**:
jedes Ergebnis trägt den Talentabdruck der Anfrage (`tfp`, vom Addon), und
Codex nimmt das Profil, dessen Abdruck zu den Talenten passt, die gerade
gelernt sind. Wer umskillt, bekommt so ohne Klick das passende Profil.
Der Standard gilt nur, wenn kein Profil passt oder mehrere passen – von
Hand umzuschalten wäre genau der Schritt, den man vor dem Bosskampf
vergisst.

Ablage: `sim_profiles.json` neben `sim_results.json`,
`{"Name-Realm": [Ergebnis, ...]}`; jedes Ergebnis mit `profile` = Name.
`sim_results.json` bleibt, was es war - das Ergebnis, das gilt (jetzt:
der Standard) -, damit Verlauf, ältere Addons und alles, was es liest,
unverändert bleiben.

Kein Qt hier.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from core.paths import Paths

MAX_NAME = 40


def path_next_to(store_path=None) -> Path:
    if store_path is not None:
        return Path(store_path).with_name("sim_profiles.json")
    return Paths.base() / "sim_profiles.json"


def load(path: Path | None = None) -> dict:
    path = path or path_next_to()
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: [r for r in v if isinstance(r, dict)] for k, v in data.items() if isinstance(v, list)}


def save(data: dict, path: Path | None = None) -> None:
    path = path or path_next_to()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def clean_name(name) -> str:
    text = " ".join(str(name or "").split())
    return text[:MAX_NAME]


def name_of(rec: dict) -> str:
    """Name eines Ergebnisses; ältere (vor 1.6.0) heißen nach ihrer Vorlage."""

    return clean_name(rec.get("profile")) or clean_name(rec.get("title")) or "Sim"


def _same(a: str, b: str) -> bool:
    return a.casefold() == b.casefold()


def of(data: dict, store: dict, key: str) -> list:
    """
    Alle Profile eines Charakters, neuestes zuerst. Ein Ergebnis von vor
    1.6.0 (nur in sim_results.json) zählt als ein Profil.
    """

    found = [dict(r) for r in data.get(key) or []]
    active = store.get(key)
    if isinstance(active, dict) and not any(_same(name_of(r), name_of(active)) for r in found):
        found.append(dict(active))
    found.sort(key=lambda r: -(r.get("at") or 0))
    return found


def active_name(store: dict, key: str) -> str:
    rec = store.get(key)
    return name_of(rec) if isinstance(rec, dict) else ""


def matching(data: dict, store: dict, key: str, tfp: str) -> list:
    """Profile, deren Talentabdruck `tfp` ist."""

    if not tfp:
        return []
    return [r for r in of(data, store, key) if r.get("tfp") == tfp]


def for_request(data: dict, store: dict, key: str, request) -> dict | None:
    """
    Das Profil, das im Spiel jetzt gälte - dieselbe Regel wie in Codex
    (`SR.Result`): passt genau eines zu den Talenten, dieses; passen
    mehrere, der Standard, falls darunter, sonst das neueste; passt keines
    (oder sind die Talente unbekannt), der Standard.
    """

    tfp = getattr(request, "tfp", "") or ""
    hits = matching(data, store, key, tfp)
    if len(hits) == 1:
        return hits[0]
    current = active_name(store, key)
    if hits:
        for r in hits:
            if _same(name_of(r), current):
                return r
        return hits[0]
    rec = store.get(key)
    return rec if isinstance(rec, dict) else None


def suggest(data: dict, store: dict, key: str, request, base: str, fight=None) -> str:
    """
    Name für den nächsten Sim: das Profil mit denselben Talenten (es wird
    ersetzt), sonst `base` (der Hauptbaum), bei Gleichnamigem mit anderen
    Talenten durchnummeriert - nie still ein anderes Profil überschreiben.

    1.9.0: `fight` ist der eingestellte Kampf. Ein Sim für einen Boss, einen
    Dungeon oder einen gespeicherten Kampf bekommt sein eigenes Profil
    ("Schutz – Onyxia") und ersetzt nie den üblichen.
    """

    from core.sim import fight as sim_fight

    special = sim_fight.special_of(fight) if fight is not None else ""
    tfp = getattr(request, "tfp", "") or ""
    hits = [r for r in matching(data, store, key, tfp) if sim_fight.special_of(r.get("fight")) == special]
    if special:
        base = clean_name(f"{clean_name(base) or 'Sim'} – {special}")
    if hits:
        return name_of(hits[0])
    names = [name_of(r) for r in of(data, store, key)]
    base = clean_name(base) or "Sim"
    if not any(_same(n, base) for n in names):
        return base
    n = 2
    while any(_same(x, f"{base} {n}") for x in names):
        n += 1
    return f"{base} {n}"


def put(data: dict, store: dict, key: str, rec: dict, name: str) -> tuple[dict, dict]:
    """
    Ein neues Ergebnis unter `name` ablegen (gleichnamiges ersetzt) und
    zum Standard machen - der zuletzt gerechnete Sim gilt, wie bisher.
    Gibt (profile, store) neu zurück.
    """

    data = {k: list(v) for k, v in (data or {}).items()}
    store = dict(store or {})
    name = clean_name(name) or name_of(rec)
    rec = dict(rec, profile=name)
    mine = [r for r in of(data, store, key) if not _same(name_of(r), name)]
    data[key] = [rec] + mine
    store[key] = rec
    return data, store


def activate(data: dict, store: dict, key: str, name: str) -> dict:
    """Ein Profil zum Standard machen; gibt den neuen store zurück."""

    store = dict(store or {})
    for r in of(data, store, key):
        if _same(name_of(r), name):
            store[key] = dict(r, profile=name_of(r))
            return store
    raise KeyError(name)


def rename(data: dict, store: dict, key: str, old: str, new: str) -> tuple[dict, dict]:
    new = clean_name(new)
    if not new:
        raise ValueError("Ein Profil braucht einen Namen.")
    mine = of(data, store, key)
    if not any(_same(name_of(r), old) for r in mine):
        raise KeyError(old)
    if not _same(old, new) and any(_same(name_of(r), new) for r in mine):
        raise ValueError(f"Es gibt schon ein Profil „{new}“.")
    data = {k: list(v) for k, v in (data or {}).items()}
    store = dict(store or {})
    was_active = _same(active_name(store, key), old)
    data[key] = [dict(r, profile=new) if _same(name_of(r), old) else dict(r, profile=name_of(r)) for r in mine]
    if was_active:
        store[key] = dict(store[key], profile=new)
    return data, store


def delete(data: dict, store: dict, key: str, name: str) -> tuple[dict, dict]:
    """Löschen; war es der Standard, wird das neueste übrige Standard."""

    data = {k: list(v) for k, v in (data or {}).items()}
    store = dict(store or {})
    mine = of(data, store, key)
    rest = [dict(r, profile=name_of(r)) for r in mine if not _same(name_of(r), name)]
    if len(rest) == len(mine):
        raise KeyError(name)
    if rest:
        data[key] = rest
    else:
        data.pop(key, None)
    if _same(active_name(store, key), name):
        if rest:
            store[key] = rest[0]
        else:
            store.pop(key, None)
    return data, store
