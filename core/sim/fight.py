"""
Der Kampf eines Sims: Dauer, Ziele, Stufe, Buffs, Verbrauchsgüter.

Neu in 1.0.13 (Wunsch: "mehr individuelle Möglichkeiten in der Sparte
Sim"). wowsims bringt nur zwei Arten von Kampf mit - die Vorlage für den
Schlachtzug (Boss Stufe 63, 3 Minuten, voller Schlachtzug) und "allein"
(Stufe 60, 60 s, ohne Gruppe). Vorlagen für Dungeons hat wowsims nicht;
statt einen zu erfinden, lässt sich jeder Teil des Kampfes selbst
einstellen. Ausgangspunkt sind immer die Werte der Vorlage.

Nur ab- und einschalten, nie erfinden: "ohne Buffs des Schlachtzugs"
leert, was die Vorlage dort einträgt; "mit" lässt es, wie wowsims es
vorgibt. Eine eigene Zusammenstellung einzelner Buffs gibt es nicht.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

DURATIONS = (30, 60, 90, 120, 180, 240, 300)
LEVELS = (60, 61, 62, 63)
MAX_TARGETS = 10

# Stufen der Bosse aus dem Kompendium von WeintCodex (data/dungeon_journal_nf.lua,
# Dungeons ab Stufe 55: Düsterbruch, Scholomance, Stratholme, Schwarzfelsspitze):
# 57 bis 62. Schlachtzugbosse: 63 ("??").
DUNGEON_HINT = ("Dungeonbosse auf Stufe 60 stehen auf Stufe 57 bis 62 (Kompendium von WeintCodex), "
                "Schlachtzugbosse auf 63.")


@dataclass
class Fight:

    duration: int = 180            # Sekunden

    variation: int = 0             # ± Sekunden

    targets: int = 1

    level: int = 63

    raid_buffs: bool = True        # Buffs des Schlachtzugs (Mal der Wildnis, Kriegsschrei, ...)

    party_buffs: bool = True       # Buffs der eigenen Gruppe und Segen am Spieler

    debuffs: bool = True           # Debuffs am Ziel (Rüstung zerreißen, Fluch der Elemente, ...)

    consumables: bool = True       # Fläschchen, Elixiere, Essen, Tränke der Vorlage

    def as_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict | None) -> "Fight":
        f = cls()
        for k, v in (d or {}).items():
            if hasattr(f, k) and isinstance(v, type(getattr(f, k))):
                setattr(f, k, v)
        return f


def _has(value) -> bool:
    return bool(value) and any(bool(v) for v in (value.values() if isinstance(value, dict) else [value]))


def defaults_of(template) -> Fight:
    """Was die Vorlage von wowsims für den Kampf einstellt."""

    req = template.request or {}
    enc = req.get("encounter") or {}
    targets = enc.get("targets") or [{}]
    player = req.get("player") or {}
    raid = req.get("raid") or {}
    parties = raid.get("parties") or []
    return Fight(
        duration=int(enc.get("duration") or 0),
        variation=int(enc.get("durationVariation") or 0),
        targets=max(1, len(targets)),
        level=int((targets[0] or {}).get("level") or 0),
        raid_buffs=_has(req.get("raidBuffs")) or _has(raid.get("buffs")),
        party_buffs=_has(req.get("partyBuffs")) or _has(player.get("buffs"))
        or any(_has(p.get("buffs")) for p in parties if isinstance(p, dict)),
        debuffs=_has(req.get("debuffs")) or _has(raid.get("debuffs")),
        consumables=_has(player.get("consumables")),
    )


def _minutes(seconds: int) -> str:
    if seconds % 60 == 0:
        return f"{seconds // 60} min"
    return f"{seconds // 60}:{seconds % 60:02d} min" if seconds >= 60 else f"{seconds} s"


def describe(f: Fight) -> str:
    """"3 min · 1 Ziel, Stufe 63 · Buffs: Schlachtzug, Gruppe · Debuffs · Verbrauchsgüter"."""

    parts = [_minutes(f.duration) + (f" ± {f.variation} s" if f.variation else "")]
    parts.append(("1 Ziel" if f.targets == 1 else f"{f.targets} Ziele") + f", Stufe {f.level}")
    buffs = [name for on, name in ((f.raid_buffs, "Schlachtzug"), (f.party_buffs, "Gruppe")) if on]
    parts.append("Buffs: " + ", ".join(buffs) if buffs else "ohne Buffs")
    parts.append("Debuffs am Ziel" if f.debuffs else "ohne Debuffs am Ziel")
    parts.append("mit Verbrauchsgütern" if f.consumables else "ohne Verbrauchsgüter")
    return " · ".join(parts)


def apply(sw, f: Fight, player, tank: bool = False) -> list[str]:
    """
    Setzt den Kampf in eine StatWeightsRequest (vor dem Kopieren des
    Spielers in den Schlachtzug der Heiler). Gibt Hinweise zurück.
    """

    notes = []
    enc = sw.encounter
    enc.duration = float(f.duration)
    enc.duration_variation = float(f.variation)
    if not enc.targets:
        enc.targets.add()
    first = type(enc.targets[0])()
    first.CopyFrom(enc.targets[0])
    first.level = int(f.level)
    count = max(1, min(int(f.targets), MAX_TARGETS))
    if tank and count > 1:
        # Weitere Ziele würden alle auf den Tank schlagen - das misst nicht,
        # was ein Tank gegen einen Boss braucht.
        notes.append("Tank: mit einem Ziel gerechnet - weitere Ziele schlügen alle auf dich.")
        count = 1
    del enc.targets[:]
    for _ in range(count):
        enc.targets.add().CopyFrom(first)
    if not f.raid_buffs:
        sw.ClearField("raid_buffs")
        if sw.HasField("raid"):
            sw.raid.ClearField("buffs")
    if not f.party_buffs:
        sw.ClearField("party_buffs")
        player.ClearField("buffs")
        if sw.HasField("raid"):
            for party in sw.raid.parties:
                party.ClearField("buffs")
    if not f.debuffs:
        sw.ClearField("debuffs")
        if sw.HasField("raid"):
            sw.raid.ClearField("debuffs")
    if not f.consumables:
        player.ClearField("consumables")
    return notes
