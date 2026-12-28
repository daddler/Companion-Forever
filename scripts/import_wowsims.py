"""
Erzeugt die Sim-Daten der Companion aus einem Stand von wowsims/forever.

Aufruf (Einzelheiten in scripts/wowsims/README.md):

    python scripts/import_wowsims.py --wowsims <kopie> --templates <ordner>

Schreibt:

* resources/wowsims/templates.json - je Spec und Build die Anfrage ohne
  Ausrüstung (aus den Testkonfigurationen von wowsims, siehe README)
* resources/wowsims/talents.json   - definitionId je Talent je Baum, in
  der Reihenfolge der Proto-Felder (geprüft gegen talent_spell_id)
* resources/wowsims/options.json   - 1.9.0: welche Buffs und Debuffs wowsims kennt
  (Feld, Zauber, Kategorie) und wie weit es jede Spec unterstützt
* resources/wowsims/LICENSE        - die MIT-Lizenz von wowsims
* core/sim/pb/*_pb2.py             - Protobuf-Klassen (relative Importe)

Liest nur, schreibt nie in die wowsims-Kopie.
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "resources" / "wowsims"
PB = ROOT / "core" / "sim" / "pb"

CLASSES = ["druid", "hunter", "mage", "paladin", "priest", "rogue", "shaman", "warlock", "warrior"]

# Was wowsims selbst ohne eigene Angabe nimmt (ui/sim/player/player.ts,
# getDefaultEpRatios): Heiler nur HPS, Tanks TPS und DTPS zu gleichen
# Teilen, sonst nur DPS. Reihenfolge: dps, hps, tps, dtps, tmi, p_death.
DEFAULT_DPS = [1, 0, 0, 0, 0, 0]
DEFAULT_HEALER = [0, 1, 0, 0, 0, 0]
DEFAULT_TANK = [0, 0, 1, 1, 0, 0]

LABELS = {"default": "Standard", "Default": "Standard"}


def generate_pb(wowsims: Path) -> str:
    """Erzeugt die Protobuf-Klassen; gibt die Fassung der Erzeugung zurück."""

    try:
        from grpc_tools import protoc  # noqa: F401
    except ImportError:
        sys.exit("grpcio-tools fehlt: pip install grpcio-tools")

    with tempfile.TemporaryDirectory() as tmp:
        protos = sorted(str(p) for p in (wowsims / "proto").glob("*.proto"))
        cmd = [sys.executable, "-m", "grpc_tools.protoc", f"-I={wowsims / 'proto'}", f"--python_out={tmp}", *protos]
        subprocess.run(cmd, check=True)

        if PB.exists():
            shutil.rmtree(PB)
        PB.mkdir(parents=True)

        version = ""
        for src in sorted(Path(tmp).glob("*_pb2.py")):
            text = src.read_text(encoding="utf-8")
            # "import common_pb2 as common__pb2" -> relativ im Paket
            text = re.sub(r"^import (\w+_pb2) as ", r"from . import \1 as ", text, flags=re.M)
            found = re.search(r"ValidateProtobufRuntimeVersion\(\s*_runtime_version\.Domain\.PUBLIC,\s*(\d+),\s*(\d+),\s*(\d+)", text)
            if found:
                version = ".".join(found.groups())
            (PB / src.name).write_text(text, encoding="utf-8")

        (PB / "__init__.py").write_text(
            '"""Erzeugt von scripts/import_wowsims.py aus wowsims/forever (MIT). Nicht von Hand ändern."""\n',
            encoding="utf-8",
        )

    return version


def talents(wowsims: Path) -> dict:
    sys.path.insert(0, str(ROOT))
    common = importlib.import_module("core.sim.pb.common_pb2")

    out = {}
    for cls in CLASSES:
        mod = importlib.import_module(f"core.sim.pb.{cls}_pb2")
        msg = getattr(mod, cls.capitalize() + "Talents")
        fields = sorted(msg.DESCRIPTOR.fields, key=lambda f: f.number)
        proto_spells = [f.GetOptions().Extensions[common.talent_spell_id] for f in fields]

        trees = json.loads((wowsims / "ui" / "sim" / "talents" / "trees" / f"{cls}.json").read_text(encoding="utf-8"))
        flat = [t for tree in trees for t in tree["talents"]]
        if [t["spellId"] for t in flat] != proto_spells:
            sys.exit(f"{cls}: Reihenfolge der Talente weicht von den Proto-Feldern ab - Zuordnung prüfen")

        out[cls] = [
            {
                "name": tree["name"],
                "talents": [[t["definitionId"], t["maxPoints"]] for t in tree["talents"]],
                # 1.5.0: Lage im Baum für die Talentansicht, parallel zu
                # "talents": [Reihe, Spalte, Index der Voraussetzung oder -1,
                # Zauber, englischer Name]. Deutsch nennt nur das Spiel.
                "layout": [_layout(tree["talents"], t) for t in tree["talents"]],
            }
            for tree in trees
        ]
    return out


def _layout(talents: list, t: dict) -> list:
    loc = t["location"]
    pre = t.get("prereqLocation")
    index = -1
    if pre:
        hits = [i for i, o in enumerate(talents)
                if o["location"]["rowIdx"] == pre["rowIdx"] and o["location"]["colIdx"] == pre["colIdx"]]
        if len(hits) != 1:
            sys.exit(f"{t['fancyName']}: Voraussetzung nicht eindeutig im Baum")
        index = hits[0]
    return [loc["rowIdx"], loc["colIdx"], index, t["spellId"], t["fancyName"]]


def ratios(wowsims: Path) -> dict:
    """EP-Verhältnisse je Spec, soweit wowsims sie als Zahlen angibt."""

    found = {}
    for spec_ts in (wowsims / "ui" / "specs").glob("*/*/spec.ts"):
        text = spec_ts.read_text(encoding="utf-8")
        spec = re.search(r"spec:\s*Spec\.(Spec\w+)", text)
        expr = re.search(r"epRatios:\s*(\[[^\]]*\]|\w+)", text)
        if not (spec and expr):
            continue
        value = expr.group(1).strip()
        numbers = None
        literal = re.fullmatch(r"\[([-\d.,\s]+)\]", value)
        if literal:
            numbers = [float(x) for x in literal.group(1).split(",") if x.strip()]
        elif re.fullmatch(r"\w+", value):
            for ts in spec_ts.parent.glob("*.ts"):
                m = re.search(rf"export const {value}\s*=\s*\[([-\d.,\s]+)\]", ts.read_text(encoding="utf-8"))
                if m:
                    numbers = [float(x) for x in m.group(1).split(",") if x.strip()]
        if numbers and len(numbers) == 6:
            found[spec.group(1)] = numbers
        else:
            # Z. B. Katze: nur ein Faktor auf DPS - an der Reihenfolge der
            # Gegenstände ändert er nichts.
            print(f"  {spec.group(1)}: epRatios '{value}' nicht als Zahlen - Standard")
    return found


def support(wowsims: Path) -> dict:
    """
    Wie weit wowsims jede Spec unterstützt (`LaunchStatus`): "gearplanner"
    heißt dort "keine Simulation". Die Companion leitet daraus ihre
    Hinweise ab - holt wowsims eine Spec nach, verschwindet der Hinweis
    mit dem nächsten Import von selbst.
    """

    found = {}
    for path in sorted((wowsims / "ui" / "sim" / "player" / "specs").glob("*.ts")):
        text = path.read_text(encoding="utf-8")
        for block in re.split(r"^export class ", text, flags=re.M)[1:]:
            spec = re.search(r"static specID = Spec\.(Spec\w+)", block)
            status = re.search(r"status:\s*LaunchStatus\.(\w+)", block)
            if spec and status:
                found[spec.group(1)] = status.group(1).lower()
    if len(found) < 10:
        sys.exit("Stand der Specs (LaunchStatus) nicht gelesen - Aufbau von wowsims prüfen")
    return found


def camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(part.capitalize() for part in rest)


def buffs(wowsims: Path) -> list:
    """Jedes Buff-Feld von wowsims mit seinen Zaubern (tools/database/buffmanifest/buffs.go)."""

    text = (wowsims / "tools" / "database" / "buffmanifest" / "buffs.go").read_text(encoding="utf-8")
    scopes = {"Raid": "raid", "Party": "party", "Individual": "player", "Debuffs": "debuff"}
    pieces = re.split(r"^var (\w+) = \[\]BuffSpec\{", text, flags=re.M)
    out = []
    for name, body in zip(pieces[1::2], pieces[2::2]):
        for block in re.split(r"\n\t\{\n", body)[1:]:
            def value(key):
                hit = re.search(rf'^\t\t{key}:\s*"?([^",\n]+)', block, re.M)
                return hit.group(1) if hit else None

            field, kind = value("Field"), value("Kind")
            if name not in scopes or not field or kind == "KindFlag":
                continue
            # Zuerst, was der Spieler wirkt oder im Tooltip sieht, dann die Aura.
            spells = [int(value(k)) for k in ("TooltipID", "CastID", "SpellID") if value(k)]
            out.append({"key": f"{scopes[name]}.{camel(field)}", "spells": list(dict.fromkeys(spells)),
                        "category": value("Category") or "", "label": value("Label") or ""})
    if len(out) < 60:
        sys.exit(f"Nur {len(out)} Buffs gelesen - Aufbau von buffs.go prüfen")
    return out


def templates(folder: Path, spec_ratios: dict) -> list:
    out = []
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        meta, request = data["meta"], data["request"]
        request.get("player", {}).pop("equipment", None)
        tank = bool(meta.get("isTank"))
        healer = bool(meta.get("healer"))
        spec = meta["spec"]
        ratio = spec_ratios.get(spec) or (DEFAULT_HEALER if healer else DEFAULT_TANK if tank else DEFAULT_DPS)
        rotation = LABELS.get(meta.get("rotation", ""), meta.get("rotation", ""))
        talents_label = LABELS.get(meta.get("talentsLabel", ""), meta.get("talentsLabel", ""))
        out.append({
            "id": path.stem,
            "spec": spec,
            "label": rotation if talents_label in ("", "Standard") else f"{rotation} · {talents_label}",
            "variant": meta["variant"],
            "tank": tank,
            "healer": healer,
            "talents": meta.get("talents", ""),
            "ratios": ratio,
            "request": request,
        })
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--wowsims", required=True, type=Path)
    parser.add_argument("--templates", required=True, type=Path)
    args = parser.parse_args()

    commit = subprocess.run(["git", "-C", str(args.wowsims), "describe", "--tags", "--always"],
                            capture_output=True, text=True).stdout.strip()

    version = generate_pb(args.wowsims)
    print(f"Protobuf-Klassen erzeugt (verlangen protobuf >= {version})")

    OUT.mkdir(parents=True, exist_ok=True)
    tal = talents(args.wowsims)
    tpl = templates(args.templates, ratios(args.wowsims))

    (OUT / "talents.json").write_text(json.dumps({"source": commit, "classes": tal}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (OUT / "templates.json").write_text(json.dumps({"source": commit, "templates": tpl}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    state, listed = support(args.wowsims), buffs(args.wowsims)
    (OUT / "options.json").write_text(json.dumps({"source": commit, "specs": state, "buffs": listed},
                                                 ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    shutil.copy(args.wowsims / "LICENSE", OUT / "LICENSE")

    specs = sorted({t["spec"] for t in tpl})
    print(f"{len(tpl)} Vorlagen, {len(specs)} Specs, Stand {commit}: {', '.join(specs)}")
    print(f"{len(listed)} Buffs; Stand der Specs: " + ", ".join(f"{k[4:]}={v}" for k, v in state.items()))
    for spec in sorted(set(state) - set(specs)):
        if state[spec] not in ("gearplanner", "unlaunched"):
            print(f"  ACHTUNG {spec}: wowsims kann sie jetzt ({state[spec]}), es fehlt aber eine Vorlage - "
                  "scripts/wowsims/run_templates.sh um diese Spec ergänzen")


if __name__ == "__main__":
    main()
