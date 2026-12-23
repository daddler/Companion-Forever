"""
Deutsche Namen und Symbolnamen für die Sim-Seite (1.8.0) ->
resources/wowsims/names_de.json

Woher die Angaben kommen:

- **Namen**: aus den Datentabellen des Forever-Clients (SpellName,
  ItemSparse, SpellItemEnchantment, ItemSet), deutsche Fassung, als CSV von
  wago.tools. Nichts ist übersetzt; fehlt ein Name, fehlt er hier, und die
  Seite zeigt den englischen von wowsims.
- **Symbolnamen** ("inv_helmet_05"): aus der Datenbank von
  wowsims/forever (MIT). Die Bilder selbst sind Material von Blizzard und
  liegen nicht bei - siehe core/sim/icons.py.

    python scripts/import_client_names.py <Ordner> [--build 1.60.1.71619] [--extra nummern.txt]

<Ordner> enthält db.json und leftover_db.json (von einem laufenden wowsims,
/forever/assets/database/) und bekommt die CSV-Dateien. `--extra`: Zauber,
die nur im Kampfprotokoll vorkommen, eine Nummer je Zeile.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "resources" / "wowsims" / "names_de.json"
TABLES = ("SpellName", "ItemSparse", "SpellItemEnchantment", "ItemSet")


def table(folder: Path, name: str, build: str) -> list[dict]:
    path = folder / f"{name}.deDE.csv"
    if not path.exists():
        url = f"https://wago.tools/db2/{name}/csv?build={build}&locale=deDE"
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=180) as answer:
            path.write_bytes(answer.read())
    csv.field_size_limit(10**7)
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def spell_numbers(node, inside: bool = False) -> set[int]:
    """Alle Zahlen unter Schlüsseln, die einen Zauber oder Buff nennen."""

    found: set[int] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            low = key.lower()
            found |= spell_numbers(value, inside or (("spell" in low or "buff" in low or "aura" in low)
                                                     and "power" not in low and "damage" not in low))
    elif isinstance(node, list):
        for value in node:
            found |= spell_numbers(value, inside)
    elif inside and isinstance(node, int) and not isinstance(node, bool) and node > 100:
        found.add(node)
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--build", default="1.60.1.71619")
    parser.add_argument("--extra", type=Path)
    args = parser.parse_args()

    main_db = json.loads((args.folder / "db.json").read_text(encoding="utf-8"))
    left = json.loads((args.folder / "leftover_db.json").read_text(encoding="utf-8"))
    rows = {name: table(args.folder, name, args.build) for name in TABLES}

    spell_de = {int(r["ID"]): r["Name_lang"] for r in rows["SpellName"] if r["Name_lang"]}
    item_de = {int(r["ID"]): r["Display_lang"] for r in rows["ItemSparse"] if r["Display_lang"]}
    enchant_de = {int(r["ID"]): r["Name_lang"] for r in rows["SpellItemEnchantment"] if r["Name_lang"]}
    set_de = {int(r["ID"]): r["Name_lang"] for r in rows["ItemSet"] if r["Name_lang"]}

    spells: dict[int, list] = {}
    for s in main_db.get("spellIcons", []) + left.get("spellIcons", []):
        spells[s["id"]] = [spell_de.get(s["id"], ""), s.get("icon") or ""]
    # Zauber, die erst durch Gegenstände und Verzauberungen ins Spiel kommen ("Heilige Stärke").
    for number in spell_numbers([main_db, left]):
        if number in spell_de:
            spells.setdefault(number, [spell_de[number], ""])
    if args.extra:
        for line in args.extra.read_text().split():
            spells.setdefault(int(line), [spell_de.get(int(line), ""), ""])

    items: dict[int, list] = {}
    sets: dict[str, str] = {}
    for group in ("items", "itemIcons", "consumables"):
        for it in left.get(group, []) + main_db.get(group, []):
            entry = items.setdefault(it["id"], [item_de.get(it["id"], ""), ""])
            entry[1] = it.get("icon") or entry[1]
            if not entry[0] and it.get("name"):
                entry[2:] = [it["name"]]          # nur englisch bekannt
            if it.get("setName") and set_de.get(it.get("setId")):
                sets[it["setName"]] = set_de[it["setId"]]

    enchants = {}
    for e in left.get("enchants", []) + main_db.get("enchants", []):
        if enchant_de.get(e["effectId"]):
            enchants[e["effectId"]] = enchant_de[e["effectId"]]

    data = {
        "source": {"names": f"Forever-Client {args.build}, deutsche Fassung (über wago.tools)",
                   "icons": "Symbolnamen aus wowsims/forever (MIT)"},
        "spells": {str(k): v for k, v in sorted(spells.items()) if any(v)},
        "items": {str(k): v for k, v in sorted(items.items()) if any(v)},
        "enchants": {str(k): v for k, v in sorted(enchants.items())},
        "sets": dict(sorted(sets.items())),
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    german = sum(1 for v in data["items"].values() if v[0])
    print(f"{len(data['spells'])} Zauber, {len(data['items'])} Gegenstände ({german} mit deutschem Namen), "
          f"{len(enchants)} Verzauberungen, {len(sets)} Sets -> {OUT} ({OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
