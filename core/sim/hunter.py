"""
Begleiter, Munition und Köcher des Jägers im Sim (1.5.0) - ohne Qt.

Anlass (Spieler, Dezember 2026): ein Jäger mit Tier und ohne „Einsamer
Wolf“ bekam die Treffsicherheits-Vorlage von wowsims - die rechnet ohne
Tier, weil sie für „Einsamer Wolf“ gebaut ist. Ihm fehlten damit der
Schaden des Tieres und der Bonus von „Einsamer Wolf“; der Sim war deutlich
zu niedrig. Die Tierherrschafts-Vorlage wiederum hat weder Munition noch
Köcher.

Deshalb kommt aus dem Spiel, was WeintCodex ab 1.1.23.0 in die Anfrage legt
(`hunter`, docs/sim-bridge.md):

* **Tier:** die Familie des Tieres, das draußen ist - oder das zuletzt
  gesehene (`away`). Ist keines draußen und „Einsamer Wolf“ geskillt,
  rechnet der Sim ohne Tier. Nie gesehen: wie die Vorlage, und das steht
  dabei. Auf der Seite lässt sich das Tier auch selbst wählen.
* **Munition / Köcher:** die Gegenstandsnummer. wowsims kennt nur eine
  Liste davon (die Nummern sind dort die Werte der Aufzählung); was es
  nicht kennt, rechnet es nicht - ohne Bonus, und das steht dabei.
  Erfunden wird keine Munition.

Angriffstempo und Fähigkeiten des Tieres kennt das Spiel nicht über die
Anfrage; setzt der Sim ein Tier in eine Vorlage ohne Tier, kommen sie aus
der Begleiter-Vorlage von wowsims - auch das steht dabei.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from core.sim import catalog
from core.sim.pb import hunter_pb2


Options = hunter_pb2.HunterOptions

# Familie (englischer Schlüssel aus Codex data/beasts.lua, Tabellen des
# Forever-Clients) -> PetType von wowsims. Familien, die wowsims nicht
# kennt, fehlen hier - sie werden gemeldet, nicht ersetzt.
FAMILY_TO_PET = {
    "Bat": "Bat", "Bear": "Bear", "Bird of Prey": "BirdOfPrey", "Boar": "Boar", "Carrion Bird": "CarrionBird",
    "Cat": "Cat", "Crab": "Crab", "Crocolisk": "Crocilisk", "Fox": "Fox", "Gorilla": "Gorilla", "Hyena": "Hyena",
    "Raptor": "Raptor", "Scorpid": "Scorpid", "Spider": "Spider", "Tallstrider": "Tallstrider", "Turtle": "Turtle",
    "Wind Serpent": "WindSerpent", "Wolf": "Wolf",
}

# Wahl auf der Seite: "game" = wie im Spiel, "none" = ohne Tier, sonst ein PetType.
GAME = "game"
NONE = "none"

LONE_WOLF = "Lone Wolf"     # Name im Talentbaum von wowsims


def pet_choices() -> list[tuple[str, str]]:
    """(Beschriftung, Wert) für die Auswahl - deutsche Namen wie im Spiel."""

    out = [("Begleiter: wie im Spiel", GAME), ("Ohne Begleiter", NONE)]
    for pet in sorted(set(FAMILY_TO_PET.values()), key=lambda p: catalog.PET_LABELS.get(p, p)):
        if pet in catalog.PET_LABELS:
            out.append((f"Mit {catalog.PET_LABELS[pet]}", pet))
    return out


def ammo_name(value: int) -> str:
    try:
        return Options.Ammo.Name(int(value))
    except ValueError:
        return ""


def quiver_name(value: int) -> str:
    try:
        return Options.QuiverBonus.Name(int(value))
    except ValueError:
        return ""


def has_lone_wolf(ranks: dict | None) -> bool:
    from core.sim import talents as sim_talents

    for tree in sim_talents.trees("hunter"):
        for t in tree:
            if t.english == LONE_WOLF:
                return int((ranks or {}).get(t.definition, 0) or 0) > 0
    return False


def pet_defaults() -> dict:
    """Tieroptionen der Begleiter-Vorlage von wowsims (Tempo, Laufzeit, Reflexe)."""

    for t in catalog.templates():
        if t.spec != "SpecHunter":
            continue
        opts = catalog._class_options(t.request)
        if opts.get("petType") and opts.get("petType") != "PetNone":
            return {k: opts[k] for k in ("petUptime", "cobraReflexes", "petAttackSpeed") if k in opts}
    return {}


@dataclass
class Applied:

    lines: list = field(default_factory=list)       # womit gerechnet wurde, in Worten

    warnings: list = field(default_factory=list)

    pet: str = ""                                   # PetType oder "" (ohne)

    def as_dict(self) -> dict:
        return {"pet": self.pet, "text": " · ".join(self.lines)}


def _pet_label(pet: str) -> str:
    return catalog.PET_LABELS.get(pet, pet)


def _as_template(pet: str, why: str) -> str:
    return f"wie die Vorlage {'mit ' + _pet_label(pet) if pet else 'ohne Tier'} ({why})"


def apply(opts, hunter: dict | None, ranks: dict | None, choice: str = GAME) -> Applied:
    """
    Setzt Tier, Munition und Köcher in `opts` (HunterOptions der Vorlage).
    `hunter`: die Angaben aus der Anfrage (core/sim/requests.SimRequest.hunter)
    oder None (Addon vor 1.1.23.0).
    """

    out = Applied()
    template_pet = Options.PetType.Name(opts.pet_type) if opts.pet_type else ""
    pet = template_pet
    pet_line = ""

    if choice == NONE:
        pet, pet_line = "", "keiner (selbst gewählt)"
    elif choice and choice != GAME:
        pet, pet_line = choice, f"mit {_pet_label(choice)} (selbst gewählt)"
    else:
        seen = (hunter or {}).get("pet")
        lone = has_lone_wolf(ranks)
        if hunter is None:
            pet_line = _as_template(pet, "dein Tier nennt erst WeintCodex ab 1.1.23.0")
        elif not seen:
            if lone:
                pet, pet_line = "", "keiner (Einsamer Wolf, kein Tier gesehen)"
            else:
                pet_line = _as_template(pet, "im Spiel noch kein Tier gesehen")
        elif seen.get("away") and lone:
            pet, pet_line = "", "keiner (Einsamer Wolf, kein Tier draußen)"
        else:
            family = seen.get("family") or ""
            mapped = FAMILY_TO_PET.get(family, "")
            name = seen.get("name") or family or "unbekannt"
            if not mapped:
                out.warnings.append(f"Tierart „{name}“ kennt wowsims nicht – Begleiter wie die Vorlage gerechnet.")
                pet_line = _as_template(pet, f"„{name}“ kennt wowsims nicht")
            else:
                pet = mapped
                pet_line = f"mit {_pet_label(pet)} " + ("(zuletzt im Spiel gesehen)" if seen.get("away")
                                                         else "(wie im Spiel)")

    if pet:
        opts.pet_type = Options.PetType.Value(pet)
        if not template_pet:
            defaults = pet_defaults()
            if opts.pet_uptime <= 0:
                opts.pet_uptime = float(defaults.get("petUptime", 1))
            if not opts.pet_attack_speed and defaults.get("petAttackSpeed"):
                opts.pet_attack_speed = Options.PetAttackSpeed.Value(defaults["petAttackSpeed"])
            if "cobraReflexes" in defaults:
                opts.cobra_reflexes = bool(defaults["cobraReflexes"])
            pet_line += "; Tempo und Fähigkeiten des Tieres wie in der Begleiter-Vorlage von wowsims"
    else:
        opts.pet_type = Options.PetType.Value("PetNone")
    out.pet = pet
    out.lines.append("Begleiter: " + pet_line)

    for key, field_name, enum, label in (("ammo", "ammo", Options.Ammo, "Munition"),
                                         ("quiver", "quiver_bonus", Options.QuiverBonus, "Köcher")):
        value = (hunter or {}).get(key) if hunter is not None else None
        current = getattr(opts, field_name)
        if hunter is None or value is None:
            out.lines.append(f"{label}: wie die Vorlage" + ("" if current else " (keine)")
                             + (" – WeintCodex hat keine genannt" if hunter is not None else ""))
            continue
        if value is False:
            setattr(opts, field_name, 0)
            out.lines.append(f"{label}: keine angelegt")
            continue
        try:
            known = enum.Name(int(value))
        except ValueError:
            known = ""
        shown = hunter.get(key + "Name") or f"Gegenstand {int(value)}"
        if known and int(value) != 0:
            setattr(opts, field_name, int(value))
            out.lines.append(f"{label}: {shown}")
        else:
            setattr(opts, field_name, 0)
            out.lines.append(f"{label}: {shown}, ohne Bonus gerechnet")
            out.warnings.append(f"{label} „{shown}“ kennt wowsims nicht – ohne Bonus gerechnet.")
    return out
