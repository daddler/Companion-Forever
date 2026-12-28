"""
Womit gerechnet wird, im Einzelnen (1.9.0): Buffs, Debuffs, Verbrauchsgüter.

Wunsch: „die Möglichkeit muss bestehen, mehrere Optionen einstellen zu
können: welche Buffs verfügbar, Dungeon oder Raids usw.“ - so, wie es
wowsims selbst kann.

Woher die Angaben kommen:

- **Welche Buffs es gibt** und welcher Zauber dahintersteht:
  resources/wowsims/options.json (erzeugt, aus dem Buffverzeichnis von
  wowsims). Namen und Symbole über core/sim/names.py aus dem Client.
- **Welche Klasse etwas mitbringt** und was ein einzelner Spieler nicht
  gleichzeitig halten kann (ein Segen je Paladin, ein Fluch je
  Hexenmeister, ein Totem je Element): Spielregeln, hier als Tabelle.
- **Welche Verbrauchsgüter zur Wahl stehen**: nur, was wowsims in seinen
  Vorlagen für dieselbe Rolle selbst verwendet - keine eigene Empfehlung.

Widerstände stehen nur zur Wahl, wo sie etwas ändern: Feuer und Schatten
treffen den Tank bei Onyxia und Umbrinoth (core/sim/bosses.py).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

from core.resources import Resources
from core.sim import catalog, names

CAMP, ITEM = "CAMP", "ITEM"

# Reihenfolge der Zeilen auf der Seite.
OWNERS = ("WARRIOR", "PALADIN", "HUNTER", "ROGUE", "PRIEST", "SHAMAN", "MAGE", "WARLOCK", "DRUID")

OWNER_LABELS = dict(catalog.CLASS_LABELS, **{CAMP: "Lager", ITEM: "Gegenstände"})

MELEE, RANGED, CASTER, HEAL, TANK = "melee", "ranged", "caster", "heal", "tank"

SPEC_ROLE = {
    "SpecBalanceDruid": CASTER, "SpecFeralCatDruid": MELEE, "SpecFeralBearDruid": TANK, "SpecRestorationDruid": HEAL,
    "SpecHunter": RANGED, "SpecMage": CASTER, "SpecHolyPaladin": HEAL, "SpecProtectionPaladin": TANK,
    "SpecRetributionPaladin": MELEE, "SpecDpsPriest": CASTER, "SpecHealerPriest": HEAL, "SpecRogue": MELEE,
    "SpecElementalShaman": CASTER, "SpecEnhancementShaman": MELEE, "SpecRestorationShaman": HEAL,
    "SpecWarlock": CASTER, "SpecDpsWarrior": MELEE, "SpecProtectionWarrior": TANK,
}

ALL = (MELEE, RANGED, CASTER, HEAL, TANK)
WEAPON = (MELEE, RANGED, TANK)
MAGIC = (CASTER, HEAL)

#
# Feld -> (wer es mitbringt, was davon nur einmal je Spieler geht, für
# welche Rollen es beim Hinzufügen der Klasse gleich an ist).
# Aus ab Werk: was ein Talent oder einen bestimmten Spieler braucht
# (Manaflut, Seele der Macht, Anregen, Dunkle Inspiration).
#
_TABLE = (
    ("raid.battleShout", "WARRIOR", "", WEAPON),
    ("debuff.sunderArmor", "WARRIOR", "", WEAPON),
    ("debuff.demoralizingShout", "WARRIOR", "", (TANK,)),
    ("debuff.thunderClap", "WARRIOR", "", (TANK,)),

    ("player.greaterBlessingOfKings", "PALADIN", "Segen", (TANK,)),
    ("player.greaterBlessingOfMight", "PALADIN", "Segen", (MELEE, RANGED)),
    ("player.greaterBlessingOfWisdom", "PALADIN", "Segen", MAGIC),
    ("party.devotionAura", "PALADIN", "Aura", (TANK,)),
    ("party.retributionAura", "PALADIN", "Aura", (MELEE, RANGED)),
    ("party.concentrationAura", "PALADIN", "Aura", MAGIC),
    ("raid.fireResistanceAura", "PALADIN", "Aura", ()),
    ("raid.shadowResistanceAura", "PALADIN", "Aura", ()),
    ("debuff.judgementOfWisdom", "PALADIN", "Richturteil", (RANGED, CASTER, HEAL)),
    ("debuff.judgementOfTheCrusader", "PALADIN", "Richturteil", ()),
    ("debuff.judgementOfLight", "PALADIN", "Richturteil", (MELEE, TANK)),
    ("debuff.vindication", "PALADIN", "", ()),

    ("raid.trueshotAura", "HUNTER", "", ()),
    ("raid.furiousHowl", "HUNTER", "", ()),
    ("debuff.huntersMark", "HUNTER", "", ALL),
    ("debuff.scorpidSting", "HUNTER", "", ()),
    ("debuff.demoralizingScreech", "HUNTER", "", ()),
    ("debuff.dustCloud", "HUNTER", "", ()),

    ("debuff.exposeArmor", "ROGUE", "", ()),

    ("raid.powerWordFortitude", "PRIEST", "", ALL),
    ("raid.prayerOfSpirit", "PRIEST", "", ALL),
    ("raid.shadowProtection", "PRIEST", "", ("tank",)),
    ("player.powerInfusions", "PRIEST", "", ()),
    ("party.darkInspiration", "PRIEST", "", ()),
    ("debuff.hexOfWeakness", "PRIEST", "", ()),

    ("raid.strengthOfEarthTotem", "SHAMAN", "Erdtotem", WEAPON),
    ("party.stoneskinTotem", "SHAMAN", "Erdtotem", ()),
    ("raid.windfuryTotem", "SHAMAN", "Lufttotem", (MELEE, TANK)),
    ("raid.graceOfAirTotem", "SHAMAN", "Lufttotem", (RANGED,)),
    ("raid.flametongueTotem", "SHAMAN", "", ()),
    ("party.manaSpringTotem", "SHAMAN", "Wassertotem", ALL),
    ("party.manaTideTotems", "SHAMAN", "Wassertotem", ()),

    ("raid.fireResistanceTotem", "SHAMAN", "Wassertotem", ()),

    ("raid.arcaneIntellect", "MAGE", "", ALL),

    ("party.bloodPact", "WARLOCK", "", (TANK,)),
    ("debuff.curseOfElements", "WARLOCK", "Fluch", (CASTER,)),
    ("debuff.curseOfRecklessness", "WARLOCK", "Fluch", (MELEE, RANGED)),
    ("debuff.curseOfWeakness", "WARLOCK", "Fluch", (TANK,)),

    ("raid.markOfTheWild", "DRUID", "", ALL),
    ("player.thorns", "DRUID", "", (TANK,)),
    ("player.innervates", "DRUID", "", ()),
    ("raid.leaderOfThePack", "DRUID", "Gestalt", ()),
    ("raid.moonkinAura", "DRUID", "Gestalt", ()),
    ("debuff.faerieFire", "DRUID", "", WEAPON),
    ("debuff.insectSwarm", "DRUID", "", ()),
    ("debuff.demoralizingRoar", "DRUID", "", ()),

    ("raid.campLodestone", CAMP, "", ()),
    ("raid.campSharpeningWheel", CAMP, "", ()),
    ("raid.campFirstAidKit", CAMP, "", ()),
    ("raid.campIncenseCandle", CAMP, "", ()),
    ("raid.campFactionBanner", CAMP, "", ()),
    ("raid.campEnchantedLute", CAMP, "", ()),
    ("raid.campFishBowl", CAMP, "", ()),
    ("raid.campManaWell", CAMP, "", ()),
    ("raid.campChair", CAMP, "", ()),

    ("party.atieshMage", ITEM, "", ()),
    ("party.atieshWarlock", ITEM, "", ()),
    ("party.atieshDruid", ITEM, "", ()),
    ("party.atieshPriest", ITEM, "", ()),
    ("party.darkspear", ITEM, "", ()),
    ("party.admiralsHat", ITEM, "", ()),
    ("party.headmastersCharge", ITEM, "", ()),
    ("debuff.thunderfury", ITEM, "", ()),
    ("debuff.armorShatter", ITEM, "", ()),
    ("debuff.punctureArmor", ITEM, "", ()),
    ("debuff.giftOfArthas", ITEM, "", ()),
)

# Bei Buffs aus Gegenständen sagt der Gegenstand mehr als sein Zauber.
_ITEM_OF = {"party.darkspear": 12802, "party.admiralsHat": 10030, "party.headmastersCharge": 13937,
            "debuff.thunderfury": 19019, "debuff.armorShatter": 12798, "debuff.punctureArmor": 13204,
            "debuff.giftOfArthas": 9088}
_ATIESH = {"party.atieshMage": "MAGE", "party.atieshWarlock": "WARLOCK", "party.atieshDruid": "DRUID",
           "party.atieshPriest": "PRIEST"}

# Hier heißt der erste Zauber wie das, was man wirkt, nicht wie das, was wirkt.
_BY_AURA = {"debuff.judgementOfWisdom", "debuff.judgementOfTheCrusader", "debuff.judgementOfLight",
            "raid.moonkinAura"}

# Von diesen zählt je Zeile nur der stärkste (Kategorien von wowsims,
# ui/features/settings/model/buffs_debuffs.ts: „stronger applies“).
_STRONGEST = (
    ("raid.arcaneIntellect", "raid.campIncenseCandle"),
    ("player.greaterBlessingOfKings", "raid.campFishBowl"),
    ("raid.prayerOfSpirit", "raid.campFactionBanner"),
    ("raid.markOfTheWild", "raid.campEnchantedLute"),
    ("raid.powerWordFortitude", "raid.campFirstAidKit"),
    ("player.greaterBlessingOfMight", "raid.campLodestone"),
    ("player.greaterBlessingOfWisdom", "raid.campManaWell"),
    ("raid.strengthOfEarthTotem", "raid.campSharpeningWheel"),
    ("raid.battleShout", "raid.furiousHowl"),
    ("raid.leaderOfThePack", "raid.moonkinAura", "raid.campChair"),
    ("debuff.sunderArmor", "debuff.exposeArmor"),
    ("debuff.curseOfRecklessness", "debuff.faerieFire", "debuff.dustCloud", "debuff.armorShatter",
     "debuff.punctureArmor"),
    ("debuff.demoralizingShout", "debuff.demoralizingRoar", "debuff.demoralizingScreech", "debuff.hexOfWeakness",
     "debuff.vindication"),
    ("debuff.insectSwarm", "debuff.scorpidSting"),
)


@dataclass(frozen=True)
class Buff:

    key: str                    # "raid.markOfTheWild"

    owner: str                  # Klasse, CAMP oder ITEM

    slot: str                   # "Segen": davon geht je Spieler nur eins

    roles: tuple                # beim Hinzufügen der Klasse gleich an

    @property
    def debuff(self) -> bool:
        return self.key.startswith("debuff.")

    @property
    def label(self) -> str:
        if self.key in _ATIESH:
            return f"Atiesh ({OWNER_LABELS[_ATIESH[self.key]]})"
        if self.key in _ITEM_OF:
            return names.item(_ITEM_OF[self.key]) or names.item_english(_ITEM_OF[self.key]) or self.key
        spells = _spells().get(self.key) or []
        for number in reversed(spells) if self.key in _BY_AURA else spells:
            if names.spell(number):
                return names.spell(number)
        return self.key.split(".")[-1]

    @property
    def icon(self) -> str:
        if self.key in _ITEM_OF:
            return names.item_icon(_ITEM_OF[self.key])
        return next((i for i in (names.icon(f"s{n}") for n in _spells().get(self.key) or []) if i), "")

    @property
    def hint(self) -> str:
        """Was man dazu wissen muss - für den Tooltip."""

        lines = ["Debuff am Ziel" if self.debuff else "Buff"]
        rivals = [BY_KEY[k].label for row in _STRONGEST if self.key in row for k in row if k != self.key]
        if rivals:
            lines.append("Nur der stärkste zählt, zusammen mit: " + ", ".join(rivals) + ".")
        if self.slot:
            lines.append(f"Ein {OWNER_LABELS[self.owner]} hält davon nur eins aufrecht ({self.slot}).")
        return "\n".join(lines)


# Widerstände: beim Tank zählen sie gegen Bosse, die der Sim nachbildet;
# allen anderen fügt der Boss dort keinen Zauberschaden zu.
RESISTS = frozenset(("raid.fireResistanceAura", "raid.shadowResistanceAura", "raid.shadowProtection",
                     "raid.fireResistanceTotem"))

BUFFS = tuple(Buff(*row) for row in _TABLE)
BY_KEY = {b.key: b for b in BUFFS}


@lru_cache(maxsize=1)
def _data() -> dict:
    path = Resources.root() / "resources" / "wowsims" / "options.json"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _spells() -> dict:
    return {b["key"]: b["spells"] for b in _data().get("buffs", [])}


def known() -> set:
    """Alle Felder, die dieser wowsims-Stand kennt."""
    return set(_spells())


def role_of(template) -> str:
    if template is None:
        return MELEE
    if template.tank:
        return TANK
    if template.healer:
        return HEAL
    return SPEC_ROLE.get(template.spec, MELEE)


def of(owner: str) -> list[Buff]:
    return [b for b in BUFFS if b.owner == owner]


def brings(owner: str, role: str) -> list[str]:
    """Was eine Klasse mitbringt, wenn sie zur Gruppe kommt."""
    return [b.key for b in of(owner) if role in b.roles]


# --------------------------------------------------
# Gruppe und Auswahl - reine Rechnung, damit die Seite nur zeichnet
# --------------------------------------------------

def ordered(keys) -> list[str]:
    chosen = set(keys)
    return [b.key for b in BUFFS if b.key in chosen]


def owners_of(keys) -> list[str]:
    """Klassen, von denen etwas gewählt ist."""
    present = {BY_KEY[k].owner for k in keys if k in BY_KEY}
    return [o for o in OWNERS if o in present]


def toggle(keys, key: str, on: bool, single: bool = False) -> list[str]:
    """
    Einen Buff an- oder ausschalten. `single`: von jeder Klasse ist nur ein
    Spieler dabei (Dungeon) - dann löst ein Segen den anderen ab.
    """

    chosen = set(keys)
    if not on:
        chosen.discard(key)
        return ordered(chosen)
    buff = BY_KEY[key]
    if single and buff.slot:
        chosen -= {b.key for b in of(buff.owner) if b.slot == buff.slot}
    chosen.add(key)
    return ordered(chosen)


def join(keys, owner: str, role: str) -> list[str]:
    return ordered(set(keys) | set(brings(owner, role)))


def leave(keys, owner: str) -> list[str]:
    return ordered(k for k in keys if k not in BY_KEY or BY_KEY[k].owner != owner)


# --------------------------------------------------
# Verbrauchsgüter
# --------------------------------------------------

# Felder mit genau einem Gegenstand. True: nur, was Vorlagen derselben
# Klasse verwenden (Gifte, Zaubersteine, Wut- und Manatränke).
CONSUMES = (
    ("flaskId", "Fläschchen", False),
    ("foodId", "Essen", False),
    ("mhImbueId", "Öl oder Stein, Waffenhand", False),
    ("ohImbueId", "Öl oder Stein, Schildhand", False),
    ("mhWeaponImbueId", "Gift oder Zauberstein, Waffenhand", True),
    ("ohWeaponImbueId", "Gift, Schildhand", True),
    ("offensivePotId", "Kampftrank", False),
    ("resourcePotId", "Mana- oder Wuttrank", True),
    ("defensivePotId", "Schutztrank", False),
    ("conjuredId", "Rune, Stein oder Tee", True),
    ("explosiveId", "Sprengstoff", False),
)
CONSUME_LISTS = (("elixirIds", "Elixiere"), ("extraIds", "Weitere"))
# In keiner Vorlage, für Tanks bei Onyxia aber der Trank der Wahl: Großer Feuerschutztrank.
FIRE_POTIONS = (13457,)
SINGLE_FIELDS = tuple(f for f, _, _ in CONSUMES)
LIST_FIELDS = tuple(f for f, _ in CONSUME_LISTS)


def item_label(number: int) -> str:
    return names.item(number) or names.item_english(number)


@lru_cache(maxsize=256)
def _used(field: str, role: str, cls: str) -> tuple:
    """Was Vorlagen dieser Rolle (und, falls genannt, Klasse) in diesem Feld tragen, das Häufigste zuerst."""

    counts: dict[int, int] = {}
    for t in catalog.templates():
        if t.variant == "solo" or role_of(t) != role or (cls and t.cls != cls):
            continue
        value = ((t.request.get("player") or {}).get("consumables") or {}).get(field)
        for number in value if isinstance(value, list) else [value]:
            if number and item_label(number):
                counts[number] = counts.get(number, 0) + 1
    return tuple(sorted(counts, key=lambda n: (-counts[n], n)))


def choices(field: str, template) -> list[int]:
    """Gegenstände zur Wahl; der der Vorlage zuerst."""

    if template is None:
        return []
    own = dict((f, only) for f, _, only in CONSUMES).get(field, False)
    value = ((template.request.get("player") or {}).get("consumables") or {}).get(field)
    first = [n for n in (value if isinstance(value, list) else [value]) if n and item_label(n)]
    rest = _used(field, role_of(template), template.cls if own else "")
    extra = FIRE_POTIONS if field == "defensivePotId" and role_of(template) == TANK else ()
    return list(dict.fromkeys(first + list(rest) + list(extra)))


def consumes_of(template) -> dict:
    """Die Verbrauchsgüter der Vorlage als Auswahl; ohne Vorlage leer."""

    given = ((template.request.get("player") or {}).get("consumables") or {}) if template is not None else {}
    out = {f: int(given.get(f) or 0) for f in SINGLE_FIELDS}
    out.update({f: [int(n) for n in given.get(f) or []] for f in LIST_FIELDS})
    return out


def picks_of(template) -> list[str]:
    """Die Buffs und Debuffs, die die Vorlage einschaltet."""

    if template is None:
        return []
    tank = role_of(template) == TANK
    return ordered(k for k in BY_KEY if (tank or k not in RESISTS) and template_value(template, k))


def template_value(template, key: str):
    """Der Wert der Vorlage für ein Feld (Rang, "TristateEffectImproved" ...) oder None."""

    if template is None:
        return None
    scope, name = key.split(".", 1)
    req = template.request or {}
    raid = req.get("raid") or {}
    parties = raid.get("parties") or [{}]
    places = {
        "raid": (req.get("raidBuffs"), raid.get("buffs")),
        "party": (req.get("partyBuffs"), (parties[0] or {}).get("buffs")),
        "player": ((req.get("player") or {}).get("buffs"),),
        "debuff": (req.get("debuffs"), raid.get("debuffs")),
    }[scope]
    for place in places:
        if place and place.get(name):
            return place[name]
    return None
