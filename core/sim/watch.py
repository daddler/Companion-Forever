"""
Neue Sim-Anfragen aus dem Spiel bemerken (1.6.0, Addon ab 1.1.24.0).

Im Spiel legt „Bereitlegen & neu laden“ (Codex `modules/simprompt.lua`)
die Anfrage an und schreibt `asked` = Zeitpunkt des Knopfdrucks dazu.
Die Companion meldet genau das: eine Anfrage, deren `asked` neuer ist als
das zuletzt gemeldete für diesen Charakter.

Bewusst NICHT jede neue Anfrage: das Addon schreibt sie auch beim
Abmelden und nach jedem Teilewechsel. Darauf zu reagieren hieße, nach
jedem Ausloggen eine Meldung zu zeigen - ob der Spieler simmen will,
sagt nur der Knopf. Wann ein Sim fällig ist, entscheidet das Addon
(es kennt Ausrüstung und Talente im Spiel); die Companion rendert und
rechnet nur.

Seit 1.7.0 schreibt das Addon (ab 1.1.29.0) auch ohne Knopf auf, dass ein
Sim fällig ist (`due`, siehe core/sim/change.py). Gemeldet wird das einmal
je Zeitpunkt - nicht nach jedem Ausloggen, und nicht zusätzlich zum Knopf.

Kein Qt hier - das Fenster (`gui/main_window.py`) fragt, zeigt und
startet.
"""

from __future__ import annotations

SEEN_KEY = "sim_seen_asked"

AUTO_KEY = "sim_auto_run"

# 1.7.0: zuletzt gemeldete Fälligkeit je Charakter; fällige Sims auch ohne
# den Knopf im Spiel rechnen (ab Werk aus).
SEEN_DUE_KEY = "sim_seen_due"

AUTO_DUE_KEY = "sim_auto_due"


def due(characters, seen: dict) -> list:
    """Anfragen mit einem Knopfdruck, der noch nicht gemeldet wurde."""

    out = []
    for req in characters or []:
        asked = getattr(req, "asked", None)
        if not asked or getattr(req, "enabled", None) is not True:
            continue
        if not getattr(req, "at_level", False):
            continue
        try:
            last = int(seen.get(req.key) or 0)
        except (TypeError, ValueError):
            last = 0
        if asked > last:
            out.append(req)
    return out


def mark(seen: dict, requests) -> dict:
    """Gemeldet merken; gibt ein neues dict zurück."""

    out = dict(seen or {})
    for req in requests or []:
        if getattr(req, "asked", None):
            out[req.key] = int(req.asked)
    return out


def due_unseen(overview, seen: dict) -> list:
    """[(request, due)]: fällig, noch nicht gemeldet, und nicht schon per Knopf bereitgelegt."""

    from core.sim import change

    out = []
    for req, reason in change.open_due(overview):
        if req.asked and req.asked >= reason["at"]:
            continue
        try:
            last = int(seen.get(req.key) or 0)
        except (TypeError, ValueError):
            last = 0
        if reason["at"] > last:
            out.append((req, reason))
    return out


def mark_due(seen: dict, items) -> dict:
    out = dict(seen or {})
    for req, reason in items or []:
        out[req.key] = int(reason["at"])
    return out


def seen_of(config, key: str = SEEN_KEY) -> dict:
    data = getattr(config, "data", None)
    value = data.get(key) if isinstance(data, dict) else None
    return dict(value) if isinstance(value, dict) else {}


def auto_due(config) -> bool:
    """Fällige Sims ohne Knopf im Spiel rechnen? Ab Werk aus."""

    data = getattr(config, "data", None)
    return bool(data.get(AUTO_DUE_KEY, False)) if isinstance(data, dict) else False


def due_message(req, reason: dict) -> tuple[str, bool]:
    from core.sim import change

    who = req.name + (f" ({req.realm})" if req.realm else "")
    why = change.due_text(reason)
    text = f"{who}: neuer Sim empfohlen" + (f" – {why}." if why else ".")
    problems = req.problems()
    if problems:
        return f"{text} {problems[0]}", False
    return text, True


def auto_run(config) -> bool:
    """Neue Anfragen sofort rechnen? Ab Werk aus."""

    data = getattr(config, "data", None)
    return bool(data.get(AUTO_KEY, False)) if isinstance(data, dict) else False


def message(req) -> tuple[str, bool]:
    """Text der Meldung und ob gleich gerechnet werden kann."""

    who = req.name + (f" ({req.realm})" if req.realm else "")
    problems = req.problems()
    if problems:
        return f"Sim-Anfrage von {who} ist unvollständig: {problems[0]}", False
    return f"{who} hat im Spiel einen Sim bereitgelegt.", True
