"""
Der Ablauf eines Sims - ohne Qt, damit er sich prüfen lässt.

    wowsims laden (einmal) -> Server starten -> Datenbank vom Server holen
    -> Anfrage bauen -> Statgewichte rechnen -> verdichten -> merken
    -> data/companion_sim.lua schreiben -> Server beenden

Läuft in einem Thread der Seite (gui/pages/sim.py); Rückmeldungen über
die übergebenen Funktionen. Ein Sim zur Zeit.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from core.sim import build as sim_build
from core.sim import catalog, history, results, wowsims
from core.sim import items as sim_items


log = logging.getLogger(__name__)

ITERATIONS = (2000, 5000, 20000)
DEFAULT_ITERATIONS = 5000


def announce(addon_path) -> bool:
    """
    Legt den Rückweg an (oder hält ihn aktuell), wenn diese Companion
    rechnen kann. Erst daran erkennt das Addon, dass es fragen darf.
    """

    if not wowsims.supported():
        return False
    try:
        return results.write_addon_file(addon_path, results.load_store())
    except Exception as exc:  # nie den Start der App stören
        log.warning(f"Sim-Rückweg nicht geschrieben: {exc}")
        return False


class SimRun:

    def __init__(self, request, template_id: str | None, solo: bool, iterations: int, addon_path,
                 status=None, progress=None, finished=None, server_factory=None, store_path=None,
                 installer=None, items_path=None, fight=None, replay_of: str = "", label: str = "",
                 pet: str = "game"):
        self.request = request
        self.template_id = template_id
        self.solo = solo
        self.iterations = int(iterations)
        self.addon_path = addon_path
        self._status = status or (lambda text: None)
        self._progress = progress or (lambda done, total: None)
        self._finished = finished or (lambda rec, error: None)
        self._server_factory = server_factory or (lambda: wowsims.Server())
        self._store_path = store_path
        # Neben den Ergebnissen, damit eine Prüfung mit eigenem Speicherort
        # nie in den echten Datenordner schreibt.
        if items_path is None and store_path is not None:
            from pathlib import Path

            items_path = Path(store_path).with_name("sim_items.json")
        self._items_path = items_path
        self._installer = installer or wowsims.install
        self._cancel = threading.Event()
        # 1.5.0: eigener Kampf (core/sim/fight.Fight) oder None = wie die Vorlage.
        self.fight = fight
        # 1.5.0: Wiederholung eines Laufs aus dem Verlauf (dessen Kennung).
        # Gerechnet wird mit der damaligen Ausrüstung und den damaligen
        # Talenten; das Ergebnis geht nur in den Verlauf, nie an das Addon -
        # dort muss das Ergebnis zur angelegten Ausrüstung passen.
        self.replay_of = replay_of
        # 1.5.0: Name des Laufs im Verlauf, z. B. "Eigene Talente" (nur mit replay_of).
        self.label = label
        # 1.5.0: Begleiter des Jägers - "game", "none" oder ein PetType (core/sim/hunter.py).
        self.pet = pet or "game"
        self._history_path = history.path_next_to(store_path) if store_path is not None else None

    def cancel(self):
        self._cancel.set()

    def start(self):
        threading.Thread(target=self.run, name="SimRun", daemon=True).start()

    # --------------------------------------------------

    def pick_template(self):
        req = self.request
        tal = catalog.talent_string(catalog.CLASS_FILES.get(req.class_token.upper(), ""), req.talents or {})
        if self.template_id:
            t = catalog.template(self.template_id)
            if t is None:
                raise wowsims.SimError("Diese Vorlage gibt es nicht mehr.")
            return t
        t, why = catalog.choose(req.class_token, tal, solo=self.solo)
        if t is None:
            raise wowsims.SimError(why)
        return t

    def run(self):
        try:
            rec = self._run()
        except wowsims.SimError as exc:
            self._finished(None, str(exc))
        except Exception as exc:  # unerwartet: melden statt still sterben
            log.exception("Sim fehlgeschlagen")
            self._finished(None, f"Unerwarteter Fehler: {exc}")
        else:
            self._finished(rec, "")

    def _run(self) -> dict:
        problems = self.request.problems()
        if problems:
            raise wowsims.SimError(" ".join(problems))
        template = self.pick_template()

        self._status("Bereite wowsims vor …")
        self._installer(progress=self._status)

        self._status("Starte wowsims …")
        with self._server_factory() as server:
            self._status("Lade Gegenstandsdaten …")
            main = server.get_json("/forever/assets/database/db.json")
            try:
                leftover = server.get_json("/forever/assets/database/leftover_db.json")
            except wowsims.SimError:
                leftover = {}
            db = sim_build.ItemDatabase.from_json(main, leftover)

            built = sim_build.build(self.request, template, db, self.iterations, fight=self.fight, pet=self.pet)
            self._status(f"Rechne {template.title} mit {self.iterations} Durchläufen …")
            result = server.stat_weights(built.request, on_progress=self._progress, cancelled=self._cancel.is_set)

            #
            # Phase 4: Kandidaten des Addons im Bulk-Sim - mit Effekten und
            # Setboni, die in keinem Gewicht stecken. Nur für Schaden: der
            # Bulk-Sim von wowsims ordnet nach DPS. Scheitert er, bleiben die
            # Gewichte gültig; das Ergebnis sagt, warum nichts gemessen ist.
            #
            bulk, bulk_note = None, ""
            if self.request.candidates:
                if not sim_build.is_damage_template(template):
                    bulk_note = "Bulk-Sim nur für Schaden - für Tanks und Heiler ordnet wowsims nicht."
                else:
                    plan = sim_build.build_bulk(built, self.request.candidates, db)
                    built.warnings.extend(plan.warnings)
                    if plan.keys:
                        self._status(f"Miss {len(plan.keys)} Gegenstände im Bulk-Sim …")
                        try:
                            answer = server.bulk_sim(plan.request, on_progress=self._progress,
                                                     cancelled=self._cancel.is_set)
                            bulk = results.summarize_bulk(answer, plan.keys)
                        except wowsims.SimError as exc:
                            if self._cancel.is_set():
                                raise
                            bulk_note = f"Bulk-Sim fehlgeschlagen: {exc}"

            #
            # 1.5.0: derselbe Kampf einmal ohne Gewichte - für Schaden,
            # Heilung und Bedrohung im Mittel. Scheitert er, fehlen sie im
            # Verlauf (unbekannt, nie 0); die Gewichte bleiben gültig.
            #
            #
            # 1.5.0: die Werte des Charakters, wie wowsims sie rechnet -
            # für die Charakteransicht. Scheitert das, fehlen sie.
            #
            stats = {}
            try:
                from core.sim.pb import api_pb2

                rs = sim_build.raid_request(built)
                answer = server.compute_stats(api_pb2.ComputeStatsRequest(raid=rs.raid, encounter=rs.encounter))
                stats = history.stats_of(answer)
            except Exception as exc:  # eine Zugabe - der Sim gilt ohne sie
                log.info("Werte des Charakters nicht gerechnet: %s", exc)

            metrics, metrics_note = {}, ""
            self._status("Miss Schaden im Mittel …")
            try:
                baseline = server.raid_sim(sim_build.raid_request(built), on_progress=self._progress,
                                           cancelled=self._cancel.is_set)
                metrics = history.metrics_of(baseline, self.iterations, template)
            except wowsims.SimError as exc:
                if self._cancel.is_set():
                    raise
                metrics_note = f"Schaden im Mittel nicht gemessen: {exc}"

        summary = results.summarize(result, built.request, template)
        rec = results.record(self.request, built, summary, self.iterations)
        if bulk is not None:
            rec["bulk"] = bulk
        if bulk_note:
            rec["warnings"].append(bulk_note)
        if metrics_note:
            rec["warnings"].append(metrics_note)

        item = history.entry(rec, self.request, built, db, metrics, replay_of=self.replay_of, stats=stats,
                             label=self.label if self.replay_of else "")
        if self.replay_of:
            history.add(self.request.key, item, self._history_path)
            return item

        store = results.load_store(self._store_path)
        # Das bisherige Ergebnis von vor 1.5.0 verschwände sonst mit dem neuen.
        old = store.get(self.request.key)
        runs = history.read(self._history_path).get(self.request.key, [])
        if old and not any(e.get("at") == old.get("at") and e.get("fingerprint") == old.get("fingerprint") for e in runs):
            history.add(self.request.key, history.legacy(old), self._history_path)
        history.add(self.request.key, item, self._history_path)
        store[self.request.key] = rec
        results.save_store(store, self._store_path)

        #
        # Phase 3: die Werte aller Gegenstände, die eine Klasse mit
        # Ergebnis tragen kann - aus derselben Datenbank, mit der gerechnet
        # wurde. Ohne sie kann Codex im Tooltip nichts vergleichen.
        #
        classes = {results.class_of(r) for r in store.values()} - {""}
        table = sim_items.build_table(main, leftover, classes)
        table["wowsims"] = wowsims.WOWSIMS_VERSION
        sim_items.save(table, self._items_path)

        if not results.write_addon_file(self.addon_path, store, items=table):
            rec.setdefault("warnings", []).append("Datei für das Addon nicht geschrieben (Addon-Ordner nicht gefunden).")
            item.setdefault("warnings", []).append(rec["warnings"][-1])
            history.add(self.request.key, item, self._history_path)
        return rec


# --------------------------------------------------
# Für die Seite: Anfragen und gemerkte Ergebnisse in einem Zug
# --------------------------------------------------

# Ein Pfad, den es nicht gibt: ein SimOverview ohne gelesenen Verlauf
# (Prüfungen, Leerzustand) stellt nur die Ergebnisse dar.
_NO_FILE = Path("/nonexistent/sim_history.json")


class SimOverview:
    """Was die Seite zeigt; gelesen im Thread des Laders."""

    def __init__(self, characters=None, store=None, error: str = "", runs=None, names=None, items=None):
        self.characters = list(characters or [])
        self.store = dict(store or {})
        self.error = error
        # 1.5.0: Verlauf je Charakter (core/sim/history.load) und deutsche
        # Gegenstandsnamen aus dem Bestand von WeintCodex (Nummer -> Name).
        self.runs = dict(runs if runs is not None else history.load(self.store, _NO_FILE))
        self.names = dict(names or {})
        # 1.5.0: Werte der Gegenstände (core/sim/items.py) für den Rechenweg je Platz.
        self.items = dict(items or {})

    def get(self, key: str):
        for c in self.characters:
            if c.key == key:
                return c
        return None


def overview(wow_path, addon_path=None) -> SimOverview:
    from core.sim import requests as sim_requests

    reqs = sim_requests.load(wow_path, addon_path) if wow_path else sim_requests.SimRequests()
    store = results.load_store()
    names = {}
    if wow_path:
        from core import inventory

        try:
            names = inventory.load(wow_path).names
        except Exception:  # der Bestand ist eine Zugabe - ohne ihn englische Namen
            log.exception("Bestand für Gegenstandsnamen nicht lesbar")
    return SimOverview(reqs.characters, store, reqs.error, runs=history.load(store), names=names,
                       items=sim_items.load())


def stale(request, record: dict | None) -> bool:
    """Passt das gemerkte Ergebnis nicht mehr zur angelegten Ausrüstung?"""

    if not record or not request or not request.fingerprint:
        return False
    return record.get("fingerprint") != request.fingerprint
