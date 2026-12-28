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
    "SpecBalanceDruid": "Gleichgewicht", "SpecFeralCatDruid": "Wilder Kampf (Katze)",
    "SpecFeralBearDruid": "Wilder Kampf (Bär)", "SpecRestorationDruid": "Wiederherstellung",
    "SpecHunter": "Jäger", "SpecMage": "Magier", "SpecHolyPaladin": "Heilig",
    "SpecProtectionPaladin": "Schutz", "SpecRetributionPaladin": "Vergeltung",
    "SpecDpsPriest": "Schatten", "SpecHealerPriest": "Heiler", "SpecRogue": "Schurke",
    "SpecElementalShaman": "Elementar", "SpecEnhancementShaman": "Verstärkung",
    "SpecRestorationShaman": "Wiederherstellung", "SpecWarlock": "Hexenmeister",
    "SpecDpsWarrior": "Schaden", "SpecProtectionWarrior": "Schutz",
}

# Specs von wowsims, die mehrere Bäume abdecken - dort nennt der Titel den
# Schwerpunkt der Vorlage ("Jäger · Treffsicherheit").
MULTI_TREE = {"SpecHunter", "SpecMage", "SpecRogue", "SpecWarlock", "SpecHealerPriest", "SpecDpsWarrior"}

# Spec von wowsims -> Bäume, die sie abdeckt. Nur die Zuordnung steht hier;
# ob wowsims dort rechnen kann, sagen die Daten (`support`).
SPEC_TREES = {
    "SpecBalanceDruid": (0,), "SpecFeralCatDruid": (1,), "SpecFeralBearDruid": (1,), "SpecRestorationDruid": (2,),
    "SpecHunter": (0, 1, 2), "SpecMage": (0, 1, 2),
    "SpecHolyPaladin": (0,), "SpecProtectionPaladin": (1,), "SpecRetributionPaladin": (2,),
    "SpecHealerPriest": (0, 1), "SpecDpsPriest": (2,), "SpecRogue": (0, 1, 2),
    "SpecElementalShaman": (0,), "SpecEnhancementShaman": (1,), "SpecRestorationShaman": (2,),
    "SpecWarlock": (0, 1, 2), "SpecDpsWarrior": (0, 1), "SpecProtectionWarrior": (2,),
}

CLASS_LABELS = {
    "DRUID": "Druide", "HUNTER": "Jäger", "MAGE": "Magier", "PALADIN": "Paladin",
    "PRIEST": "Priester", "ROGUE": "Schurke", "SHAMAN": "Schamane", "WARLOCK": "Hexenmeister",
    "WARRIOR": "Krieger",
}


def class_label(class_token: str) -> str:
    token = (class_token or "").upper()
    return CLASS_LABELS.get(token, class_token or "?")


VARIANT_LABELS = {"raid": "Schlachtzug", "tank": "Schlachtzug (Tank)", "solo": "Allein, 60 s"}

# Deutsche Namen der Talentbäume (wie data/specs.lua in WeintCodex), in der
# Reihenfolge der Bäume von wowsims.
TREE_LABELS = {
    "druid": ["Gleichgewicht", "Wilder Kampf", "Wiederherstellung"],
    "hunter": ["Tierherrschaft", "Treffsicherheit", "Überleben"],
    "mage": ["Arkan", "Feuer", "Frost"],
    "paladin": ["Heilig", "Schutz", "Vergeltung"],
    "priest": ["Disziplin", "Heilig", "Schatten"],
    "rogue": ["Meucheln", "Kampf", "Täuschung"],
    "shaman": ["Elementar", "Verstärkung", "Wiederherstellung"],
    "warlock": ["Gebrechen", "Dämonologie", "Zerstörung"],
    "warrior": ["Waffen", "Furor", "Schutz"],
}

# 1.5.0 (Wunsch: "turret steht hier auch immer noch und man weiß nicht, was
# das bedeuten soll"): die Namen der Vorlagen sind Testnamen von wowsims.
# Gezeigt wird, was die Vorlage tatsächlich einstellt - Talentverteilung,
# Begleiter, Dämon - und nur die Zusätze, deren Bedeutung in wowsims
# nachgelesen ist (Testdateien und Rotationen, Stand cb84aeb):
#   turret     - Jäger bleibt auf Distanz, kein Nahkampf zwischen den
#                Schüssen (sim/hunter/hunter_test.go: stopWeaving; Tooltip
#                "Turret stays at range"). Gilt auch für "default" (TestHunter).
#   Hybrid     - Talente für Katze und Bär zugleich (TestFeralCat/Bear).
#   Fury2H     - Furor mit Zweihandwaffe (gear_sets fury_2h).
#   Offensive  - Schutzkrieger mit offensiveren Talenten.
#   holy_shock - Vergeltung mit Heiligem Schock (apls/holy_shock).
#   ffb        - Frostfeuerblitz (TestFFB, apls/ffb).
EXTRA_LABELS = {
    "Hybrid": "Talente für Katze und Bär", "Fury2H": "Zweihandwaffe", "Offensive": "offensive Talente",
    "holy_shock": "mit Heiligem Schock", "ffb": "Frostfeuerblitz",
}
PET_LABELS = {"Bat": "Fledermaus", "Wolf": "Wolf", "Cat": "Katze", "Boar": "Eber", "Raptor": "Raptor",
              "Owl": "Eule", "Spider": "Spinne", "Gorilla": "Gorilla", "WindSerpent": "Windnatter",
              "Scorpid": "Skorpid", "Turtle": "Schildkröte", "Bear": "Bär", "Crab": "Krebs",
              "CarrionBird": "Aasvogel", "Hyena": "Hyäne", "Tallstrider": "Weitschreiter",
              # 1.5.0: Namen der Familien wie im Forever-Client (Codex data/beasts.lua).
              "BirdOfPrey": "Raubvogel", "Crocilisk": "Krokilisk", "Fox": "Fuchs"}
DEMON_LABELS = {"Imp": "Wichtel", "Succubus": "Sukkubus", "Felhunter": "Teufelsjäger", "Voidwalker": "Leerwandler",
                "Felguard": "Teufelswache"}


def _class_options(request: dict) -> dict:
    player = request.get("player") or {}
    for value in player.values():
        if isinstance(value, dict) and isinstance(value.get("options"), dict):
            opts = value["options"]
            return opts.get("classOptions", opts) if isinstance(opts.get("classOptions", opts), dict) else {}
    return {}


def tree_summary(cls: str, string: str) -> str:
    """"Treffsicherheit 31 · Überleben 5" - nur Bäume mit Punkten."""

    names = TREE_LABELS.get(cls, [])
    parts = []
    for i, digits in enumerate(_digits(cls, string)):
        points = sum(digits)
        if points:
            parts.append(f"{names[i] if i < len(names) else f'Baum {i + 1}'} {points}")
    return " · ".join(parts) or "ohne Talente"


def extras(t: "Template") -> list[str]:
    """Was die Vorlage außer den Talenten einstellt - in Worten."""

    out = []
    opts = _class_options(t.request)
    if t.spec == "SpecHunter":
        # 1.5.0: das Tier steht nicht mehr im Namen - es kommt aus dem Spiel
        # oder aus der Auswahl daneben (core/sim/hunter.py). Im Namen sah
        # „ohne Begleiter“ aus, als rechne der Sim ohne dein Tier.
        out.append("bleibt auf Distanz")
    if opts.get("summon"):
        out.append(f"mit {DEMON_LABELS.get(opts['summon'], opts['summon'])}")
    if opts.get("sacrificedDemon"):
        out.append(f"{DEMON_LABELS.get(opts['sacrificedDemon'], opts['sacrificedDemon'])} geopfert")
    for token in [p.strip() for p in t.label.split("·")]:
        if token in EXTRA_LABELS:
            out.append(EXTRA_LABELS[token])
    return out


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
    def focus(self) -> str:
        """"Jäger · Treffsicherheit" - der Schwerpunkt, nicht die genaue Verteilung."""
        spec = SPEC_LABELS.get(self.spec, self.spec)
        main = main_tree_of(self.cls, self.talents)
        if self.spec in MULTI_TREE and main >= 0:
            return f"{spec} · {TREE_LABELS[self.cls][main]}"
        return spec

    @property
    def built_for(self) -> str:
        """Die Talentverteilung, für die wowsims die Vorlage gebaut hat."""
        return tree_summary(self.cls, self.talents)

    @property
    def title(self) -> str:
        """
        "Jäger · Treffsicherheit – bleibt auf Distanz".

        Ohne die genaue Verteilung der Vorlage (Wunsch: „Mich irritiert die
        Auswahl, wenn man sich meine Skillung anschaut“): gerechnet wird mit
        den Talenten des Spielers, die Vorlage gibt nur Drehung, Begleiter
        und Kampf vor. Ihre Verteilung steht als `built_for` im Tooltip.
        """
        more = extras(self)
        return self.focus + (f" – {', '.join(more)}" if more else "")

    @property
    def fight(self) -> str:
        """Der Kampf der Vorlage in Worten (Dauer, Ziele, Stufe, Gruppe)."""
        from core.sim import fight

        return fight.describe(fight.defaults_of(self))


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


# --------------------------------------------------
# Unterstützung je Skillung (1.9.0)
#
# Wunsch: „wenn eine Klasse noch nicht richtig unterstützt wird, dass
# dahingehend eine Info kommt. Allerdings muss das intelligent sein.“
# Nichts davon ist je Klasse von Hand eingetragen: ob es eine Vorlage gibt,
# sagt templates.json, wie weit wowsims eine Spec führt, options.json -
# beides aus dem wowsims-Stand, mit dem gerechnet wird. Holt wowsims eine
# Spec nach, verschwindet der Hinweis mit dem nächsten Import von selbst.
# --------------------------------------------------

NONE, NEAR, TEST, EARLY, FULL = "none", "near", "test", "early", "full"

# Stand der Spec bei wowsims, vom schwächsten zum stärksten.
_STATUS = ("unlaunched", "gearplanner", "alpha", "beta", "launched")


@dataclass(frozen=True)
class Support:

    level: str              # NONE, NEAR, TEST, EARLY oder FULL

    name: str               # "Wiederherstellung (Druide)"

    text: str = ""          # Hinweis für den Spieler; leer = nichts zu sagen

    @property
    def ok(self) -> bool:
        """Gibt es überhaupt einen Sim dafür?"""
        return self.level != NONE

    @property
    def notable(self) -> bool:
        """Muss der Spieler das wissen, bevor er rechnet?"""
        return self.level in (NONE, NEAR, TEST)


def _spec_status() -> dict:
    return _load("options.json").get("specs", {})


def _tree_name(cls: str, tree: int) -> str:
    label = CLASS_LABELS.get(next((k for k, v in CLASS_FILES.items() if v == cls), ""), cls)
    names = TREE_LABELS.get(cls, [])
    return f"{names[tree]} ({label})" if 0 <= tree < len(names) else label


@lru_cache(maxsize=64)
def support(cls: str, tree: int) -> Support:
    """Wie gut die Companion diesen Talentbaum rechnen kann."""

    name = _tree_name(cls, tree)
    known = [t for t in templates() if t.cls == cls and t.variant != "solo"]
    here = [t for t in known if main_tree_of(cls, t.talents) == tree]
    state = _spec_status()
    specs = [s for s, trees_ in SPEC_TREES.items() if SPEC_CLASS[s] == cls and tree in trees_]
    found = [_STATUS.index(state[s]) for s in specs if state.get(s) in _STATUS]
    status = _STATUS[max(found)] if found else ""
    version = source() or "dieser Stand"
    later = ("Sobald wowsims das kann, rechnet es auch die Companion nach einem Update – dieser Hinweis "
             "verschwindet dann von selbst.")

    if not here:
        if status in ("alpha", "beta", "launched") and known:
            return Support(NEAR, name, f"Für {name} hat wowsims {version} keine eigene Vorlage. Gerechnet wird mit "
                                       f"deinen Talenten, aber mit der Drehung einer anderen Skillung – nimm das "
                                       f"Ergebnis nur als groben Anhalt.")
        return Support(NONE, name, f"Für {name} gibt es noch keinen Sim: wowsims {version} hat dafür nur den "
                                   f"Gearplaner. {later}")
    if status in ("", "unlaunched", "gearplanner"):
        return Support(TEST, name, f"{name} ist bei wowsims {version} noch nicht fertig. Die Companion rechnet mit den "
                                   f"Testeinstellungen von wowsims – ein Anhalt, kein ausgereifter Sim. {later}")
    if status in ("alpha", "beta"):
        return Support(EARLY, name, f"wowsims {version} führt den Sim für {name} noch als frühe Fassung "
                                    f"({status.capitalize()}). Kleine Unterschiede nicht überbewerten.")
    return Support(FULL, name)


def support_of(class_token: str, ranks: dict | None) -> Support | None:
    """Für die Talente eines Charakters; None ohne Talente (unbekannt, nicht "kein Sim")."""

    cls = CLASS_FILES.get((class_token or "").upper(), "")
    if not cls or not ranks:
        return None
    main = talent_string(cls, ranks).main_tree
    return support(cls, main) if main >= 0 else None


def without_sim() -> list[str]:
    """Alle Skillungen ohne Sim - für die Anleitungen; leer, sobald wowsims alle kann."""

    return [_tree_name(cls, i) for cls, names in TREE_LABELS.items() for i in range(len(names))
            if support(cls, i).level == NONE]


def support_table() -> dict:
    """{"DRUID": ["early", "early", "none"], ...} für das Addon (docs/sim-bridge.md)."""

    return {token: [support(cls, i).level for i in range(len(TREE_LABELS[cls]))] for token, cls in CLASS_FILES.items()}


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
    if main >= 0 and not support(cls, main).ok:
        return None, support(cls, main).text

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
