"""
Verzauberungen messen (1.9.0) - der Ablauf, neben dem Sim selbst.

Gleicher Weg wie `SimRun` (wowsims holen, Server, Datenbank, Anfrage),
gerechnet wird aber nur der Bulk-Sim aus core/sim/enchants.py. Das
Ergebnis bleibt in der Companion: je Charakter das letzte, in
sim_enchants.json neben den anderen Sim-Dateien. Ans Addon geht nichts.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from core.paths import Paths
from core.sim import build as sim_build
from core.sim import enchants
from core.sim import fight as sim_fight
from core.sim.service import SimRun


def path_next_to(store_path=None) -> Path:
    if store_path is not None:
        return Path(store_path).with_name("sim_enchants.json")
    return Paths.base() / "sim_enchants.json"


def read(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load(path: Path | None = None) -> dict:
    return {k: v for k, v in read(path or path_next_to()).items()
            if isinstance(v, dict) and isinstance(v.get("slots"), dict)}


def save(data: dict, path: Path | None = None) -> None:
    path = Path(path or path_next_to())
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


class EnchantRun(SimRun):

    def __init__(self, *args, metric: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self.metric = metric
        self._enchants_path = path_next_to(self._store_path)

    def _run(self) -> dict:
        self._check_request()
        template = self.pick_template()
        with self._open_server() as server:
            main, leftover = self._load_database(server)
            db = sim_build.ItemDatabase.from_json(main, leftover)
            built = sim_build.build(self.request, template, db, self.iterations, fight=self.fight, pet=self.pet)
            plan = enchants.plan(built, self.request, db, self.metric)
            if not plan.keys:
                raise enchants.NothingToMeasure("Für die angelegte Ausrüstung kennt wowsims keine Verzauberungen.")
            self._status(f"Miss {len(plan.keys)} Verzauberungen – das dauert meist eine halbe bis drei Minuten …")
            answer = server.bulk_sim(plan.request, on_progress=self._progress, cancelled=self._cancel.is_set)
        rec = enchants.summarize(answer, plan)
        if not rec["base"]:
            raise enchants.NothingToMeasure("wowsims hat keine Vergleichswerte geliefert.")
        fight = built.fight or sim_fight.defaults_of(template)
        rec.update({
            "at": int(time.time()),
            "title": template.title,
            "fightText": sim_fight.describe(fight),
            "gear": dict(self.request.gear or {}),
            "tank": bool(template.tank or template.variant == "tank"),
            "warnings": list(built.warnings),
        })
        data = load(self._enchants_path)
        data[self.request.key] = rec
        save(data, self._enchants_path)
        return rec


def changed_slots(rec: dict, request) -> list[str]:
    """Plätze, an denen heute etwas anderes angelegt ist als beim Messen."""

    now, then = dict(getattr(request, "gear", None) or {}), rec.get("gear") or {}
    return [s for s in enchants.SLOT_ORDER if now.get(s, "") != then.get(s, "")]
