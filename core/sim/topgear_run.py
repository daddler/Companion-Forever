"""
Ausrüstung aus Taschen und Bank vergleichen (1.12.0) - der Ablauf.

Gleicher Weg wie `EnchantRun`: wowsims holen, Server, Datenbank, Anfrage;
gerechnet wird in core/sim/topgear.py. Das Ergebnis bleibt in der
Companion, je Charakter das letzte (sim_topgear.json). Ans Addon geht
nichts.
"""

from __future__ import annotations

import time
from pathlib import Path

from core.paths import Paths
from core.sim import build as sim_build
from core.sim import enchant_run, enchants, topgear
from core.sim import fight as sim_fight
from core.sim.service import SimRun


def path_next_to(store_path=None) -> Path:
    if store_path is not None:
        return Path(store_path).with_name("sim_topgear.json")
    return Paths.base() / "sim_topgear.json"


def load(path: Path | None = None) -> dict:
    data = enchant_run.read(path or path_next_to())
    return {k: v for k, v in data.items() if isinstance(v, dict) and isinstance(v.get("groups"), dict)
            and isinstance(v.get("best"), list)}


class TopGearRun(SimRun):

    def __init__(self, *args, chosen=(), carry: bool = True, metric: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self.chosen = list(chosen)
        self.carry = carry
        self.metric = metric
        self._gear_path = path_next_to(self._store_path)

    def _bulk(self, server, request):
        return server.bulk_sim(request, on_progress=self._progress, cancelled=self._cancel.is_set)

    def _run(self) -> dict:
        self._check_request()
        template = self.pick_template()
        with self._open_server() as server:
            main, leftover = self._load_database(server)
            db = sim_build.ItemDatabase.from_json(main, leftover)
            built = sim_build.build(self.request, template, db, self.iterations, fight=self.fight, pet=self.pet)
            plan = topgear.plan(built, self.request, db, self.chosen, self.metric, self.carry)
            alone = topgear.singles(plan)
            if not alone:
                raise enchants.NothingToMeasure(" ".join(plan.warnings)
                                                or "Aus dieser Auswahl entsteht nichts, was du nicht schon trägst.")
            self._status(f"Rechne {len(alone)} {'Änderung' if len(alone) == 1 else 'Änderungen'} einzeln …")
            base, single = topgear.read(self._bulk(server, topgear.request(plan, alone)), alone, plan.metric)
            if not base:
                raise enchants.NothingToMeasure("wowsims hat keine Vergleichswerte geliefert.")

            options, possible, dropped = {g: list(o) for g, o in plan.options.items()}, plan.total, 0
            best, measured = single, len(alone)
            if len(plan.options) > 1:
                dropped = topgear.reduce(plan, single, topgear.LIMITS[plan.metric])
                together = topgear.loadouts(plan)
                self._status(f"Rechne {len(together):,} Zusammenstellungen …".replace(",", "."))
                _base, best = topgear.read(self._bulk(server, topgear.request(plan, together, topgear.ASKED)), together,
                                           plan.metric)
                measured = len(together)

        rec = topgear.summarize(plan, options, base, single, best, measured, dropped, possible)
        rec.update({
            "at": int(time.time()),
            "title": template.title,
            "fightText": sim_fight.describe(built.fight or sim_fight.defaults_of(template)),
            "gear": dict(self.request.gear or {}),
            "chosen": [p.text for p in self.chosen],
            "tank": bool(template.tank or template.variant == "tank"),
            "warnings": [*built.warnings, *plan.warnings],
        })
        data = load(self._gear_path)
        data[self.request.key] = rec
        enchant_run.save(data, self._gear_path)
        return rec
