"""
Die Sim-Anfragen des Addons, gelesen aus dem Spielstand.

WeintCodex (ab 1.1.18.0, `modules/simexport.lua`) legt je Charakter auf
Stufe 60 in `WeintCodex_SavedData.sim[Name-Realm].request` ab, was zu
rechnen ist. Diese Datei wird hier **nur gelesen**. Aufbau und Regeln:
docs/sim-bridge.md.

Unterschieden wird wie im Addon: `unknown` (Gegenstand da, aber kein
Link) ist nicht `empty`, und `talents is None` heißt unbekannt, nicht
"keine Talente".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from core.lua_reader import LuaReadError, read_variable
from core.sim import portrait


VARIABLE = "WeintCodex_SavedData"

CONTRACT_VERSION = 1


# Sims gibt es erst ab dieser Stufe - wowsims rechnet nur Stufe 60, und
# auf Wunsch des Besitzers (Dezember 2026) ist die Seite davor gesperrt,
# wie die Frage im Addon. Unbekannte Stufe ist NICHT 60.
SIM_LEVEL = 60


@dataclass
class SimRequest:

    key: str

    enabled: bool | None = None

    version: int = 0

    updated: int = 0

    level: int | None = None

    class_token: str = ""

    race: str = ""

    faction: str = ""

    gear: dict = field(default_factory=dict)

    empty: list = field(default_factory=list)

    unknown: list = field(default_factory=list)

    talents: dict | None = None

    professions: dict | None = None

    fingerprint: str = ""

    # Phase 4: Gegenstände, die das Addon im Bulk-Sim gemessen haben will -
    # [{"item": Itemstring, "slot": Platz, "clear": Platz oder ""}]
    candidates: list = field(default_factory=list)

    # 1.8.0 (Addon ab 1.1.33.0): wann und wo das Foto des Charakters entstand
    # (core/sim/portrait.py) - unabhängig von der Anfrage.
    photo: dict | None = None

    # 1.5.0 (Addon ab 1.1.22.0): was das Spiel über die angelegten
    # Gegenstände sagt - {Platz: {"name", "quality", "ilvl", "enchant"}},
    # nur Angaben, die der Client beantwortet hat. Nur zum Anzeigen.
    items: dict = field(default_factory=dict)

    # 1.5.0 (Addon ab 1.1.22.0): Namen und Beschreibungen aller Talente der
    # Klasse, wie das Spiel sie nennt - {definitionID: {"name", "text"}}.
    # Nur zum Anzeigen (Talentansicht), fehlt bei älteren Anfragen.
    talent_info: dict = field(default_factory=dict)

    # 1.5.0 (Addon ab 1.1.23.0, nur Jäger): Tier, Munition, Köcher aus dem
    # Spiel - {"pet": {"family", "name", "away"} oder None, "ammo": Nummer,
    # False (leer) oder None (unbekannt), "quiver": ebenso, "ammoName",
    # "quiverName"}. None: das Addon hat nichts genannt (älter oder kein Jäger).
    hunter: dict | None = None

    # 1.6.0 (Addon ab 1.1.24.0): Zeitpunkt, an dem der Spieler im Spiel
    # „Bereitlegen & neu laden“ gedrückt hat. None: nie gedrückt (oder
    # älteres Addon) - die Anfrage kam dann von selbst (Abmelden, Teilewechsel).
    asked: int | None = None

    # 1.6.0 (Addon ab 1.1.24.0): Talentabdruck der Anfrage - derselbe, den
    # WeintCodex im Spiel bildet, um das passende Sim-Profil zu finden
    # (core/sim/profiles.py). "" bei älterem Addon.
    tfp: str = ""

    # 1.7.0 (Addon ab 1.1.29.0): im Spiel ist ein neuer Sim fällig -
    # {"at": seit wann, "why": [Schlüssel], "slots": [Plätze]}. None: nicht
    # fällig oder älteres Addon (core/sim/change.py).
    due: dict | None = None

    # 1.12.0 (Addon ab 1.1.49.0): anlegbare Teile aus Taschen und Bank -
    # {"at", "dual": True/False/None, "bags": [...], "bank": [...] oder None
    # (nie geöffnet), "bankAt"}; je Teil {"item", "name", "quality", "ilvl",
    # "loc", "count", "unusable"}. None: älteres Addon oder noch nicht gelesen.
    stock: dict | None = None

    @property
    def name(self) -> str:
        return self.key.split("-", 1)[0]

    @property
    def realm(self) -> str:
        return self.key.split("-", 1)[1] if "-" in self.key else ""

    @property
    def has_request(self) -> bool:
        return self.version > 0

    @property
    def at_level(self) -> bool:
        """Stufe bekannt und mindestens SIM_LEVEL."""
        return self.level is not None and self.level >= SIM_LEVEL

    def problems(self) -> list[str]:
        """Was einen Sim verhindert - leer, wenn gerechnet werden kann."""

        out = []
        if not self.has_request:
            out.append("Noch keine Anfrage vom Addon (im Spiel einschalten, dann /reload).")
            return out
        if self.version != CONTRACT_VERSION:
            out.append(f"Anfrage in Fassung {self.version} - diese Companion kennt Fassung {CONTRACT_VERSION}.")
        if self.level is None:
            out.append(f"Stufe unbekannt - Sims gibt es erst ab Stufe {SIM_LEVEL}.")
        elif self.level < SIM_LEVEL:
            out.append(f"Stufe {self.level}: Sims gibt es erst ab Stufe {SIM_LEVEL}.")
        if self.unknown:
            out.append("Nicht alle Gegenstände waren geladen (" + ", ".join(self.unknown)
                       + ") - im Spiel kurz warten und /reload.")
        if self.talents is None:
            out.append("Die Talente hat der Client nicht genannt.")
        if not self.gear:
            out.append("Keine Ausrüstung in der Anfrage.")
        return out


@dataclass
class SimRequests:

    characters: list = field(default_factory=list)

    error: str = ""

    def get(self, key: str) -> SimRequest | None:
        for c in self.characters:
            if c.key == key:
                return c
        return None


def _list(value) -> list:
    if isinstance(value, dict):
        return [value[k] for k in sorted(k for k in value if isinstance(k, int))]
    if isinstance(value, list):
        return list(value)
    return []


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _hunter(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    out = {"pet": None, "ammo": None, "quiver": None}
    pet = raw.get("pet")
    if isinstance(pet, dict):
        family = pet.get("f") if isinstance(pet.get("f"), str) else ""
        name = pet.get("n") if isinstance(pet.get("n"), str) else ""
        if family or name:
            out["pet"] = {"family": family, "name": name, "away": pet.get("away") is True}
    for key in ("ammo", "quiver"):
        value = raw.get(key)
        if value is False:
            out[key] = False
        elif _int(value) is not None and _int(value) > 0:
            out[key] = _int(value)
        name = raw.get(key + "N")
        if isinstance(name, str) and name:
            out[key + "Name"] = name
    return out


def _due(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    at = _int(raw.get("at"))
    why = [w for w in _list(raw.get("why")) if isinstance(w, str) and w]
    if not at or at <= 0 or not why:
        return None
    return {"at": at, "why": why, "slots": [s for s in _list(raw.get("slots")) if isinstance(s, str) and s]}


def _stock(raw) -> dict | None:
    if not isinstance(raw, dict) or raw.get("v") != 1:
        return None

    def pieces(given) -> list:
        out = []
        for p in _list(given):
            if not isinstance(p, dict) or not isinstance(p.get("i"), str) or not isinstance(p.get("loc"), str):
                continue
            piece = {"item": p["i"], "loc": p["loc"], "count": max(1, _int(p.get("c")) or 1),
                     "unusable": p.get("no") is True}
            if isinstance(p.get("n"), str) and p["n"]:
                piece["name"] = p["n"]
            for key, name in (("q", "quality"), ("l", "ilvl")):
                if _int(p.get(key)) is not None:
                    piece[name] = _int(p.get(key))
            out.append(piece)
        return out

    bank = raw.get("bank")
    return {"at": _int(raw.get("at")) or 0, "dual": raw["dual"] if isinstance(raw.get("dual"), bool) else None,
            "bags": pieces(raw.get("bags")), "bank": pieces(bank) if isinstance(bank, (dict, list)) else None,
            "bankAt": _int(raw.get("bankAt")) or 0}


def parse_requests(saved) -> SimRequests:
    out = SimRequests()
    sim = saved.get("sim") if isinstance(saved, dict) else None
    if not isinstance(sim, dict):
        return out

    for key, entry in sim.items():
        if not isinstance(key, str) or not isinstance(entry, dict):
            continue
        enabled = entry.get("enabled")
        req = SimRequest(key=key, enabled=enabled if isinstance(enabled, bool) else None)
        # Stufe auch ohne Anfrage (Addon ab 1.1.18.0, beim Ein-/Ausschalten),
        # damit ein abgelehnter 60er als 60er erscheint.
        req.level = _int(entry.get("level"))
        req.photo = portrait.parse(entry.get("photo"))
        req.due = _due(entry.get("due"))
        req.stock = _stock(entry.get("stock"))
        raw = entry.get("request")
        if isinstance(raw, dict):
            req.version = _int(raw.get("v")) or 0
            req.updated = _int(raw.get("updated")) or 0
            req.level = _int(raw.get("level")) if _int(raw.get("level")) is not None else req.level
            req.class_token = str(raw.get("class") or "")
            req.race = str(raw.get("race") or "")
            req.faction = str(raw.get("faction") or "")
            gear = raw.get("gear")
            if isinstance(gear, dict):
                req.gear = {str(k): str(v) for k, v in gear.items() if isinstance(v, str)}
            req.empty = [str(x) for x in _list(raw.get("empty"))]
            req.unknown = [str(x) for x in _list(raw.get("unknown"))]
            talents = raw.get("talents")
            if isinstance(talents, dict):
                req.talents = {}
                for d, r in talents.items():
                    d, r = _int(d), _int(r)
                    if d is not None and r is not None:
                        req.talents[d] = r
            profs = raw.get("professions")
            if isinstance(profs, dict):
                req.professions = {}
                for k, v in profs.items():
                    if isinstance(v, dict) and _int(v.get("rank")) is not None:
                        req.professions[str(k)] = {"rank": _int(v.get("rank")), "max": _int(v.get("max"))}
            req.fingerprint = str(raw.get("fingerprint") or "")
            req.tfp = str(raw.get("tfp") or "") if isinstance(raw.get("tfp"), str) else ""
            items = raw.get("items")
            if isinstance(items, dict):
                for slot, info in items.items():
                    if not isinstance(slot, str) or not isinstance(info, dict):
                        continue
                    entry = {}
                    if isinstance(info.get("n"), str) and info["n"]:
                        entry["name"] = info["n"]
                    if _int(info.get("q")) is not None and _int(info.get("q")) >= 0:
                        entry["quality"] = _int(info.get("q"))
                    if _int(info.get("l")) and _int(info.get("l")) > 0:
                        entry["ilvl"] = _int(info.get("l"))
                    if isinstance(info.get("e"), str) and info["e"]:
                        entry["enchant"] = info["e"]
                    if isinstance(info.get("loc"), str) and info["loc"]:
                        entry["loc"] = info["loc"]
                    if entry:
                        req.items[slot] = entry
            tinfo = raw.get("talentInfo")
            if isinstance(tinfo, dict):
                for d, info in tinfo.items():
                    d = _int(d)
                    if d is None or not isinstance(info, dict):
                        continue
                    entry = {}
                    if isinstance(info.get("n"), str) and info["n"]:
                        entry["name"] = info["n"]
                    if isinstance(info.get("d"), str) and info["d"]:
                        entry["text"] = info["d"]
                    if entry:
                        req.talent_info[d] = entry
            req.hunter = _hunter(raw.get("hunter"))
            asked = _int(raw.get("asked"))
            req.asked = asked if asked and asked > 0 else None
            for c in _list(raw.get("candidates")):
                if isinstance(c, dict) and isinstance(c.get("item"), str) and isinstance(c.get("slot"), str):
                    req.candidates.append({"item": c["item"], "slot": c["slot"],
                                           "clear": c["clear"] if isinstance(c.get("clear"), str) else ""})
        out.characters.append(req)

    out.characters.sort(key=lambda c: (not c.has_request, c.key.lower()))
    return out


def read_file(path: Path) -> SimRequests:
    try:
        text = Path(path).read_text(encoding="latin-1")
    except OSError as exc:
        return SimRequests(error=f"{path}: {exc}")
    try:
        saved = read_variable(text, VARIABLE)
    except (LuaReadError, RecursionError, IndexError) as exc:
        return SimRequests(error=f"{Path(path).name}: nicht lesbar ({exc})")
    return parse_requests(saved or {})


def merge(results) -> SimRequests:
    """Mehrere Konten: der neueste Stand je Charakter gewinnt."""

    out = SimRequests()
    best: dict[str, SimRequest] = {}
    errors = []
    for res in results:
        if res.error:
            errors.append(res.error)
        for c in res.characters:
            have = best.get(c.key)
            if have is None or c.updated > have.updated:
                best[c.key] = c
    out.characters = sorted(best.values(), key=lambda c: (not c.has_request, c.key.lower()))
    out.error = "; ".join(errors)
    return out


def load(wow_path, addon_path=None) -> SimRequests:
    """Liest Dateien - aus einem Thread, nie aus `refresh()`."""

    from core.backup import saved_variable_files

    return merge(read_file(path) for path in saved_variable_files(wow_path))
