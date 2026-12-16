"""
Sim mit wowsims/forever (Sim-Brücke, Vertrag: docs/sim-bridge.md).

* `requests`  - Anfragen des Addons aus `WeintCodex_SavedData.sim` lesen
* `catalog`   - Vorlagen und Talentbäume (resources/wowsims, erzeugt)
* `build`     - aus Anfrage + Vorlage die StatWeightsRequest bauen
* `wowsims`   - den veröffentlichten Server laden, prüfen, starten, fragen
* `results`   - Ergebnis verdichten, merken, data/companion_sim.lua schreiben
* `service`   - der Ablauf für die Seite, in einem Thread

Nichts davon geht ins Netz außer dem Herunterladen des Servers von
github.com (feste Fassung, feste Prüfsumme). Der Server läuft nur auf
127.0.0.1 und nur, solange ein Sim rechnet.
"""
