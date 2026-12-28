"""
Schlachtzüge und ihre Bosse für den Sim (1.9.0).

Wunsch: „dass man die Schlachtzüge wählen kann und diese Sims dann auch
abspeichern kann“.

Was je Boss bekannt ist - und nur das wird eingestellt:

- **Kampfdauer**: Mitte (Median) der Siege in öffentlichen Berichten von
  Warcraft Logs Forever, Dezember 2026; `kills` sagt, wie viele es waren.
- **Namen und Nummern**: wie in Codex (data/raids.lua).
- **Kampfablauf**: wowsims bildet zwei Bosse nach (Schläge, Fähigkeiten und
  die Heilung, die ihr Tank bekommt): Onyxia und Umbrinoth. Das zählt nur
  für Tanks; für alle anderen ist ein Boss ein Ziel mit Dauer und Rüstung.
- **Art** (Drachkin, Dämon): nur, wo wowsims sie nennt - sonst wie die
  Vorlage. Bewegung, Flugphasen und weitere Ziele kennt der Sim nicht.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Boss:

    id: str

    name: str

    seconds: int

    kills: int

    mob: str = ""

    path: str = ""              # Kampf in der Datenbank von wowsims ("Onyxia's Lair/Onyxia")

    resists: tuple = ()         # Widerstände, die der Sim beim Tank mitrechnet

    note: str = ""


def choices() -> list[tuple[str, str]]:
    """[(Schlüssel, Name)] der Schlachtzüge."""
    return [(r.id, r.name) for r in RAIDS]


@dataclass(frozen=True)
class Raid:

    id: str

    name: str

    bosses: tuple

    @property
    def seconds(self) -> int:
        """Mitte über die Bosse - für den Sim „alle Bosse“."""
        rows = sorted(b.seconds for b in self.bosses)
        return rows[len(rows) // 2]


ONYXIA_NOTE = ("Feuerwiderstand rechnet der Sim nur beim Tank mit: Er steht im Flammenatem. Allen anderen bringt er "
               "keinen Schaden, sondern hält sie am Leben – das misst kein Sim. Eine Pflichtzahl ist nicht belegt. "
               "Flugphase und Welpen kennt wowsims nicht.")

RAIDS = (
    Raid("onyxias_lair", "Onyxias Hort", (
        Boss("onyxia", "Onyxia", 555, 420, "Dragonkin", "Onyxia's Lair/Onyxia", ("FireResistance",), ONYXIA_NOTE),
    )),
    Raid("barrow_deeps", "Barrow Deeps", (
        Boss("deepscar_matriarch", "Frostheuler", 125, 531),
        Boss("well_of_sorrow", "Brunnen des Kummers", 138, 486),
        Boss("amethrax", "Amethrax", 158, 513),
        Boss("khalith_dreadspinner", "Khalith die Schreckensspinnerin", 166, 498),
        Boss("elder_tangleclaw", "Ältester Tangleclaw", 160, 493),
        Boss("ravus_and_darlissa", "Qual der Sayaad", 132, 261),
        Boss("dellynar_songwood", "Del'lynar Sangholz", 150, 265),
        Boss("sonya_darkhallow", "Sonya Darkhallow", 264, 220),
        Boss("umbrinoth", "Umbrinoth", 479, 73, "Demon", "Barrow Deeps/Umbrinoth",
             ("ShadowResistance", "FireResistance"),
             "Beim Tank rechnet wowsims den Kampfablauf mit, samt Wichteln, Teufelswache und Teufelsjägern."),
    )),
    Raid("hyjal_summit", "Hyjal Summit", (
        Boss("bandalar", "Bandalar, Hüter des Gipfels", 142, 666),
        Boss("old_gloomlurker", "Alter Finsterlauerer", 155, 662),
        Boss("time_lost_battalion", "Zeitverlorenes Bataillon", 206, 601),
        Boss("sylvesteris_dusksong", "Sylvestris und Sturmgeist", 186, 587),
        Boss("anara_chillwind", "Priesterin der Finsternis", 114, 563),
        Boss("elder_minderel", "Die Wiederherstellung von Ala'ro", 261, 540),
        Boss("tracker_stillwind", "Fährtenleser Stillwind", 148, 499),
        Boss("ancient_of_decay", "Urtum des Verfalls", 125, 642),
        Boss("gharalis_the_abyssal", "Gharalis der Abgründige", 158, 640),
        Boss("kathris_the_haunted", "Kathris die Verwunschene", 168, 589),
        Boss("council_of_thorns", "Rat der Dornen", 234, 441),
        Boss("nythus_the_dreambound", "Nythus der Traumgebundene", 196, 415),
        Boss("the_wild_king", "Der Wildniskönig", 228, 358),
    )),
)


def raid(raid_id: str) -> Raid | None:
    return next((r for r in RAIDS if r.id == raid_id), None)


def find(key: str) -> tuple[Raid | None, Boss | None]:
    """"onyxias_lair/onyxia" -> (Schlachtzug, Boss); ohne Boss: alle Bosse dieses Schlachtzugs."""

    raid_id, _, boss_id = (key or "").partition("/")
    r = raid(raid_id)
    return r, next((b for b in r.bosses if b.id == boss_id), None) if r else None


def label(key: str) -> str:
    r, b = find(key)
    return b.name if b else r.name if r else ""


def resisted(resistance: float, level: int = 63) -> float:
    """Anteil des Zauberschadens, den ein Widerstand im Mittel abhält - Formel von wowsims (R / (R + 8 L + 19))."""

    value = max(0.0, float(resistance or 0))
    return value / (value + 8 * level + 19)


def note_of(key: str) -> str:
    """Was man zu diesem Kampf wissen muss."""

    r, b = find(key)
    if r is None:
        return ""
    if b is None:
        return (f"{r.name}, alle Bosse: Die Dauer ist die Mitte über {len(r.bosses)} Bosse aus öffentlichen Berichten.")
    text = f"Dauer: Mitte aus {b.kills} Siegen in öffentlichen Berichten."
    if b.note:
        text += " " + b.note
    if "FireResistance" in b.resists and b.id == "onyxia":
        text += (f" Zur Einordnung: 100 Feuerwiderstand halten im Mittel {resisted(100) * 100:.0f} % des Feuerschadens ab, "
                 f"200 rund {resisted(200) * 100:.0f} %.")
    return text
