"""
Deutsche Namen für Rezepte, ihre Ergebnisse und Materialien (1.11.0) ->
resources/professions/names_de.json

Aus den Datentabellen des Forever-Clients (SpellName, ItemSparse, deutsche
Fassung, als CSV von wago.tools) - nichts ist übersetzt. Welche Nummern
gebraucht werden, sagt der Bestand von WeintCodex. Fehlt ein Name, fehlt er
hier, und die Companion zeigt den englischen aus WeintCodex.

    python scripts/import_profession_names.py <WeintCodex-Ordner> <Ordner für CSV> [--build 1.60.1.71619]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from core.professions import load_catalog  # noqa: E402
from import_client_names import table  # noqa: E402

OUT = ROOT / "resources" / "professions" / "names_de.json"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("addon", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--build", default="1.60.1.71619")
    args = parser.parse_args()

    recipes = [r for info in load_catalog(args.addon).values() for r in info.recipes.values()]
    spells = {r.spell for r in recipes}
    items = {r.item for r in recipes if r.item} | {i for r in recipes for i, *_ in r.reagents}

    def pick(name: str, column: str, wanted: set[int]) -> dict:
        rows = table(args.folder, name, args.build)
        found = {int(r["ID"]): r[column].strip() for r in rows if int(r["ID"]) in wanted}
        return {str(k): v for k, v in sorted(found.items()) if v}

    data = {
        "source": f"Forever-Client {args.build}, deutsche Fassung (über wago.tools)",
        "spells": pick("SpellName", "Name_lang", spells),
        "items": pick("ItemSparse", "Display_lang", items),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{len(data['spells'])} von {len(spells)} Rezepten, {len(data['items'])} von {len(items)} "
          f"Gegenständen -> {OUT} ({OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
