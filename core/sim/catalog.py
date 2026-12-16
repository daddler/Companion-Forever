"""
Vorlagen und Talentbäume von wowsims (resources/wowsims, erzeugt von
scripts/import_wowsims.py - nie von Hand ändern).

Hier fällt auch die Wahl der Vorlage: welche Spec und welcher Build zu
den Talenten eines Charakters passen. Das Addon nennt keine
Spezialisierung (der Client tut es nicht verlässlich); gewählt wird die
Vorlage, deren Talentstring den Talenten des Spielers am nächsten
liegt, unter denen mit demselben Hauptbaum. Der Spieler sieht die Wahl
und kann sie ändern - Katze oder Bär etwa ist aus den Punkten allein
nicht sicher zu erkennen.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache

from core.resources import Resources


# classFile des Clients -> Talentbaum-Datei von wowsims
CLASS_FILES = {
    "DRUID": "druid", "HUNTER": "hunter", "MAGE": "mage", "PALADIN": "paladin", "PRIEST": "priest",
    "ROGUE": "rogue", "SHAMAN": "shaman", "WARLOCK": "warlock", "WARRIOR": "warrior",
}

# Spec von wowsims -> Klasse
SPEC_CLASS = {
    "SpecBalanceDruid": "druid", "SpecFeralCatDruid": "druid", "SpecFeralBearDruid": "druid",
    "SpecRestorationDruid": "druid", "SpecHunter": "hunter", "SpecMage": "mage",
    "SpecHolyPaladin": "paladin", "SpecProtectionPaladin": "paladin", "SpecRetributionPaladin": "paladin",
    "SpecDpsPriest": "priest", "SpecHealerPriest": "priest", "SpecRogue": "rogue",
    "SpecElementalShaman": "shaman", "SpecEnhancementShaman": "shaman", "SpecRestorationShaman": "shaman",
    "SpecWarlock": "warlock", "SpecDpsWarrior": "warrior", "SpecProtectionWarrior": "warrior",
}

SPEC_LABELS = {
    "SpecBalanceDruid": "Gleichgewicht", "SpecFeralCatDruid": "Wildheit (Katze)",
    "SpecFeralBearDruid": "Wildheit (Bär)", "SpecRestorationDruid": "Wiederherstellung",
    "SpecHunter": "Jäger", "SpecMage": "Magier", "SpecHolyPaladin": "Heilig",
    "SpecProtectionPaladin": "Schutz", "SpecRetributionPaladin": "Vergeltung",
    "SpecDpsPriest": "Schatten", "SpecHealerPriest": "Heiler", "SpecRogue": "Schurke",
    "SpecElementalShaman": "Elementar", "SpecEnhancementShaman": "Verstärkung",
    "SpecRestorationShaman": "Wiederherstellung", "SpecWarlock": "Hexenmeister",
    "SpecDpsWarrior": "Schaden", "SpecProtectionWarrior": "Schutz",
}

# Bäume, für die wowsims keinen Sim hat (nur den Gearplaner).
NO_SIM = {("druid", 2): "Wiederherstellung (Druide)", ("shaman", 2): "Wiederherstellung (Schamane)"}

CLASS_LABELS = {
    "DRUID": "Druide", "HUNTER": "Jäger", "MAGE": "Magier", "PALADIN": "Paladin",
    "PRIEST": "Priester", "ROGUE": "Schurke", "SHAMAN": "Schamane", "WARLOCK": "Hexenmeister",
    "WARRIOR": "Krieger",
}


def class_label(class_token: str) -> str:
    token = (class_token or "").upper()
    return CLASS_LABELS.get(token, class_token or "?")


VARIANT_LABELS = {"raid": "Schlachtzug", "tank": "Schlachtzug (Tank)", "solo": "Allein, 60 s"}


@dataclass
class Template:

    id: str

    spec: str

    label: str

    variant: str

    tank: bool

    healer: bool

    talents: str

    ratios: list

    request: dict = field(repr=False, default_factory=dict)

    @property
    def cls(self) -> str:
        return SPEC_CLASS.get(self.spec, "")

    @property
    def title(self) -> str:
        spec = SPEC_LABELS.get(self.spec, self.spec)
        return f"{spec} – {self.label} – {VARIANT_LABELS.get(self.variant, self.variant)}"


@lru_cache(maxsize=1)
def _load(name: str) -> dict:
    path = Resources.root() / "resources" / "wowsims" / name
    return json.loads(path.read_text(encoding="utf-8"))


def source() -> str:
    """Der wowsims-Stand, aus dem die Vorlagen stammen."""
    return str(_load("templates.json").get("source", ""))


def templates() -> list[Template]:
    out = []
    for t in _load("templates.json").get("templates", []):
        out.append(Template(
            id=t["id"], spec=t["spec"], label=t["label"], variant=t["variant"], tank=bool(t.get("tank")),
            healer=bool(t.get("healer")), talents=t.get("talents", ""), ratios=list(t.get("ratios") or []),
            request=t["request"],
        ))
    return out


def template(template_id: str) -> Template | None:
    for t in templates():
        if t.id == template_id:
            return t
    return None


def trees(cls: str) -> list:
    return _load("talents.json").get("classes", {}).get(cls, [])


# --------------------------------------------------
# Talente
# --------------------------------------------------

@dataclass
class TalentResult:

    string: str = ""

    points: list = field(default_factory=lambda: [0, 0, 0])

    unknown: list = field(default_factory=list)   # definitionIDs, die kein Baum kennt

    capped: list = field(default_factory=list)    # über dem Höchstrang

    @property
    def main_tree(self) -> int:
        return max(range(3), key=lambda i: self.points[i]) if any(self.points) else -1


def talent_string(cls: str, ranks: dict) -> TalentResult:
    """definitionID -> Rang (vom Addon) als Talentstring von wowsims."""

    result = TalentResult()
    known = set()
    parts = []
    for ti, tree in enumerate(trees(cls)):
        digits = []
        for def_id, max_points in tree["talents"]:
            rank = int(ranks.get(def_id, 0) or 0)
            known.add(def_id)
            if rank > max_points:
                result.capped.append(def_id)
                rank = max_points
            rank = max(rank, 0)
            result.points[ti] += rank
            digits.append(str(min(rank, 9)))
        parts.append("".join(digits).rstrip("0"))
    result.unknown = sorted(d for d in ranks if d not in known and ranks[d])
    while parts and parts[-1] == "":
        parts.pop()
    result.string = "-".join(parts)
    return result


def _digits(cls: str, string: str) -> list[list[int]]:
    out = []
    pieces = (string or "").split("-")
    for ti, tree in enumerate(trees(cls)):
        piece = pieces[ti] if ti < len(pieces) else ""
        out.append([int(piece[i]) if i < len(piece) and piece[i].isdigit() else 0 for i in range(len(tree["talents"]))])
    return out


def main_tree_of(cls: str, string: str) -> int:
    sums = [sum(t) for t in _digits(cls, string)]
    return max(range(len(sums)), key=lambda i: sums[i]) if any(sums) else -1


def distance(cls: str, a: str, b: str) -> int:
    da, db = _digits(cls, a), _digits(cls, b)
    return sum(abs(x - y) for ta, tb in zip(da, db) for x, y in zip(ta, tb))


def candidates(class_token: str, variant: str | None = None) -> list[Template]:
    cls = CLASS_FILES.get((class_token or "").upper(), "")
    out = [t for t in templates() if t.cls == cls]
    if variant:
        out = [t for t in out if t.variant == variant]
    return out


def choose(class_token: str, talents: TalentResult, solo: bool = False) -> tuple[Template | None, str]:
    """
    Die passendste Vorlage und, wenn keine passt, warum nicht.

    Schlachtzug: bei Tanks die Variante mit Heilmodell ("tank"), sonst
    "raid". Allein: "solo".
    """

    cls = CLASS_FILES.get((class_token or "").upper(), "")
    if not cls:
        return None, f"Klasse „{class_token}“ kennt wowsims nicht."
    main = talents.main_tree
    if (cls, main) in NO_SIM:
        return None, f"{NO_SIM[(cls, main)]}: wowsims hat dafür nur den Gearplaner, keinen Sim."

    pool = [t for t in templates() if t.cls == cls]
    if solo:
        pool = [t for t in pool if t.variant == "solo"]
    else:
        tank_specs = {t.spec for t in pool if t.variant == "tank"}
        pool = [t for t in pool if (t.variant == "tank") == (t.spec in tank_specs) and t.variant != "solo"]
    if not pool:
        return None, "Keine Vorlage für diese Klasse."

    same = [t for t in pool if main_tree_of(cls, t.talents) == main]
    pool = same or pool
    best = min(pool, key=lambda t: (distance(cls, talents.string, t.talents), t.id))
    return best, ""
