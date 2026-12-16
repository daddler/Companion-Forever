# Sim-Brücke: Vertrag zwischen Addon und Companion

Diese Datei beschreibt, wie **WeintCodex** der **Companion** sagt, *was*
gesimt werden soll (Ausrüstung, Talente, Berufe eines Charakters auf
Stufe 60), und wie die Companion das Ergebnis zurückgibt. Gerechnet wird
mit [wowsims/forever](https://github.com/wowsims/forever) (MIT), lokal
auf dem Rechner des Spielers.

Wunsch des Besitzers (Dezember 2026), sinngemäß: Die Companion stößt mit
der angelegten Ausrüstung einen Sim an. Das Ergebnis kommt über die
Companion ins Spiel, nach einem Reload ist es da. Bei neuen Gegenständen
(Beute, Auktionshaus) zeigt Codex, welcher je Platz besser ist. Nach
einigen neuen Gegenständen weist Codex darauf hin, dass ein neuer Sim
fällig ist, und verweist auf die Companion. Das gilt nur auf Stufe 60 und
wird beim zweiten Einloggen auf 60 einmal angeboten.

## Stand

| Phase | Inhalt | Seite | Stand |
|-------|--------|-------|-------|
| 1 | Anfrage `WeintCodex_SavedData.sim`, Frage auf Stufe 60, Schalter, `/wc sim` | Addon `modules/simexport.lua` (1.1.18.0) | umgesetzt |
| 1 | leerer Rückweg `data/companion_sim.lua` | Addon | ausgeliefert leer |
| 2 | Anfrage lesen, wowsims-Server laden/prüfen/starten, rechnen, Rückweg schreiben | Companion | **offen** |
| 3 | Ergebnis im Tooltip, in Taschen und Questbelohnungen, Hinweis „neuer Sim empfohlen“ | Addon | **offen** |
| 4 | Auktionshaus und optional Bulk-Sim | beide | **offen** |

Der Bot ist **nicht beteiligt**, und nichts davon verlässt den Rechner.
Die Anfrage ist bewusst **keine** Nachricht der Warteschlange
(`WeintCompanionInboxDB`/`queue`): die Companion 1.0.11 reicht unbekannte
Nachrichtenarten an den Bot weiter (`core/sync_manager.py`,
`LOCAL_MESSAGE_TYPES`), und `CompanionAtLeast` im Addon kann
Forever-Versionen nicht unterscheiden. Eine neue Art in der
Warteschlange wäre bei jedem Spieler mit älterer Companion beim Bot
gelandet.

## Hinweg: die Anfrage (Addon → Companion)

Das Addon schreibt in seine eigene SavedVariable `WeintCodex_SavedData`
(Datei `WTF/Account/<Konto>/SavedVariables/WeintCodex.lua`). Die
Companion liest sie mit `core/lua_reader.py`, wie die Bestand-Seite, und
wertet nichts aus. WoW schreibt die Datei erst bei `/reload` und beim
Abmelden. Eine Anfrage ist also frühestens nach dem nächsten Reload zu
sehen; das ist so gewollt („Reload, dann Companion“).

```lua
WeintCodex_SavedData.sim = {
  ["Name-Realm"] = {
    enabled  = true,          -- true / false / nil (= nie entschieden, gilt als aus)
    logins60 = 3,             -- echte Anmeldungen auf Stufe 60 (kein /reload)
    request  = {              -- nur bei enabled == true und Stufe 60, sonst fehlt das Feld
      v           = 1,        -- Fassung dieses Vertrags
      updated     = 1797400000,   -- time() beim Schreiben
      level       = 60,
      class       = "WARRIOR",    -- classFile aus UnitClass, englisch, groß
      race        = "Human",      -- raceFile aus UnitRace
      faction     = "Alliance",   -- aus UnitFactionGroup
      gear = {                    -- Platzname des Spiels -> Itemstring, wie der Client ihn nennt
        HeadSlot = "item:19019:1900:0:0:0:0:0:0:60:...",
        ...
      },
      empty   = { "RangedSlot" }, -- Platz ohne Gegenstand
      unknown = { "NeckSlot" },   -- Gegenstand da, aber der Client nannte keinen Link
      talents = { [12345] = 3, ... },   -- C_Traits definitionID -> Rang; FEHLT = unbekannt
      professions = { tailoring = { rank = 300, max = 300 }, ... },  -- FEHLT = unbekannt
      fingerprint = "1a2b3c4d",   -- Prüfsumme über gear + talents
    },
  },
}
```

Regeln, die beide Seiten einhalten müssen:

- **Plätze heißen wie im Spiel** (`HeadSlot`, `Finger0Slot`,
  `MainHandSlot`, `RangedSlot` …). Welche es gibt, sagt der Client
  (`GetInventorySlotInfo`), nicht eine Liste im Addon. Die Companion legt
  sie auf die Plätze von wowsims (`ItemSlot`) und meldet einen
  unbekannten Platznamen, statt ihn zu raten.
- **`unknown` ist nicht `empty`.** Ein unbekannter Platz darf nicht als
  leer gesimt werden, denn dann wäre jeder Gegenstand für ihn ein
  „Upgrade“. Mit einem unbekannten Platz rechnet die Companion nicht und
  sagt warum (Reload nach dem Laden der Gegenstände).
- **Der Itemstring wird erst in der Companion ausgelegt**: Feld 2 ist die
  Gegenstandsnummer, Feld 3 die Verzauberung, Feld 8 das Zufallssuffix
  (`random_suffix` bei wowsims). Was dahinter steht (Bonuslisten), gibt
  das Addon unverändert weiter.
- **`talents` fehlt, wenn der Client nicht geantwortet hat**, und ist
  dann *unbekannt*, nie „keine Talente“. Die Nummern sind die
  `definitionID` aus `C_Traits.GetEntryInfo`. Die Talentbäume von
  wowsims (`ui/sim/talents/trees/<klasse>.json`) führen je Talent eine
  `definitionId`; darüber baut die Companion den Talentstring. Eine
  Nummer, die dort fehlt, wird gemeldet, nicht verworfen.
- **Die Spezialisierung schreibt das Addon nicht.** wowsims braucht eine
  (Spec-Enum), der Client nennt sie nicht verlässlich. Die Companion
  leitet sie aus den Talentpunkten je Baum ab und zeigt sie dem Spieler
  zur Bestätigung (Wildheit Katze/Bär, Heilig/Schatten-Priester u. a.
  sind nicht allein aus den Punkten zu erkennen).
- **Nur Stufe 60.** wowsims rechnet fest mit Stufe 60
  (`CharacterLevel = 60`). Unter 60 schreibt das Addon nichts Neues; eine
  ältere Anfrage bleibt stehen, mit `level` darin.
- **Ausschalten löscht `request`.** Eine liegengebliebene Anfrage eines
  ausgeschalteten Charakters gibt es nicht.

Geschrieben wird die Anfrage 8 s nach dem Betreten der Welt, danach
entprellt (2 s) bei `PLAYER_EQUIPMENT_CHANGED`, `PLAYER_LEVEL_UP`,
`TRAIT_CONFIG_UPDATED`, `ACTIVE_COMBAT_CONFIG_CHANGED` und
`PLAYER_TALENT_UPDATE`, und sofort beim Einschalten.

## Die Frage auf Stufe 60

Das Addon zählt je Charakter echte Anmeldungen (`isInitialLogin`, kein
`/reload`) auf Stufe 60. Beim **zweiten** fragt es einmal (Dialog
„Einschalten“ / „Nein danke“), aber nur, wenn **der Rückweg existiert**,
also eine Companion schon einmal `WeintCodex_CompanionSim` geschrieben
hat. Eine Frage nach einer Funktion, die noch nichts tut, stellt das
Addon nicht. Escape entscheidet nichts; dann kommt die Frage beim
nächsten Einloggen wieder. Ab Werk ist alles aus.

## Rückweg: das Ergebnis (Companion → Addon) — Entwurf

Wie die Live-Brücke (`live-bridge.md`): eine Lua-Datei im Addon-Ordner,
`Interface/AddOns/WeintCodex/data/companion_sim.lua`, geschrieben **nur**
von der Companion, gelesen **nur** vom Addon. WoW führt sie bei jedem
`/reload` neu aus und schreibt sie nie zurück. Ins
`WeintCodex_SavedData` zu schreiben ginge nicht: WoW überschreibt die
Datei beim nächsten Reload mit dem Stand aus dem Speicher.

Fest ist für Phase 1 nur der Kopf, denn an ihm erkennt das Addon, dass
die Companion rechnen kann:

```lua
WeintCodex_CompanionSim = {
  v = 1,                       -- Fassung; ohne Zahl gilt die Tabelle als nicht da
  companionVersion = "1.1.0",
  writtenAt = 1797400000,
  results = { ["Name-Realm"] = { ... } },   -- Phase 2/3, noch nicht festgelegt
}
```

Für `results` ist vorgesehen (Phase 2/3, wird hier festgelegt, bevor es
gebaut wird): `fingerprint` der Anfrage, auf der es beruht (weicht sie
ab, ist das Ergebnis veraltet), gewählte Spezialisierung und
Talentstring, Iterationen, DPS/TPS/HPS mit Standardfehler, Statgewichte
(EP) mit Standardfehler und Bezugswert sowie die Einstellungen des
Kampfes (Raid oder allein, Dauer, Ziel). Wichtig bleibt dabei: ein
Unterschied innerhalb des Standardfehlers ist **kein** Upgrade.

## Grenzen, die auch Phase 2/3 nicht aufheben

- **Wiederherstellung (Druide, Schamane):** wowsims hat dafür nur den
  Gearplaner, keinen Sim. Codex zeigt dort nichts an, statt zu raten.
- **Tanks** sind ein Mix aus Bedrohung und Überleben (wowsims:
  `epRatios`). Für den Schutzpaladin gibt wowsims kein Verhältnis vor;
  ein angenommenes muss im Spiel als Annahme erkennbar sein.
- **Unter Stufe 60** rechnet wowsims nicht. Beim Leveln gibt es deshalb
  keine Gewichte aus dem Sim, und Codex erfindet keine.
