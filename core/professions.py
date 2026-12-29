"""
Berufe aller Charaktere - gelesen aus dem Spielstand des Addons.

Seit WeintCodex 6.14.0.0 merkt sich jeder Charakter, welche Rezepte er
kennt (`WeintCodex_SavedData.professions[Name-Realm].known`, gelesen
aus dem Berufsfenster), seit 1.0.0.0 auch seine Fertigkeit je Beruf
(`skills`, `skillsAt`; Aufbau: `../Codex-Forever/modules/professions.lua`,
`PRO.RememberSkills`). Im Spiel sieht man das nur für den eingeloggten
Charakter - hier stehen alle nebeneinander, für die Frage vor dem
Einloggen: *wer kann das herstellen*, *wo steht mein Schneider*.

Die Namen der Berufe und Rezepte stehen **nicht** im Spielstand,
sondern im Bestand des installierten Addons (`data/professions*.lua`,
erzeugt, Herkunft `community`). Diese Dateien werden hier nur gelesen, nie
ausgewertet - feste Formen (`P.PROFS`-Zeilen, die Textblöcke in `P.RAW`
und seinen Ergänzungen, Korrekturen je Rezept), sonst nichts. Fehlen sie,
bleiben Rezepte Nummern; geraten wird kein Name. Deutsche Namen kommen vom
Client des Spielers, sonst aus `resources/professions/names_de.json`
(Datentabellen des Forever-Clients, erzeugt).

`unknown ≠ 0`, wie überall:

* **Fertigkeit unbekannt** (`rank is None`): der Charakter war seit
  1.0.0.0 nicht eingeloggt. Er hat den Beruf trotzdem, wenn er Rezepte
  kennt - angezeigt als "Stufe unbekannt", nie als 0.
* **Rezepte unbekannt** (`scanned is False`): das Berufsfenster war für
  diesen Beruf nie offen. Kein "0 Rezepte".

Reiner Python-Teil, ohne Qt. **Stand, nicht live**: das Spiel schreibt
die Datei beim Ausloggen.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from core.lua_reader import LuaReadError, read_variable
from core.resources import Resources


VARIABLE = "WeintCodex_SavedData"


@dataclass
class Recipe:

    spell: int

    name: str

    learn: int | None = None

    yellow: int | None = None

    green: int | None = None

    grey: int | None = None

    item: int | None = None

    # ((Gegenstand, Anzahl, englischer Name oder ""), ...)
    reagents: tuple = ()


@dataclass
class ProfessionInfo:

    key: str

    name: str

    category: int = 0

    recipes: dict = field(default_factory=dict)


# --------------------------------------------------
# Deutsche Namen
# --------------------------------------------------


@lru_cache(maxsize=1)
def _names() -> dict:

    try:
        with open(Resources.path("resources/professions/names_de.json"), encoding="utf-8") as fh:
            data = json.load(fh)

    except (OSError, ValueError):
        return {}

    return data if isinstance(data, dict) else {}


def german_spell(number) -> str:
    """"" heißt: der Client nennt keinen deutschen Namen."""

    return (_names().get("spells") or {}).get(str(number), "")


def german_item(number) -> str:

    return (_names().get("items") or {}).get(str(number), "")


@dataclass
class CharacterProfession:

    key: str

    name: str

    rank: int | None = None

    max: int | None = None

    scanned: bool = False

    known: list = field(default_factory=list)

    # Wann das Berufsfenster zuletzt ausgelesen wurde (Unixzeit, 0 = nie
    # oder unbekannt).
    scanned_at: int = 0


@dataclass
class CharacterProfessions:

    label: str

    professions: list = field(default_factory=list)

    skills_at: int = 0


@dataclass
class Professions:

    known: bool = False

    characters: list = field(default_factory=list)

    catalog: dict = field(default_factory=dict)

    error: str = ""

    # Rezeptname so, wie ihn der Client des Spielers nennt (deutsch im
    # deutschen Spiel), aus `professions[Charakter].names` des Addons ab
    # 1.0.3.5. Der Bestand kennt nur die englischen Namen.
    local_names: dict = field(default_factory=dict)

    # --------------------------------------------------

    def recipe_name(self, spell: int) -> str:

        local = self.local_names.get(spell)

        if local:
            return local

        return german_spell(spell) or self.english_name(spell)

    def recipe(self, spell: int) -> Recipe | None:

        for info in self.catalog.values():

            recipe = info.recipes.get(spell)

            if recipe is not None:
                return recipe

        return None

    def english_name(self, spell: int) -> str:

        recipe = self.recipe(spell)

        return recipe.name if recipe is not None else ""

    def who_can(self, query: str, limit: int = 80) -> list[tuple[str, str, list]]:
        """
        Rezepte, deren Name `query` enthält (oder deren Nummer `query`
        ist): (Rezeptname, Berufsname, [Charaktere]).

        Ohne Bestand des Addons gibt es keine Namen - dann trifft nur
        die Nummer.
        """

        query = (query or "").strip().lower()

        if not query:
            return []

        found: dict[int, list] = {}

        prof_of: dict[int, str] = {}

        for character in self.characters:

            for prof in character.professions:

                for spell in prof.known:

                    name = self.recipe_name(spell)

                    hit = (
                        query == str(spell)
                        if query.isdigit()
                        else query in name.lower() or query in self.english_name(spell).lower()
                    )

                    if hit:
                        found.setdefault(spell, []).append(character.label)
                        prof_of[spell] = prof.name

        rows = [
            (self.recipe_name(spell) or f"Rezept {spell}", prof_of[spell], sorted(chars))
            for spell, chars in found.items()
        ]

        rows.sort(key=lambda r: r[0].lower())

        return rows[:limit]


# --------------------------------------------------
# Bestand des Addons (Namen)
# --------------------------------------------------


_PROF_LINE = re.compile(
    r'\{\s*key\s*=\s*"([^"]+)"[^}]*?cat\s*=\s*(\d+)[^}]*?name\s*=\s*"([^"]+)"\s*\}'
)

_RAW_BLOCK = re.compile(r'\["([^"]+)"\]\s*=\s*\[\[(.*?)\]\]', re.S)

#
# Was `PRO.Recipes` im Addon nacheinander anwendet - dieselbe Reihenfolge,
# sonst stünde in der Tabelle eine andere Lernstufe als im Spiel. Die
# Rezeptblöcke der Ergänzungen (SU_RAW, NF_ADD, OFA_ADD) liest
# `_RAW_BLOCK` mit; ohne sie fehlten gelernte Rezepte ganz.
#

DATA_FILES = ("professions.lua", "professions_su.lua", "professions_nf.lua", "professions_ofa.lua")

_LEVELS = re.compile(r'\[(\d+)\] = "(\S+) (\d+) (\d+) (\d+)"')

_NF_LINE = re.compile(r"\[(\d+)\] = \{([^{}]*)\}")

_REAGENT_LINE = re.compile(r'\[(\d+)\] = "((?:\d+:\d+,?)+)"')


def _table(text: str, name: str) -> str:
    """Der Rumpf von `NAME = { … }`, geschlossen am Zeilenanfang."""

    found = re.search(rf"^{re.escape(name)} = \{{\n(.*?)^\}}", text, re.S | re.M)

    return found.group(1) if found else ""


def _reagents(text: str, names: dict) -> tuple:

    return tuple((int(i), int(n), names.get(i, "")) for i, n in re.findall(r"(\d+):(\d+)", text))


def _item_names(text: str) -> dict:
    """`P.NAMES`: englische Namen der Gegenstände, Nummer als Text."""

    return {
        number: name.replace('\\"', '"')
        for number, name in re.findall(
            r'^\s*\[(\d+)\] = "((?:[^"\\]|\\.)*)"', _table(text, "P.NAMES"), re.M
        )
        # Platzhalter im Bestand sind keine Namen.
        if not name.startswith(("unnamed", "Item #"))
    }


def _apply_fixes(catalog: dict, text: str, names: dict) -> None:

    recipes = {spell: r for info in catalog.values() for spell, r in info.recipes.items()}

    def levels(name: str, unknown_counts: bool):

        for spell, learn, yellow, green, grey in _LEVELS.findall(_table(text, name)):

            recipe = recipes.get(int(spell))

            if recipe is None:
                continue

            if learn.isdigit():
                recipe.learn = int(learn)

            elif unknown_counts:
                recipe.learn = None

            recipe.yellow, recipe.green, recipe.grey = int(yellow), int(green), int(grey)

    levels("P.SU_THRESH", True)

    for spell, body in _NF_LINE.findall(_table(text, "P.NF_FIX")):

        recipe = recipes.get(int(spell))

        values = dict(re.findall(r"\b(lf|l) = (\d+)", body))

        if recipe is None:
            continue

        if recipe.learn is None and "l" in values:
            recipe.learn = int(values["l"])

        if "lf" in values:
            recipe.learn = int(values["lf"])

    levels("P.OFA_FIX", False)

    for name in ("P.OFA_REAG", "PRO.REAG_FIX"):

        for spell, reagents in _REAGENT_LINE.findall(_table(text, name)):

            if int(spell) in recipes:
                recipes[int(spell)].reagents = _reagents(reagents, names)


def parse_catalog(text: str) -> dict:
    """
    Aus `data/professions.lua` des Addons. Rein, ohne Dateizugriff.

    Eine Rezeptzeile: `Zauber Gegenstand Lernen ...|Reagenzien|Name`.
    """

    catalog: dict[str, ProfessionInfo] = {}

    for key, cat, name in _PROF_LINE.findall(text or ""):
        catalog[key] = ProfessionInfo(key, name, int(cat))

    names = _item_names(text or "")

    for key, body in _RAW_BLOCK.findall(text or ""):

        info = catalog.get(key)

        if info is None:
            continue

        for line in body.splitlines():

            head, _, rest = line.partition("|")

            reagents, _, name = rest.partition("|")

            parts = head.split()

            if len(parts) < 3 or not parts[0].isdigit() or not name.strip():
                continue

            # Dasselbe Rezept aus zwei Beständen: der erste gilt.
            if int(parts[0]) in info.recipes:
                continue

            number = [int(p) if p.isdigit() else None for p in parts[:6]]

            number += [None] * (6 - len(number))

            info.recipes[number[0]] = Recipe(
                number[0],
                name.strip(),
                learn=number[2],
                yellow=number[3],
                green=number[4],
                grey=number[5],
                item=number[1],
                reagents=_reagents(reagents, names),
            )

    _apply_fixes(catalog, text or "", names)

    return catalog


def load_catalog(addon_path) -> dict:

    if not addon_path:
        return {}

    texts = []

    for name in (*(f"data/{f}" for f in DATA_FILES), "modules/professions.lua"):

        try:
            texts.append((Path(addon_path) / name).read_text(encoding="utf-8", errors="replace"))

        except OSError:

            if not texts:
                return {}

    return parse_catalog("\n".join(texts))


# --------------------------------------------------
# Spielstand
# --------------------------------------------------


def _int(value):

    return int(value) if isinstance(value, (int, float)) else None


def parse_professions(saved: dict, catalog: dict | None = None) -> Professions:
    """
    Aus dem gelesenen `WeintCodex_SavedData`. Rein, ohne Dateizugriff.
    """

    catalog = catalog or {}

    if not isinstance(saved, dict) or not isinstance(saved.get("professions"), dict):
        return Professions(catalog=catalog)

    #
    # Rezeptnummer -> Beruf, damit bekannte Rezepte ihrem Beruf
    # zufallen, auch wenn die Fertigkeit unbekannt ist.
    #

    owner = {
        spell: info.key
        for info in catalog.values()
        for spell in info.recipes
    }

    characters = []

    local_names: dict[int, str] = {}

    for label, data in saved["professions"].items():

        if not isinstance(label, str) or not isinstance(data, dict):
            continue

        known = data.get("known") if isinstance(data.get("known"), dict) else {}

        scanned = data.get("scanned") if isinstance(data.get("scanned"), dict) else {}

        skills = data.get("skills") if isinstance(data.get("skills"), dict) else {}

        names = data.get("names") if isinstance(data.get("names"), dict) else {}

        for spell, text in names.items():

            if isinstance(spell, int) and isinstance(text, str) and text.strip():
                local_names[spell] = text.strip()

        by_key: dict[str, CharacterProfession] = {}

        def entry(key: str) -> CharacterProfession:

            if key not in by_key:

                info = catalog.get(key)

                by_key[key] = CharacterProfession(key, info.name if info else key)

            return by_key[key]

        for key, skill in skills.items():

            if isinstance(key, str) and isinstance(skill, dict):

                prof = entry(key)

                prof.rank = _int(skill.get("rank"))

                prof.max = _int(skill.get("max"))

        for key, when in scanned.items():

            if isinstance(key, str):

                prof = entry(key)

                prof.scanned = True

                prof.scanned_at = _int(when) or 0

        for spell, flag in known.items():

            if isinstance(spell, int) and flag is True and spell in owner:
                entry(owner[spell]).known.append(spell)

        if not by_key:
            continue

        def order(prof: CharacterProfession):

            info = catalog.get(prof.key)

            return (info.category if info else 9, prof.name.lower())

        characters.append(CharacterProfessions(
            label=label,
            professions=sorted(by_key.values(), key=order),
            skills_at=_int(data.get("skillsAt")) or 0,
        ))

    characters = dedupe(characters)

    characters.sort(key=lambda c: c.label.lower())

    return Professions(known=True, characters=characters, catalog=catalog, local_names=local_names)


def _split_label(label: str) -> tuple[str, str]:

    name, sep, realm = label.partition("-")

    return (name, realm) if sep else (label, "")


def _merge_into(into: CharacterProfessions, other: CharacterProfessions) -> None:

    newer = other.skills_at > into.skills_at

    by_key = {prof.key: prof for prof in into.professions}

    for prof in other.professions:

        mine = by_key.get(prof.key)

        if mine is None:
            into.professions.append(prof)
            by_key[prof.key] = prof
            continue

        if (newer and prof.rank is not None) or mine.rank is None:
            mine.rank, mine.max = prof.rank, prof.max

        mine.scanned = mine.scanned or prof.scanned

        mine.scanned_at = max(mine.scanned_at, prof.scanned_at)

        mine.known = sorted(set(mine.known) | set(prof.known))

    into.skills_at = max(into.skills_at, other.skills_at)


def dedupe(characters: list) -> list:
    """
    Derselbe Charakter unter zwei Schlüsseln zählt einmal.

    Rückmeldung (1.0.9): seit der Änderung am Client stand „Shooty-“
    (Anmeldung ohne Realm) neben „Shooty-Realm“. Dieselben Regeln wie
    `inventory.dedupe` und `PRO.Dedupe` im Addon: gleicher Name, Realm
    gleich nach `realm_key` - oder leer bei genau einem echten Realm.
    Zusammengelegt wird in den Eintrag mit Realm; Rezepte vereint, die
    Stufe vom jüngeren Stand. Verschiedene Realms bleiben getrennt.
    """

    from core.inventory import realm_key

    by_name: dict = {}

    for character in characters:
        by_name.setdefault(_split_label(character.label)[0], []).append(character)

    drop = set()

    for group in by_name.values():

        if len(group) < 2:
            continue

        real: dict = {}

        blank = []

        for character in group:

            key = realm_key(_split_label(character.label)[1])

            if key:
                real.setdefault(key, []).append(character)
            else:
                blank.append(character)

        groups = list(real.values())

        if blank and len(groups) == 1:
            groups[0].extend(blank)

        elif len(blank) > 1:
            groups.append(blank)

        for same in groups:

            if len(same) < 2:
                continue

            same.sort(
                key=lambda c: (bool(realm_key(_split_label(c.label)[1])), c.skills_at),
                reverse=True,
            )

            for other in same[1:]:
                _merge_into(same[0], other)
                drop.add(id(other))

    return [c for c in characters if id(c) not in drop]


def merge(results) -> Professions:
    """Mehrere Konten: derselbe Charakter zählt einmal, der jüngere gewinnt."""

    known = False

    catalog: dict = {}

    by_label: dict[str, CharacterProfessions] = {}

    errors = []

    local_names: dict = {}

    for result in results:

        local_names.update(getattr(result, "local_names", {}) or {})

        known = known or result.known

        catalog = catalog or result.catalog

        if result.error:
            errors.append(result.error)

        for character in result.characters:

            existing = by_label.get(character.label)

            if existing is None or character.skills_at > existing.skills_at:
                by_label[character.label] = character

    return Professions(
        known=known,
        characters=sorted(dedupe(list(by_label.values())), key=lambda c: c.label.lower()),
        catalog=catalog,
        error="; ".join(errors),
        local_names=local_names,
    )


def read_file(path: Path, catalog: dict) -> Professions:

    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")

    except OSError as exc:
        return Professions(catalog=catalog, error=f"{path}: {exc}")

    try:
        saved = read_variable(text, VARIABLE)

    except (LuaReadError, RecursionError, IndexError) as exc:
        return Professions(catalog=catalog, error=f"{Path(path).name}: nicht lesbar ({exc})")

    return parse_professions(saved, catalog)


def load(wow_path, addon_path=None) -> Professions:
    """Liest Dateien - aus einem Thread, nie aus `refresh()`."""

    from core.backup import saved_variable_files

    catalog = load_catalog(addon_path)

    return merge(
        [read_file(path, catalog) for path in saved_variable_files(wow_path)]
        or [Professions(catalog=catalog)]
    )
