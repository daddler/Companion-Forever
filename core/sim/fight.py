"""
Der Kampf eines Sims: Dauer, Ziele, Stufe, Buffs, Verbrauchsgüter.

wowsims bringt zwei Arten von Kampf mit - die Vorlage für den Schlachtzug
(Boss Stufe 63, 3 Minuten, voller Schlachtzug) und "allein" (Stufe 60,
60 s, ohne Gruppe). Seit 1.5.0 lässt sich der Kampf selbst einstellen,
seit 1.9.0 jeder Buff und jedes Verbrauchsgut einzeln
(core/sim/options.py), und es gibt den Startpunkt "Dungeon".

Ausgangspunkt sind immer die Werte der Vorlage: ein gewählter Buff bekommt
den Wert (Rang), den die Vorlage ihm gibt, sonst den höchsten vom Lehrer.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

DURATIONS = (20, 35, 60, 90, 120, 180, 240, 300)
LEVELS = (60, 61, 62, 63)
MAX_TARGETS = 10

#
# Startwerte für "Dungeon". Gemessen, nicht geschätzt: 63.938 besiegte
# Dungeonbosse aus 4.253 öffentlichen Berichten von Warcraft Logs Forever
# (Dezember 2026) - Mitte 34 s, acht von zehn zwischen 18 und 66 s. Dieselbe
# Auszählung für 11.209 Schlachtzugbosse: Mitte 169 s, also die drei Minuten
# der Vorlage. Stufe: die höchste eines Dungeonbosses auf Stufe 60 (Kompendium
# von WeintCodex: 57 bis 62; Schlachtzugbosse 63).
#
DUNGEON_DURATION = 35
DUNGEON_LEVEL = 62
DUNGEON_NOTE = ("Dungeonbosse fallen meist nach 20 bis 65 Sekunden, die Mitte liegt bei 34 "
                "(rund 64.000 Siege aus öffentlichen Berichten). Wähle, wer mitkommt.")

RAID, BOSS, DUNGEON, SOLO, CUSTOM = "raid", "boss", "dungeon", "solo", "custom"

KIND_TEXT = {RAID: "Schlachtzug", BOSS: "Schlachtzug", DUNGEON: "Dungeon", SOLO: "allein", CUSTOM: "eigener Kampf"}

# Arten von Gegnern (MobType von wowsims); Namen wie im Spiel. Zählt für
# Gegenstände und Zauber, die nur gegen manche wirken.
MOBS = (("", "wie die Vorlage"), ("Beast", "Wildtier"), ("Demon", "Dämon"), ("Dragonkin", "Drachkin"),
        ("Elemental", "Elementar"), ("Giant", "Riese"), ("Humanoid", "Humanoid"), ("Mechanical", "Mechanisch"),
        ("Undead", "Untoter"))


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

    # 1.9.0 - None heißt überall "wie die Vorlage", [] heißt "nichts davon".

    kind: str = CUSTOM             # RAID, DUNGEON, SOLO oder CUSTOM

    group: list | None = None      # Klassen, die dabei sind (nur zur Anzeige)

    picks: list | None = None      # Schlüssel aus core/sim/options.py ("raid.markOfTheWild")

    consumes: dict | None = None   # Feld -> Gegenstand oder Liste (options.consumes_of)

    mob: str = ""                  # Art des Gegners, "" = wie die Vorlage

    boss: str = ""                 # nur BOSS: "onyxias_lair/onyxia" oder "hyjal_summit" (core/sim/bosses.py)

    name: str = ""                 # unter diesem Namen gespeichert (core/sim/fights.py)

    def as_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict | None) -> "Fight":
        f = cls()
        kinds = {"group": list, "picks": list, "consumes": dict}
        for k, v in (d or {}).items():
            if k in kinds:
                if isinstance(v, kinds[k]):
                    setattr(f, k, v)
            elif hasattr(f, k) and isinstance(v, type(getattr(f, k))):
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


def start_of(template, kind: str, own: str = "") -> Fight:
    """
    Womit eine Art von Kampf beginnt - alles einzeln einstellbar.

    Dungeon: nur, was die eigene Klasse mitbringt; wer sonst dabei ist,
    weiß die Companion nicht und rät es nicht.
    """

    from core.sim import options

    f = defaults_of(template) if template is not None else Fight()
    f.kind = kind
    f.consumes = options.consumes_of(template)
    if kind == DUNGEON:
        f.duration, f.variation, f.level, f.targets = DUNGEON_DURATION, 0, DUNGEON_LEVEL, 1
        f.group = [own] if own else []
        f.picks = options.brings(own, options.role_of(template)) if own else []
    else:
        f.picks = options.picks_of(template)
        f.group = options.owners_of(f.picks)
    if kind == BOSS:
        set_boss(f, "onyxias_lair/onyxia")
    return f


def set_boss(f: Fight, key: str) -> None:
    """Dauer, Stufe und Art eines Schlachtzugbosses - alles danach noch änderbar."""

    from core.sim import bosses

    raid, boss = bosses.find(key)
    if raid is None:
        return
    f.boss = key
    f.level = 63
    f.targets = 1
    f.duration = boss.seconds if boss else raid.seconds
    f.mob = boss.mob if boss else ""


def title_of(f: Fight) -> str:
    """Womit gerechnet wurde, kurz: gespeicherter Name, Boss oder Art des Kampfes."""

    from core.sim import bosses

    if f.name:
        return f.name
    if f.kind == BOSS and bosses.label(f.boss):
        return bosses.label(f.boss)
    return KIND_TEXT.get(f.kind, KIND_TEXT[CUSTOM])


def special_of(raw) -> str:
    """
    Wofür ein Sim gerechnet ist, wenn nicht für den üblichen Schlachtzug:
    gespeicherter Name, Boss oder "Dungeon" - sonst "". Daraus entsteht der
    Name des Profils, damit ein Sim für Onyxia nie den üblichen ersetzt.
    """

    f = raw if isinstance(raw, Fight) else Fight.from_dict(raw if isinstance(raw, dict) else {})
    return f.name or (title_of(f) if f.kind in (BOSS, DUNGEON) else "")


def _minutes(seconds: int) -> str:
    if seconds % 60 == 0:
        return f"{seconds // 60} min"
    return f"{seconds // 60}:{seconds % 60:02d} min" if seconds >= 60 else f"{seconds} s"


def describe(f: Fight) -> str:
    """"3 min · 1 Ziel, Stufe 63 · Buffs: Schlachtzug, Gruppe · Debuffs · Verbrauchsgüter"."""

    parts = [_minutes(f.duration) + (f" ± {f.variation} s" if f.variation else "")]
    parts.append(("1 Ziel" if f.targets == 1 else f"{f.targets} Ziele") + f", Stufe {f.level}")
    if f.kind == BOSS:
        from core.sim import bosses

        parts.insert(0, bosses.label(f.boss) or KIND_TEXT[BOSS])
    if f.mob:
        parts[-1] += f" ({dict(MOBS).get(f.mob, f.mob)})"
    if f.picks is None:
        buffs = [name for on, name in ((f.raid_buffs, "Schlachtzug"), (f.party_buffs, "Gruppe")) if on]
        parts.append("Buffs: " + ", ".join(buffs) if buffs else "ohne Buffs")
        parts.append("Debuffs am Ziel" if f.debuffs else "ohne Debuffs am Ziel")
    else:
        if f.kind == DUNGEON and f.group:
            from core.sim import options

            parts.append("mit " + ", ".join(options.OWNER_LABELS.get(g, g) for g in f.group))
        parts.append(count_text(f.picks))
    if not f.consumables:
        parts.append("ohne Verbrauchsgüter")
    elif f.consumes is None:
        parts.append("mit Verbrauchsgütern")
    else:
        n = consume_count(f.consumes)
        parts.append(f"{n} Verbrauchsgüter" if n > 1 else "1 Verbrauchsgut" if n else "ohne Verbrauchsgüter")
    return " · ".join(parts)


def count_text(picks) -> str:
    """"11 Buffs, 9 Debuffs"."""

    down = sum(1 for k in picks if k.startswith("debuff."))
    up = len(picks) - down
    left = f"{up} Buffs" if up > 1 else "1 Buff" if up else "ohne Buffs"
    right = f"{down} Debuffs" if down > 1 else "1 Debuff" if down else "ohne Debuffs"
    return f"{left}, {right}"


def consume_count(consumes: dict) -> int:
    return sum(len(v) if isinstance(v, list) else bool(v) for v in consumes.values())


def _set_field(message, name: str, value) -> None:
    """Ein Buff-Feld setzen: ja/nein, Rang oder Stufe ("TristateEffectImproved")."""

    field = next((d for d in message.DESCRIPTOR.fields if d.json_name == name), None)
    if field is None:                       # ein neuerer wowsims-Stand hat das Feld nicht mehr
        return
    if field.enum_type is not None:
        number = field.enum_type.values_by_name[value].number if isinstance(value, str) else int(value)
        setattr(message, field.name, number)
    elif field.type == field.TYPE_BOOL:
        setattr(message, field.name, bool(value))
    else:
        setattr(message, field.name, int(value))


def _apply_picks(sw, f: Fight, player, template) -> None:
    """Genau die gewählten Buffs und Debuffs, mit den Werten der Vorlage."""

    from core.sim import options

    for name in ("raid_buffs", "party_buffs", "debuffs"):
        sw.ClearField(name)
    player.ClearField("buffs")
    raid = sw.raid if sw.HasField("raid") else None
    if raid is not None:
        raid.ClearField("buffs")
        raid.ClearField("debuffs")
        for party in raid.parties:
            party.ClearField("buffs")
    party = raid.parties[0] if raid is not None and raid.parties else None
    places = {
        "raid": raid.buffs if raid is not None else sw.raid_buffs,
        "party": party.buffs if party is not None else sw.party_buffs,
        "player": player.buffs,
        "debuff": raid.debuffs if raid is not None else sw.debuffs,
    }
    for key in f.picks or []:
        if key in options.BY_KEY:
            scope, name = key.split(".", 1)
            _set_field(places[scope], name, options.template_value(template, key) or 1)


def _apply_boss(sw, f: Fight, player, encounters) -> list[str]:
    """
    Tank gegen einen Boss, den wowsims nachbildet: dessen Schläge,
    Fähigkeiten und die Heilung, die sein Tank bekommt - und die
    Widerstände, die dabei zählen, kommen in die Gewichte.
    """

    from google.protobuf import json_format

    from core.sim import bosses
    from core.sim.pb import common_pb2

    _raid, boss = bosses.find(f.boss)
    given = next((e for e in encounters or [] if boss and boss.path and e.get("path") == boss.path), None)
    if given is None:
        return ["Tank: Diesen Boss bildet wowsims nicht nach - gerechnet mit den Schlägen des Schlachtzugbosses "
                "der Vorlage, nur Dauer und Stufe stimmen."]
    del sw.encounter.targets[:]
    for row in given.get("targets") or []:
        json_format.ParseDict(row.get("target") or {}, sw.encounter.targets.add(), ignore_unknown_fields=True)
    if given.get("healingModel"):
        player.ClearField("healing_model")
        json_format.ParseDict(given["healingModel"], player.healing_model, ignore_unknown_fields=True)
    for name in boss.resists:
        stat = common_pb2.Stat.Value("Stat" + name)
        if stat not in sw.stats_to_weigh:
            sw.stats_to_weigh.append(stat)
    return [f"Tank: Kampfablauf von {boss.name} nach wowsims, mit der Heilung, die Tanks dort im Mittel bekommen."]


def _apply_consumes(player, consumes: dict) -> None:
    """Die gewählten Verbrauchsgüter; was nicht zur Wahl steht (Trankliste der Rotation), bleibt."""

    from core.sim import options

    given = player.consumables
    for field in given.DESCRIPTOR.fields:
        if field.json_name in options.SINGLE_FIELDS and field.json_name in consumes:
            setattr(given, field.name, int(consumes[field.json_name] or 0))
        elif field.json_name in options.LIST_FIELDS and field.json_name in consumes:
            del getattr(given, field.name)[:]
            getattr(given, field.name).extend(int(n) for n in consumes[field.json_name] or [])


def apply(sw, f: Fight, player, tank: bool = False, template=None, encounters=None) -> list[str]:
    """
    Setzt den Kampf in eine StatWeightsRequest (vor dem Kopieren des
    Spielers in den Schlachtzug der Heiler). Gibt Hinweise zurück.
    `encounters`: die nachgebildeten Kämpfe aus der Datenbank von wowsims.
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
    if f.mob:
        kind = first.DESCRIPTOR.fields_by_name["mob_type"].enum_type.values_by_name.get("MobType" + f.mob)
        if kind is not None:
            first.mob_type = kind.number
    if tank and f.kind == DUNGEON:
        notes.append("Tank: Der Boss schlägt so hart zu wie der Schlachtzugboss der Vorlage – für Dungeonbosse "
                     "nennt wowsims keine Werte. Fürs Überleben ist das Ergebnis vorsichtig gerechnet.")
    del enc.targets[:]
    for _ in range(count):
        enc.targets.add().CopyFrom(first)
    if tank and f.kind == BOSS:
        notes += _apply_boss(sw, f, player, encounters)
    if not f.consumables:
        player.ClearField("consumables")
    elif f.consumes is not None:
        _apply_consumes(player, f.consumes)
    if f.picks is not None:
        _apply_picks(sw, f, player, template)
        return notes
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
    return notes
