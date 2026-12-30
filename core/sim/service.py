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
from core.sim import casts as sim_casts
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
        from core.sim import profiles as sim_profiles

        return results.write_addon_file(addon_path, results.load_store(), profiles=sim_profiles.load())
    except Exception as exc:  # nie den Start der App stören
        log.warning(f"Sim-Rückweg nicht geschrieben: {exc}")
        return False


class SimRun:

    def __init__(self, request, template_id: str | None, solo: bool, iterations: int, addon_path,
                 status=None, progress=None, finished=None, server_factory=None, store_path=None,
                 installer=None, items_path=None, fight=None, replay_of: str = "", label: str = "",
                 pet: str = "game", profile: str = ""):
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
        # 1.6.0: Name des Profils (core/sim/profiles.py); leer = wie vorgeschlagen.
        self.profile = profile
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

    def _check_request(self) -> None:
        problems = self.request.problems()
        if problems:
            raise wowsims.SimError(" ".join(problems))

    def _open_server(self):
        self._status("Bereite wowsims vor …")
        self._installer(progress=self._status)
        self._status("Starte wowsims …")
        return self._server_factory()

    def _load_database(self, server) -> tuple[dict, dict]:
        self._status("Lade Gegenstandsdaten …")
        main = server.get_json("/forever/assets/database/db.json")
        try:
            return main, server.get_json("/forever/assets/database/leftover_db.json")
        except wowsims.SimError:
            return main, {}

    def _run(self) -> dict:
        self._check_request()
        template = self.pick_template()

        with self._open_server() as server:
            main, leftover = self._load_database(server)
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

            metrics, metrics_note, abilities, example = {}, "", {}, {}
            self._status("Miss Schaden im Mittel …")
            try:
                baseline = server.raid_sim(sim_build.raid_request(built), on_progress=self._progress,
                                           cancelled=self._cancel.is_set)
                metrics = history.metrics_of(baseline, self.iterations, template)
                abilities = sim_casts.summary_of(baseline)
            except wowsims.SimError as exc:
                if self._cancel.is_set():
                    raise
                metrics_note = f"Schaden im Mittel nicht gemessen: {exc}"

            #
            # 1.8.0: ein einzelner Kampf mit Protokoll für den Zeitstrahl -
            # ein Beispiel, kein Mittelwert. Scheitert er, fehlt der Zeitstrahl.
            #
            if metrics:
                self._status("Zeichne einen Beispielkampf auf …")
                try:
                    one = sim_build.raid_request(built)
                    one.sim_options.iterations = 1
                    one.sim_options.debug_first_iteration = True
                    example = sim_casts.timeline_of(server.raid_sim(one, cancelled=self._cancel.is_set))
                except Exception as exc:  # eine Zugabe - der Sim gilt ohne sie
                    if self._cancel.is_set():
                        raise
                    log.info("Beispielkampf nicht aufgezeichnet: %s", exc)

        summary = results.summarize(result, built.request, template)
        rec = results.record(self.request, built, summary, self.iterations)
        if bulk is not None:
            rec["bulk"] = bulk
        if bulk_note:
            rec["warnings"].append(bulk_note)
        if metrics_note:
            rec["warnings"].append(metrics_note)

        item = history.entry(rec, self.request, built, db, metrics, replay_of=self.replay_of, stats=stats,
                             abilities=abilities, casts=example,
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
        #
        # 1.6.0: unter seinem Profil ablegen; der neue Sim wird Standard.
        #
        from core.sim import profiles as sim_profiles

        profiles_path = sim_profiles.path_next_to(self._store_path)
        profiles = sim_profiles.load(profiles_path)
        name = self.profile or sim_profiles.suggest(profiles, store, self.request.key, self.request,
                                                    default_profile_name(self.request, template), self.fight)
        profiles, store = sim_profiles.put(profiles, store, self.request.key, rec, name)
        rec = store[self.request.key]
        results.save_store(store, self._store_path)
        sim_profiles.save(profiles, profiles_path)

        #
        # Phase 3: die Werte aller Gegenstände, die eine Klasse mit
        # Ergebnis tragen kann - aus derselben Datenbank, mit der gerechnet
        # wurde. Ohne sie kann Codex im Tooltip nichts vergleichen.
        #
        classes = {results.class_of(r) for r in store.values()} - {""}
        table = sim_items.build_table(main, leftover, classes)
        table["wowsims"] = wowsims.WOWSIMS_VERSION
        sim_items.save(table, self._items_path)

        if not results.write_addon_file(self.addon_path, store, items=table, profiles=profiles):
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

    def __init__(self, characters=None, store=None, error: str = "", runs=None, names=None, items=None,
                 profiles=None, photos=None, enchants=None, topgear=None):
        self.characters = list(characters or [])
        self.store = dict(store or {})
        # 1.6.0: alle Profile je Charakter (core/sim/profiles.py).
        self.profiles = dict(profiles or {})
        self.error = error
        # 1.5.0: Verlauf je Charakter (core/sim/history.load) und deutsche
        # Gegenstandsnamen aus dem Bestand von WeintCodex (Nummer -> Name).
        self.runs = dict(runs if runs is not None else history.load(self.store, _NO_FILE))
        self.names = dict(names or {})
        # 1.5.0: Werte der Gegenstände (core/sim/items.py) für den Rechenweg je Platz.
        self.items = dict(items or {})
        # 1.8.0: {Charakter: (Pfad des Fotos oder "", Hinweis)} - core/sim/portrait.py.
        self.photos = dict(photos or {})
        # 1.9.0: letzte Messung der Verzauberungen (core/sim/enchant_run.py).
        self.enchants = dict(enchants or {})
        # 1.12.0: letzter Vergleich aus Taschen und Bank (core/sim/topgear_run.py).
        self.topgear = dict(topgear or {})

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
    from core.sim import enchant_run, portrait, topgear_run
    from core.sim import profiles as sim_profiles

    photos = {}
    for c in reqs.characters:
        try:
            note = portrait.update(c.key, c.photo, wow_path)
            path = portrait.stored(c.key)
            photos[c.key] = (str(path) if path else "", note)
        except Exception:  # das Foto ist Schmuck - die Seite steht auch ohne
            log.exception("Foto des Charakters nicht lesbar")

    return SimOverview(reqs.characters, store, reqs.error, runs=history.load(store), names=names,
                       items=sim_items.load(), profiles=sim_profiles.load(), photos=photos,
                       enchants=enchant_run.load(), topgear=topgear_run.load())


def default_profile_name(request, template=None) -> str:
    """Vorschlag für einen neuen Profilnamen: der Baum mit den meisten Punkten."""

    from core.sim import catalog

    cls = catalog.CLASS_FILES.get((getattr(request, "class_token", "") or "").upper(), "")
    talents = getattr(request, "talents", None)
    if cls and talents:
        try:
            string = catalog.talent_string(cls, talents).string
            names = catalog.TREE_LABELS.get(cls, [])
            if string.strip("0-"):
                i = catalog.main_tree_of(cls, string)
                if 0 <= i < len(names):
                    return names[i]
        except Exception:  # ein Vorschlag - ohne ihn der Name der Vorlage
            pass
    if template is not None:
        return catalog.SPEC_LABELS.get(getattr(template, "spec", ""), "") or "Sim"
    return "Sim"


def stale(request, record: dict | None) -> bool:
    """Passt das gemerkte Ergebnis nicht mehr zur angelegten Ausrüstung?"""

    if not record or not request or not request.fingerprint:
        return False
    return record.get("fingerprint") != request.fingerprint
