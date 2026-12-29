"""
Berufe als Tabelle (1.11.0): eine CSV-Datei, die Excel und LibreOffice
direkt öffnen.

Semikolon und UTF-8 mit Kennung (BOM), weil das deutsche Excel genau das
mit einem Doppelklick richtig öffnet: mit Komma landete alles in einer
Spalte, ohne Kennung würden aus Umlauten Zeichensalat.

Eine Zeile je gelerntem Rezept. Ein Beruf ohne Rezepte (Kräuterkunde, oder
das Berufsfenster war nie offen) bekommt trotzdem eine Zeile, und der Grund
steht unter "Hinweis" - eine leere Zelle heißt immer "unbekannt", nie 0.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime
from pathlib import Path

from core.professions import CharacterProfessions, Professions, _split_label, german_item

HEADER = (
    "Charakter", "Realm", "Beruf", "Fertigkeit", "Maximum",
    "Rezept", "Rezept (englisch)", "Lernbar ab", "Gelb ab", "Grün ab", "Grau ab",
    "Materialien", "Zauber-ID", "Gegenstands-ID", "Stand", "Hinweis",
)

NOTE_RANK = "Fertigkeit unbekannt – einmal mit WeintCodex einloggen"

NOTE_CLOSED = "Rezepte unbekannt – Berufsfenster im Spiel einmal öffnen"

NOTE_NONE = "Keine Rezepte"


def _cell(value) -> str:

    return "" if value is None else str(value)


def _day(stamp: int) -> str:

    return datetime.fromtimestamp(stamp).strftime("%d.%m.%Y") if stamp else ""


def materials(recipe) -> str:

    return ", ".join(
        f"{count}× {german_item(item) or english or f'Gegenstand {item}'}"
        for item, count, english in recipe.reagents
    )


def rows(data: Professions, characters: list[CharacterProfessions]) -> list[tuple]:

    out = []

    for character in characters:

        name, realm = _split_label(character.label)

        for prof in character.professions:

            head = (name, realm, prof.name, _cell(prof.rank), _cell(prof.max))

            stand = _day(prof.scanned_at or character.skills_at)

            notes = [NOTE_RANK] if prof.rank is None else []

            if not prof.known:

                #
                # Sammelberufe haben kein Rezeptfenster, das man öffnen
                # könnte - die Aufforderung wäre dort falsch.
                #

                info = data.catalog.get(prof.key)

                has_recipes = info is None or bool(info.recipes)

                notes.append(NOTE_CLOSED if has_recipes and not prof.scanned else NOTE_NONE)

                out.append((*head, *[""] * 9, stand, "; ".join(notes)))

                continue

            for spell in sorted(prof.known, key=lambda s: data.recipe_name(s).lower()):

                recipe = data.recipe(spell)

                english = recipe.name if recipe else ""

                if re.fullmatch(r"Rezept \d+", english):
                    english = ""

                out.append((
                    *head,
                    data.recipe_name(spell) or f"Rezept {spell}",
                    english,
                    *(_cell(getattr(recipe, field, None)) for field in ("learn", "yellow", "green", "grey")),
                    materials(recipe) if recipe else "",
                    str(spell),
                    _cell(recipe.item if recipe else None),
                    stand,
                    "; ".join(notes),
                ))

    return out


def to_csv(lines: list[tuple]) -> bytes:

    text = io.StringIO()

    writer = csv.writer(text, delimiter=";", lineterminator="\r\n")

    writer.writerow(HEADER)

    writer.writerows(lines)

    return text.getvalue().encode("utf-8-sig")


def file_name(characters: list[CharacterProfessions], today: datetime | None = None) -> str:

    who = _split_label(characters[0].label)[0] if len(characters) == 1 else "alle Charaktere"

    who = re.sub(r'[\\/:*?"<>|]', "", who).strip() or "Charakter"

    return f"Berufe {who} {(today or datetime.now()):%Y-%m-%d}.csv"


def save(path, data: Professions, characters: list[CharacterProfessions]) -> tuple[int, str]:
    """(Zahl der Zeilen, "") oder (0, Grund). Wirft nicht."""

    lines = rows(data, characters)

    try:
        Path(path).write_bytes(to_csv(lines))

    except PermissionError:
        return 0, (
            "Die Datei lässt sich nicht schreiben. Ist sie noch in Excel geöffnet? "
            "Dann dort schließen und noch einmal speichern."
        )

    except OSError as exc:
        return 0, f"Die Datei lässt sich nicht schreiben ({exc.strerror or exc})."

    return len(lines), ""
