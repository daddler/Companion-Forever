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
| 2 | Anfrage lesen, wowsims-Server laden/prüfen/starten, rechnen, Rückweg schreiben, Seite „Sim“ | Companion `core/sim/`, `gui/pages/sim.py` (1.0.12) | umgesetzt |
| 3 | Gegenstandswerte aus der wowsims-Datenbank (`items`/`suffixes` im Rückweg) | Companion `core/sim/items.py` (1.0.12) | umgesetzt |
| 3 | Vergleich im Tooltip (also auch in Taschen, Questbelohnungen, Links), Hinweis „neuer Sim empfohlen“ | Addon `modules/simresults.lua` (1.1.18.0) | umgesetzt – eigene Markierung an Taschenplätzen/Belohnungen **offen** |
| 4 | Kandidaten in der Anfrage (Taschen, Auktionshaus), Reiter „Ausrüstung“ am Auktionshaus, gemessene Zeile im Tooltip | Addon `modules/simresults.lua`, `ui/simauction.lua` (1.1.18.0) | umgesetzt |
| 4 | Bulk-Sim der Kandidaten gegen die gesimte Ausrüstung (`bulk` im Rückweg) | Companion `core/sim/build.py`, `core/sim/service.py` (1.0.12) | umgesetzt – nur Schaden |
| – | Verlauf je Charakter, Schaden im Mittel, Wiederholung mit alter Ausrüstung | Companion `core/sim/history.py` (1.5.0) | umgesetzt – nur Companion |
| – | `items` in der Anfrage (Name, Qualität, Stufe, Verzauberung aus dem Spiel); Charakteransicht mit Werten von wowsims und Wert je Platz | Addon `modules/simexport.lua` (1.1.22.0), Companion `gui/widgets/paperdoll.py`, `core/sim/value.py` (1.5.0) | umgesetzt |
| – | `talentInfo` in der Anfrage (Namen/Beschreibungen aller Talente aus dem Spiel); Talentbäume ansehen, ändern und mit eigenen Talenten simmen | Addon `modules/simexport.lua` (1.1.22.0), Companion `core/sim/talents.py`, `gui/widgets/talenttree.py` (1.5.0) | umgesetzt – nur Companion-Verlauf |
| – | `hunter` in der Anfrage (Tier, Munition, Köcher aus dem Spiel); Begleiter wählbar | Addon `modules/simexport.lua` (1.1.23.0), Companion `core/sim/hunter.py` (1.5.0) | umgesetzt – nur Jäger |
| – | Sim-Profile je Charakter (benannt, Standard wählbar), `tfp` in der Anfrage, `profiles` im Rückweg; Codex wählt nach den gelernten Talenten | Addon `modules/simresults.lua` (1.1.24.0), Companion `core/sim/profiles.py`, `gui/pages/sim.py` (1.6.0) | umgesetzt |
| – | Hinweisfenster „Neuer Sim empfohlen“ mit „Bereitlegen & neu laden“, `asked` in der Anfrage; Companion meldet den Knopfdruck von selbst und rechnet auf Wunsch sofort; `hunter` im Rückweg | Addon `modules/simprompt.lua` (1.1.24.0), Companion `core/sim/watch.py`, `gui/main_window.py` (1.6.0) | umgesetzt |
| – | `due`: ein Sim ist fällig, mit Zeitpunkt und Gründen (Tragezeit der Teile); Companion meldet es ohne Knopf, Aufgabe auf der Übersicht, Zahl am Eintrag „Sim“, geänderte Plätze auf der Seite, auf Wunsch sofort rechnen | Addon `modules/simprompt.lua`, `modules/simresults.lua` (1.1.29.0), Companion `core/sim/change.py`, `core/sim/watch.py` (1.7.0) | umgesetzt |
| – | `photo`: Bild des Charakters samt Transmogrifikation aus zwei Bildschirmfotos | Addon `modules/charphoto.lua` (1.1.33.0), Companion `core/sim/portrait.py` (1.8.0) | umgesetzt – im Spiel nicht gemessen |
| – | Fähigkeiten im Mittel und ein Beispielkampf als Zeitstrahl | Companion `core/sim/casts.py`, `gui/widgets/cast_timeline.py` (1.8.0) | umgesetzt – nur Companion |

| – | `stock` und `items[…].loc`: anlegbare Teile aus Taschen und Bank; Ansicht „Taschen“ rechnet jede Kombination der angeklickten | Addon `modules/simexport.lua` (1.1.49.0), Companion `core/sim/topgear.py`, `core/sim/topgear_run.py`, `gui/widgets/gear_view.py` (1.12.0) | umgesetzt – nur Companion |
| – | Bebilderte Sim-Anleitung, einmal von selbst ab Stufe 60, jederzeit wieder | Addon `modules/simguide.lua` (1.1.40.0), Companion `core/sim_guide.py`, `gui/dialogs/sim_guide.py` (1.9.0) | umgesetzt |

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

**Eine unvollständige Anfrage ersetzt nie eine vollständige** (ab Codex
1.1.32.2, `SE.Complete`): beim Abmelden beantwortet der Client Ausrüstung und
Talente offenbar nicht mehr. Bis 1.1.32.1 überschrieb das die gute Anfrage, und
die Companion zeigte „unvollständig“. Abhilfe dort: einloggen, etwa 15
Sekunden warten, `/reload`, dann „Neu einlesen“.

```lua
WeintCodex_SavedData.sim = {
  ["Name-Realm"] = {
    enabled  = true,          -- true / false / nil (= nie entschieden, gilt als aus)
    logins60 = 3,             -- echte Anmeldungen auf Stufe 60 (kein /reload)
    level    = 60,            -- Stufe beim letzten Ein-/Ausschalten (Addon 1.1.18.0);
                              -- request.level geht vor. Fehlt beides: unbekannt, nicht 60
    due      = {              -- Addon ab 1.1.29.0; FEHLT = kein neuer Sim fällig
      at    = 1797428290,     -- seit wann (Unixzeit); bleibt, solange Ergebnis und Gründe dieselben sind
      why   = { "gear", "talents" },   -- "first" (noch kein Sim), "gear", "talents", "hunter", "wowsims"
      slots = { "HeadSlot", "Finger0Slot" },   -- gewechselte Plätze (auch solche, die allein nicht reichen)
      of    = "…",            -- nur fürs Addon (Vergleich, ob sich der Grund geändert hat)
    },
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
      fingerprint = "1a2b3c4d",   -- Prüfsumme über gear + talents (Jäger ab 1.1.23.0: + Tierfamilie, ammo, quiver)
      items = {                   -- Addon ab 1.1.22.0, nur zum Anzeigen; FEHLT bei älterem Addon
        HeadSlot = { n = "Löwenherzhelm",   -- Name aus dem Link (Sprache des Clients)
                     q = 4,                  -- Qualität (GetItemInfo / C_Item)
                     l = 63,                 -- Gegenstandsstufe (GetDetailedItemLevelInfo)
                     e = "+8 Beweglichkeit",    -- Zeile „Verzaubert: …“ aus den Tooltipdaten
                     loc = "INVTYPE_HEAD" },    -- Addon ab 1.1.49.0: wohin das Teil gehört
        ...
      },
      talentInfo = {              -- Addon ab 1.1.22.0, nur zum Anzeigen; FEHLT bei älterem Addon
        [134422] = { n = "Tödliche Aspekte",          -- Name (C_Traits.GetDefinitionInfo / Zaubername)
                     d = "Erhöht …" },                -- Beschreibung für Rang 1 (GetTraitDescription,
        ...                                           --   sonst C_Spell.GetSpellDescription)
      },
      hunter = {                  -- Addon ab 1.1.23.0, NUR Jäger; FEHLT bei älterem Addon/anderer Klasse
        pet = { f = "Cat",          -- Familie, englischer Schlüssel aus Codex data/beasts.lua
                n = "Katze",        -- wie der Client sie nennt (UnitCreatureFamily)
                away = true },      -- gerade keines draußen: das zuletzt gesehene; pet FEHLT = nie eines gesehen
        ammo = 18042,             -- Munitionsplatz (Platz 0); false = leer; FEHLT = Client schweigt
        ammoN = "Pfeil mit Thoriumspitze",   -- nur zum Anzeigen, FEHLT ohne Antwort
        quiver = false,           -- angelegter Köcher/Munitionsbeutel (Klasse 11); false = keiner
        quiverN = "…",
      },
      tfp = "9f8e7d6c",           -- Addon ab 1.1.24.0: Abdruck NUR der Talente (SE.Fingerprint({}, talents));
                                  --   FEHLT, wenn der Client die Talente nicht nennt
      asked = 1797428290,         -- Addon ab 1.1.24.0: Knopf „Bereitlegen & neu laden“ gedrückt um
                                  --   (Unixzeit); bleibt bis zum nächsten Druck; FEHLT = nie gedrückt
      candidates = {              -- Phase 4, FEHLT = nichts zu messen; nicht im fingerprint
        { item = "item:11815:0:0:0:0:0:0", slot = "Trinket0Slot" },
        { item = "item:19019", slot = "MainHandSlot", clear = "SecondaryHandSlot" },
      },
    },
    stock = {                     -- Addon ab 1.1.49.0, neben `request`; FEHLT = älteres Addon oder noch nicht gelesen
      v = 1, at = 1798660000,
      dual = true,                -- trägt zwei Waffen (Client); FEHLT = unbekannt
      bags = { { i = "item:16866:…",         -- voller Itemstring
                 n = "Helm der Macht", q = 4, l = 66,   -- Name, Qualität, Stufe; fehlen einzeln
                 loc = "INVTYPE_HEAD",       -- wohin es gehört
                 c = 2,                      -- mehrere gleiche; FEHLT = 1
                 no = true }, ... },         -- der Client sagt: kann dieser Charakter nicht benutzen
      bank = { ... },             -- FEHLT = Bank nie geöffnet (unbekannt, nicht leer)
      bankAt = 1798650000,        -- wann die Bank zuletzt offen war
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
  zur Bestätigung (Wilder Kampf Katze/Bär, Heilig/Schatten-Priester u. a.
  sind nicht allein aus den Punkten zu erkennen).
- **Nur Stufe 60.** wowsims rechnet fest mit Stufe 60
  (`CharacterLevel = 60`). Unter 60 schreibt das Addon nichts Neues; eine
  ältere Anfrage bleibt stehen, mit `level` darin.
- **Ausschalten löscht `request`.** Eine liegengebliebene Anfrage eines
  ausgeschalteten Charakters gibt es nicht.
- **`items` sagt nur, was der Client beantwortet hat** (seit Addon
  1.1.22.0). Jedes der vier Felder fehlt einzeln, wenn der Client
  schweigt – eine Stufe 0 oder ein leerer Name kommt nicht vor; die
  Companion verwirft beides trotzdem. Die Angaben stehen **nicht** im
  `fingerprint`: dieselbe Ausrüstung bleibt dieselbe, auch wenn der
  Client einen Namen erst beim zweiten Mal nennt. Gerechnet wird nie
  damit; die Companion zeigt sie in Verlauf und Charakteransicht vor dem
  Namen aus dem Bestand und vor dem englischen Namen aus wowsims.
- **`talentInfo` nennt alle Talente der Klasse**, auch ungelernte (seit
  Addon 1.1.22.0), Schlüssel ist dieselbe `definitionID` wie in
  `talents`. Einmal je Sitzung gelesen; `n` und `d` fehlen einzeln, wenn
  der Client schweigt. Nicht im `fingerprint`, gerechnet wird nie damit.
  Ohne `talentInfo` zeigt die Companion die englischen Namen von wowsims,
  als solche gekennzeichnet, und keine Beschreibung.

- **`hunter` nur für Jäger** (seit Addon 1.1.23.0). Die Tierfamilie
  wird über die Familientabelle des Forever-Clients in Codex
  (`data/beasts.lua`) auf einen englischen Schlüssel gelegt; eine Familie,
  die dort fehlt, kommt nur mit `n` (ohne `f`), nie geraten. Steht im
  `fingerprint` (Familie, nicht ob das Tier draußen ist; Munition;
  Köcher) – ein anderes Tier oder andere Munition ändert das Ergebnis.
  Darum sind ältere Ergebnisse eines Jägers nach dem Update einmal
  „veraltet“. `ammo`/`quiver` = `false` heißt *leer*, fehlend heißt
  *unbekannt*. Die Companion setzt nur Werte, die wowsims kennt (bei
  wowsims sind die Gegenstandsnummern die Werte der Aufzählungen `Ammo`
  und `QuiverBonus`); alles andere rechnet sie **ohne** Bonus und sagt es.
  Das Tier: draußen → dieses; nicht draußen und „Einsamer Wolf“ geskillt
  → ohne Tier; nicht draußen ohne „Einsamer Wolf“ → das zuletzt gesehene;
  nie gesehen → wie die Vorlage. Auf der Seite lässt es sich auch selbst
  wählen. Setzt der Sim ein Tier in eine Vorlage ohne Tier, kommen
  Angriffstempo und Fähigkeiten aus der Begleiter-Vorlage von wowsims
  (der Client nennt sie nicht) – das steht im Ergebnis.

- **`asked` ist der Knopfdruck, nicht die Anfrage** (seit Addon
  1.1.24.0). Die Anfrage schreibt das Addon auch beim Abmelden und nach
  jedem Teilewechsel; ob der Spieler simmen will, sagt nur `asked`. Die
  Companion (ab 1.6.0, `core/sim/watch.py`) sieht alle 10 s nach, ob
  sich ein Spielstand geändert hat (nur `stat()`), liest ihn dann und
  meldet jede Anfrage, deren `asked` neuer ist als das zuletzt gemeldete
  (`sim_seen_asked` in der Konfiguration) – als Einblendung „Rechnen“
  (unvollständige Anfrage: „Ansehen“ mit dem Grund), bei verstecktem
  Fenster als Sprechblase. Mit „Im Spiel bereitgelegte Sims sofort
  rechnen“ (Seite *Sim*, ab Werk aus) startet sie gleich, mit Vorlage,
  Kampf und Durchläufen der Seite. Nicht im `fingerprint`.
- **Wann ein neuer Sim fällig ist, entscheidet das Addon**
  (`modules/simprompt.lua`, `SP.Reasons`): noch kein Ergebnis, ab
  `SR.STALE_SLOTS` (3) gewechselten Teilen sofort, davor sobald ein neues
  Teil insgesamt `SR.WORN_SECS` (30 Minuten Spielzeit, ohne AFK) getragen
  wurde (seit 1.1.29.0; Tragezeit in `SavedData.sim[…].worn`; vertauschte
  Ringe/Schmuckstücke und eine Angel sind kein Wechsel), andere Talente, beim Jäger
  anderes Tier/Munition/Köcher als im Sim (Fingerabdruck je Sim in
  `SavedData.sim[…].hprints`; ohne ihn und ohne `hunter` im Ergebnis
  „nicht gemerkt“), `wowsims` der Datei neuer als das des Ergebnisses.
  **Nicht** das Alter allein – ein alter Sim mit gleicher Ausrüstung
  stimmt noch. Höchstens einmal am Tag (`SavedData.sim[…].told`; früher nur
  mit neuem Grund oder drei weiteren Teilen; bis 1.1.28.0 einmal je
  Sitzung, also nach jedem Reload), nie im Kampf, im Bosskampf
  oder tot; „Nicht mehr anzeigen“ = `SavedData.sim[…].prompt = false`
  (dann die Chatzeile wie bis 1.1.23.0).
- **`due` ist die Meinung des Addons, die Companion leitet nichts selbst
  ab** (Addon 1.1.29.0, Companion 1.7.0). Sie prüft nur, ob der Grund
  erledigt ist, denn die Datei ändert sich erst beim nächsten Neuladen:
  `core/sim/change.due_of` – erledigt, wenn das geltende Ergebnis denselben
  `fingerprint` hat **und** nach `due.at` gerechnet wurde (der zweite Teil
  wegen `wowsims`: dort ist der Fingerabdruck von vornherein gleich).
  Gemeldet wird je `at` einmal (`sim_seen_due`), nicht zusätzlich zu einem
  Knopfdruck, der danach kam (`asked >= due.at`). Unbekannte Schlüssel in
  `why` werden nicht gedeutet. „Fällige Sims auch ohne Knopf im Spiel
  rechnen“ (`sim_auto_due`) ist ein eigener Haken, ab Werk aus – wer
  `sim_auto_run` eingeschaltet hat, hat nur dem Knopf zugestimmt.
- **Welche Teile anders sind**, zeigt die Companion aus dem Vergleich der
  Anfrage mit dem Lauf (`gear_changes`); das ist Anzeige, keine
  Empfehlung. Ein `unknown`-Platz ist dabei nie „leer“.

Geschrieben wird die Anfrage 8 s nach dem Betreten der Welt, danach
entprellt (2 s) bei `PLAYER_EQUIPMENT_CHANGED`, `PLAYER_LEVEL_UP`,
`TRAIT_CONFIG_UPDATED`, `ACTIVE_COMBAT_CONFIG_CHANGED` und
`PLAYER_TALENT_UPDATE`, beim Jäger auch `UNIT_PET`, und sofort beim Einschalten.

### Foto

`sim[Name-Realm].photo`, seit Addon 1.1.33.0, geschrieben nur auf
Knopfdruck (`/wc foto`, Einstellungen „Foto für die Companion“). Kein Teil
der Anfrage: nicht im `fingerprint`, macht nichts „veraltet“, und ein
Eintrag nur mit `photo` ist keine Anfrage.

| Feld | Inhalt |
|---|---|
| `v` | 1 |
| `first`, `second` | Unix-Zeit der beiden Bildschirmfotos (vor Schwarz, dann vor Weiß), mehr als eine Sekunde auseinander |
| `l`, `t`, `r`, `b` | Lage der Fläche auf dem Bild, Anteile 0–1 von **oben links** |

Lua kann keine Dateien schreiben, das Spiel aber Bildschirmfotos. Die
Companion sucht die beiden in `Screenshots/` nach der Zeit (Änderungszeit,
notfalls der Zeit im Dateinamen), liest sie nur und legt das freigestellte
Bild unter `portraits/` in ihrem Datenordner ab. Durchsichtigkeit =
255 − (Weiß − Schwarz); damit stimmen auch Haare und halbdurchsichtige
Teile. Seit 1.9.1 werden Schwarz und Weiß am Rand der Fläche gemessen
(Helligkeit im Spiel), die Fläche notfalls im Bild gesucht, und Leuchten
zählt nicht als Bewegung. Passen die Bilder trotzdem nicht zusammen (bewegt,
kein Weiß), genügt das vor Schwarz. Fehlen sie oder gibt es keine schwarze
Fläche mit Figur, bleibt das alte Bild stehen und die Seite nennt den Grund
mit der gemessenen Helligkeit. Ein gescheitertes Foto wird bei jedem Einlesen
neu versucht – eine neuere Companion schafft es also ohne neues Foto.
Ein 3D-Modell zeigt die Companion nicht: Modelle und Texturen gehören
Blizzard.

## Die Frage auf Stufe 60

Das Addon zählt je Charakter echte Anmeldungen (`isInitialLogin`, kein
`/reload`) auf Stufe 60. Beim **zweiten** fragt es einmal (Dialog
„Einschalten“ / „Nein danke“), aber nur, wenn **der Rückweg existiert**,
also eine Companion schon einmal `WeintCodex_CompanionSim` geschrieben
hat. Eine Frage nach einer Funktion, die noch nichts tut, stellt das
Addon nicht. Escape entscheidet nichts; dann kommt die Frage beim
nächsten Einloggen wieder. Ab Werk ist alles aus.

Seit 1.1.40.0 kommt **vor** dieser Frage die Anleitung (nächster
Abschnitt): solange sie aussteht oder offen ist, fragt `SE.Ask()` nicht.

## Die Anleitung

Wunsch des Besitzers (Dezember 2026): wer auf Stufe 60 ist oder sie
erreicht, bekommt eine bebilderte Einweisung, im Spiel und in der
Companion, und kann sie jederzeit wieder öffnen.

- **Zwei Fenster, ein Satz Bilder.** Gezeichnet in
  `Codex-Forever/.github/scripts/simguide/shots.html`, gebaut mit
  `Codex-Forever/.github/scripts/make_simguide.py` (BLP für das Addon,
  PNG nach `resources/simguide/` hier). Es sind Zeichnungen, keine
  Bildschirmfotos: ändert sich eine gezeigte Oberfläche, gehört die Szene
  mit angefasst. Die Zahlen im Text sind die Marken im Bild; Tests auf
  beiden Seiten halten Bild, Marke und Text zusammen.
- **Texte getrennt**, weil jede Seite ihren Teil ausführlich erklärt:
  `SG.STEPS` (Addon) und `STEPS` (`core/sim_guide.py`). Ändert sich der
  Ablauf, beide ändern.
- **Von selbst genau einmal.** Addon: je Account
  (`SavedData.simGuide.edition`), 25 s nach dem Einloggen auf 60 oder 60 s
  nach dem Aufstieg, nie im Kampf, in einer Instanz, tot oder neben
  Einführung und Willkommen. Companion: Konfiguration
  `sim_guide_edition`, sobald ein Charakter sicher auf 60 ist, nie neben
  einem anderen Fenster oder im Tray. „Später“ heißt beim nächsten
  Einloggen bzw. Start. Eine höhere `EDITION` zeigt sie allen erneut.
- **Wer auf 60 ist**, weiß die Companion aus zwei Quellen: aus den
  Sim-Anfragen und aus den gemeldeten Charakteren
  (`CharacterStore.own_characters()`). Nur die zweite kennt den, der vom
  Sim noch nie gehört hat. Eine fehlende Stufe zählt nicht als 60.
- **Wieder auf:** im Spiel `/wc sim hilfe`, Einstellungen → Zugriff &
  Daten, die Suche, „Anleitung“ im Fenster „Neuer Sim empfohlen“ und die
  Aufgabe „Sim einrichten“ auf der Startseite; in der Companion „So
  geht's“ auf der Seite *Sim* und Einstellungen → Allgemein.
- **„Dein Stand“** trennt erledigt, fehlt und unbekannt.

## Rückweg: das Ergebnis (Companion → Addon)

Wie die Live-Brücke (`live-bridge.md`): eine Lua-Datei im Addon-Ordner,
`Interface/AddOns/WeintCodex/data/companion_sim.lua`, geschrieben **nur**
von der Companion (`core/sim/results.py`, atomar, nur bei geändertem
Inhalt), gelesen **nur** vom Addon. WoW führt sie bei jedem `/reload` neu
aus und schreibt sie nie zurück. Ins `WeintCodex_SavedData` zu schreiben
ginge nicht: WoW überschreibt die Datei beim nächsten Reload mit dem
Stand aus dem Speicher.

Die Companion schreibt die Datei bei **jeder Addon-Erkennung**
(`CompanionManager.detect_addon()` → `core.sim.service.announce`), auch
ohne Ergebnis. Daran erkennt das Addon, dass es fragen darf, und ein
Addon-Update, das die leere Datei mitbringt, verliert nichts: maßgeblich
ist `sim_results.json` im Datenordner der Companion, die Datei im Addon
ist eine Abschrift davon. Auf Systemen, für die es wowsims nicht gibt
(32 Bit), schreibt die Companion nichts – dann fragt das Addon auch nicht.

```lua
WeintCodex_CompanionSim = {
  ["v"] = 1,                        -- Fassung; ohne Zahl gilt die Tabelle als nicht da
  ["companionVersion"] = "1.0.12",
  ["wowsims"] = "v1.0.74",
  ["writtenAt"] = 1797428290,
  ["results"] = {
    ["Name-Realm"] = {
      ["fingerprint"] = "1a2b3c4d",  -- aus der Anfrage; weicht er ab: veraltet
      ["at"] = 1797428290,          -- gerechnet um (Unixzeit)
      ["title"] = "Vergeltung (Schlachtzug)",  -- ab 1.5.0 Schwerpunkt + Zusätze; davor "… – Standard – Schlachtzug"
      ["spec"] = "SpecRetributionPaladin",
      ["variant"] = "raid",         -- "raid", "tank" (mit Heilmodell) oder "solo"
      ["talents"] = "050250002-501-05233011201301351",   -- wie gesimt
      ["iterations"] = 5000,
      ["ref"] = "AttackPower",      -- Bezugswert, sein Gewicht ist 1
      ["ep"] = { ["Strength"] = 2.5, ["HitRating"] = 7.23, ... },
      ["se"] = { ["Strength"] = 0.005, ["HitRating"] = 0.33, ... },
      ["warnings"] = { "…", ... },  -- fehlt, wenn leer
      ["raceFallback"] = true,      -- nur, wenn das Volk ersetzt wurde
      ["profile"] = "Furor",        -- ab Companion 1.6.0: Name des Profils (dieses ist der Standard)
      ["tfp"] = "9f8e7d6c",         -- ab Companion 1.6.0: Talentabdruck aus der Anfrage, FEHLT bei älterem Addon
      ["hunter"] = { ["pet"] = "cat", ["text"] = "…" },   -- ab Companion 1.6.0, nur Jäger: womit
                                    --   gerechnet wurde (nur zum Anzeigen/als „bekannt“)
      ["class"] = "PALADIN",        -- Klassentoken des Spiels (Phase 3)
      ["gear"] = { ["HeadSlot"] = 1001, ... },   -- gesimte Gegenstandsnummern je Platz (Phase 3)
      ["split"] = {                 -- nur bei Tanks: Bedrohung und Überleben getrennt (Phase 3)
        ["off"] = { ... }, ["def"] = { ... }, ["offSe"] = { ... }, ["defSe"] = { ... },
      },
      ["bulk"] = {                  -- Phase 4, fehlt ohne Messung: "<Nummer>:<Suffix>" -> Unterschied
        ["11815:0"] = { ["slot"] = "Trinket0Slot", ["pct"] = -0.209, ["se"] = 0.079 },
      },
    },
  },
  ["profiles"] = {                  -- ab Companion 1.6.0, NUR Charaktere mit mehr als einem Profil
    ["Name-Realm"] = {              -- Liste, neuestes zuerst; jedes Element wie ein Eintrag unter results,
      { ["profile"] = "Furor", ["tfp"] = "…", ... },   --   immer mit "profile"; der Standard steht
      { ["profile"] = "Schutz", ["tfp"] = "…", ... },  --   zusätzlich unter results
    },
  },
  ["items"] = {                     -- Phase 3: Werte je Gegenstand, siehe unten
    ["19019"] = "6|13|2|72.95||e|Strength=...",
  },
  ["suffixes"] = { ["-7"] = "Stamina=5000" },
  ["support"] = {                   -- ab Companion 1.9.0: je Klasse und Talentbaum, was wowsims kann
    ["DRUID"] = { "early", "early", "none" },   -- none/near/test/early/full, siehe 3d
  },
}
```

- **Schlüssel** sind immer Zeichenketten (`core/lua_table.to_lua`); die
  Namen der Werte sind die von wowsims ohne `Stat`/`PseudoStat`
  (`Strength`, `SpellDamage`, `MainHandDps`, `SchoolHitPercentHoly` …).
  Pseudowerte in Prozent gelten **je 1 %**, nicht je Punkt.
- **`ep`** ist schon gemischt: Summe aus Verhältnis × EP je Kennzahl
  (DPS, HPS, TPS, DTPS, TMI, Todeswahrscheinlichkeit), genau wie die
  Oberfläche von wowsims (`scaledEpValue`). Die Verhältnisse sind die von
  wowsims (`epRatios` der Spezialisierung, sonst `getDefaultEpRatios`):
  Schaden 1; Heiler HPS 1; Tanks TPS 1 + DTPS 1 – beim Schutzpaladin
  ist das der Vorgabewert von wowsims, **keine** eigene Annahme;
  Schutzkrieger TPS 0,6 + TMI 1,15; Bär wie in wowsims (`BearEpRatios`).
  **Achtung bei Tanks (gemessen Dezember 2026):** der Server bezieht
  DTPS/TMI/Todeswahrscheinlichkeit auf **Rüstung** (`DTPSReferenceStat`),
  die mitgelieferten Tank-Vorgaben von wowsims rechnen TMI dagegen auf
  **Ausdauer** (`sim/warrior/protection/ep_test.go`). Mit denselben
  Verhältnissen ergibt der Server für den Schutzkrieger Ausdauer ≈ 16 ×
  Stärke, die Vorgabe ≈ 1,8 ×. Die Companion folgt dem Server und der
  Oberfläche von wowsims (`scaledEpValue`) und schreibt den Hinweis an
  jedes Tank-Ergebnis. **Entscheidung des Besitzers (16.12.2026): Rüstung
  bleibt der Bezug** – wie im Server, keine eigene Umrechnung auf Ausdauer.
  Codex zeigt Tank-Gewichte getrennt nach Bedrohung und Überleben (`split`).
- **`se`** ist der Standardfehler (Standardabweichung / √Stichproben),
  über die Kennzahlen als unabhängig zusammengerechnet. Ein Unterschied
  innerhalb von etwa zwei `se` ist **kein** Upgrade; Codex zeigt das so
  (`SR.SIGMA = 2`).
- **Absolute Zahlen** (DPS eines Kampfes) stehen bewusst nicht darin:
  sie hängen an Vorlage, Buffs und Dauer und wären im Spiel nur eine
  Zahl, die nach mehr aussieht, als sie weiß.
- **Veraltet** ist ein Ergebnis, sobald der `fingerprint` der aktuellen
  Anfrage (Ausrüstung + Talente + Berufe) ein anderer ist.
- **Profile** (Companion 1.6.0, Addon 1.1.24.0): je Charakter beliebig
  viele benannte Ergebnisse, abgelegt in `sim_profiles.json` neben
  `sim_results.json` (`core/sim/profiles.py`); `results[key]` bleibt das
  Ergebnis, das gilt, und heißt jetzt **Standard**. Ein neuer Sim wird
  unter dem Namen auf der Seite gespeichert (Vorschlag: das Profil mit
  demselben `tfp`, sonst der Hauptbaum, bei Gleichnamigem mit anderen
  Talenten durchnummeriert – nie still überschrieben) und wird Standard.
  **Welches Profil im Spiel gilt, entscheidet das Addon nach den
  gelernten Talenten** (`SR.Result`): genau ein Profil mit passendem
  Talentabdruck → dieses; mehrere → der Standard, falls darunter, sonst
  das neueste; keines oder Talente unbekannt → der Standard. Der
  Talentabdruck eines Ergebnisses ist `tfp`, sonst der, den das Addon zur
  Anfrage gemerkt hat (`SavedData.sim[…].prints`). Dieselbe Regel steht
  in `profiles.for_request` (Spalte „Im Spiel“ der Seite). Bewusst kein
  Umschalten von Hand: es wäre der Schritt, den man vor dem Bosskampf
  vergisst. Ob Forever eine zweite Talentgruppe hat, ist offen – die
  Wahl nach Talenten gilt mit und ohne.

### Gegenstandswerte (Phase 3)

Damit Codex im Tooltip vergleichen kann, braucht es die Werte eines
Gegenstands **in genau den Einheiten der Gewichte**. Der Client gibt sie
auf Forever nicht verlässlich heraus (`GetItemStats`-Schlüssel nie
gelesen), raten ist verboten. Die Companion liefert sie deshalb aus
derselben Datenbank, mit der wowsims rechnet (`db.json` +
`leftover_db.json` des Servers, `core/sim/items.py`), als eine
Zeichenkette je Gegenstand:

```
"<Klassenmaske>|<Typ>|<Hand>|<Waffen-DPS>|<Zufallspunkte>|<Merkmale>|<Wert>=<Menge>,..."
```

- **Klassenmaske:** Bit `1 << Class` (wowsims: Krieger 1, Paladin 2,
  Jäger 3, Schurke 4, Priester 5, Schamane 7, Magier 8, Hexenmeister 9,
  Druide 11) für jede Klasse, die den Gegenstand tragen kann – Rüstungs-,
  Waffen- und Distanzart, Zweihand, Klassenliste nach
  `capabilities_auto_gen.ts` von wowsims.
- **Typ** `ItemType` (1 Kopf … 11 Finger, 12 Schmuck, 13 Waffe,
  14 Distanz), **Hand** `HandType` (1 Waffenhand, 2 Einhand,
  3 Schildhand, 4 Zweihand).
- **Waffen-DPS** ungerundet; zählt im Addon als `MainHandDps`,
  `OffHandDps` oder `RangedDps`, je nach Platz.
- **Zufallspunkte** (`randPropPoints`) nur bei Gegenständen mit
  Zufallssuffix; der Wert eines Suffixes ist wie in wowsims
  `round(Anteil × Punkte / 10000)` mit dem Anteil aus `suffixes`. Ein
  unbekanntes Suffix heißt im Tooltip „Zufallswerte unbekannt“, nie 0.
- **Merkmale:** `e` = Effekt (Proc, Benutzen), `s` = Teil eines Sets.
  Beides steckt in keinem Gewicht; Codex sagt „nicht bewertet“.
- **Werte** mit denselben Namen wie in `ep`.

Gegenstände ohne Werte, ohne DPS und ohne Zufallssuffix fehlen. Die
Companion legt die Tabelle für alle Klassen mit Ergebnis als
`sim_items.json` neben `sim_results.json` ab und schreibt ins Addon nur
die Gegenstände, deren Maske eine Klasse mit Ergebnis trifft – bei einem
Krieger ~520 KB Text, im Spiel etwa 2 MB Speicher, gelesen beim Laden in
unter 20 ms (gemessen mit `lua5.1`, nicht im Spiel). Ein Gegenstand, den
wowsims nicht kennt, bekommt **keine** Zeile im Tooltip.

**Erst ab Stufe 60, auf beiden Seiten** (Wunsch des Besitzers, Dezember
2026): das Addon fragt nur auf 60 und zeigt den Schalter in den
Einstellungen erst dort (`SE.SetEnabled` lehnt darunter und bei
unbekannter Stufe ab); die Seite „Sim“ der Companion listet nur
Charaktere mit bekannter Stufe ab 60 (`SimRequest.at_level`,
`SIM_LEVEL` in `core/sim/requests.py`) und ist ohne einen solchen
gesperrt – mit Erklärung, nicht leer. Rechnen lehnt `problems()` unter
60 und bei unbekannter Stufe ab.

**Was Codex daraus macht** (`modules/simresults.lua`): Summe Wert ×
Gewicht des Kandidaten gegen das Angelegte desselben Platzes (Ringe und
Schmuck gegen den schwächeren, Zweihand gegen Waffen- plus Schildhand),
Unsicherheit aus `se` über die Wertunterschiede. Unter zwei
Standardfehlern: „kein messbarer Unterschied“. Tanks: Bedrohung und
Überleben als zwei Zeilen aus `split`. Die Zeile nennt den Unterschied
als „Wert“ in Einheiten des Bezugswerts und darunter, woher er kommt
(je Wert die Menge, wie das Spiel sie nennt, und ihr Anteil; Wertungen
wie Trefferchance nur mit Anteil, weil wowsims sie in Punkten zählt und
das Spiel in Prozent) – „entspricht +11 Beweglichkeit“ las sich bei
einer Waffe ohne Beweglichkeit wie ein Wert des Gegenstands. Getrennt
nach „Dafür“ und „Dagegen“, dazu „Zählt nicht für deinen Schaden“ für
Werte, die sich ändern, aber unter 0,05 wiegen (sonst bleibt +22
Willenskraft aus dem Tooltip des Spiels unerklärt). Verglichen wird
gegen das Angelegte mit seinem Namen aus dem Client; eine Verzauberung
darauf zählt nicht mit (ihre Werte stehen nicht in `items`), und das
steht dabei. „Neuer Sim empfohlen“, sobald
drei Plätze andere Gegenstände tragen als in `gear` oder die Talente
nicht mehr die gesimten sind (Abdruck der Talente je Anfrage in
`SavedData.sim[...].prints`, höchstens 20).

### Bulk-Sim (Phase 4)

Gewichte kennen keine Effekte (Procs, Benutzen) und keine Setboni. Für
diese Lücke misst die Companion Gegenstände, die das Addon vorschlägt,
mit dem Bulk-Sim von wowsims (`/bulkSimAsync`, `BulkSimRequest`):
dieselbe Vorlage, derselbe Spieler, je Kandidat die gesimte Ausrüstung
mit genau einem anderen Gegenstand (`clear`: dieser Platz wird geleert –
Zweihand gegen Waffen- plus Schildhand).

**Was das Addon vorschlägt** (`SR.Candidates`, beim Abmelden und bei
jeder neuen Anfrage): aus Taschen und Auktionshaus (bekannter Preis) je
Platz zuerst den besten Gegenstand mit Effekt oder Setbonus, dann je Platz
den besten nach Gewichten, solange er nicht klar schlechter ist;
höchstens 16 (`SR.BULK_MAX` = `BULK_MAX` in `core/sim/build.py`).
Gegenstände mit Zufallswerten aus dem Auktionshaus fehlen: der Preis gilt
je Nummer, welche Werte dort liegen, weiß niemand. **Nur für Schaden**:
der Bulk-Sim ordnet nach DPS. Für Tanks (`split`) und Heiler (Bezug
Heilung) schickt das Addon keine Kandidaten, und die Companion misst
keine (`is_damage_template`), mit Hinweis am Ergebnis.

**Was zurückkommt:** `bulk["<Nummer>:<Suffix>"] = { slot, pct, se }` –
Unterschied zur gesimten Ausrüstung in **Prozent Schaden**, `se` aus
`paired_error_to_baseline` von wowsims (Standardfehler des Unterschieds
zweier Läufe mit denselben Zufallszahlen, daher eng: gemessen ±0,07 %
bei 3 Kandidaten in 10 s, Dezember 2026). Absolute DPS bleiben draußen.
Ein Kandidat, den wowsims nicht kennt, wird nicht gemessen und steht als
Hinweis am Ergebnis. Scheitert der Bulk-Sim, bleiben die Gewichte gültig.

**Was Codex daraus macht:** im Tooltip „Im Sim gemessen: +1,07 % Schaden
(±0,07) – mit Effekten und Setboni“, innerhalb von zwei `se` „kein
messbarer Unterschied“. Gemessen geht vor geschätzt, auch im Reiter
„Ausrüstung“ unten am Auktionshaus (`ui/simauction.lua`): der Charakter
mit seinen Plätzen, je Platz die Angebote, die an genau diesem Platz
besser sind, mit Höchstpreis je Platz (leer = kein Limit) und „nur
aktuelle Preise“; Klick sucht im Reiter „Kaufen“. Gemessen zählt dort
nur, wenn der Bulk-Sim es an diesem Platz gemessen hat. Ein Gegenstand mit Effekt, der in der Anfrage
steht, aber noch nicht gemessen ist: „der nächste Sim in der Companion
misst ihn mit“. Die Messung gilt für die gesimte Ausrüstung – nach
Wechseln steht sie unter „veraltet“ wie die Gewichte.

### Verzauberungen messen (Companion 1.9.0)

Reiter „Verzauberungen“ (`core/sim/enchants.py`, `core/sim/enchant_run.py`):
je angelegtem Gegenstand jede Verzauberung, die passt, im Bulk-Sim gegen
genau die getragene Ausrüstung, jede für sich, dazu „ohne“. Zur Wahl
steht, was die Hauptliste von wowsims führt und Phase 1 zuordnet; die
Resteliste (`leftover_db.json`) enthält Einträge ohne Fundort und bleibt
draußen. Geordnet wird nach Schaden oder Heilung, bei Tanks nach Wahl
nach Bedrohung oder erlittenem Schaden. Genauigkeit über
`sim_options.precision` statt über Durchläufe: Mit `rank_to_baseline`
rechnet wowsims sonst minutenlang weiter (gemessen: 100 Kandidaten 30 s
statt über 2 min, vier Kerne). Unter zwei Standardfehlern steht „kein
messbarer Unterschied“. Das Ergebnis bleibt in der Companion
(`sim_enchants.json`), **ins Addon geht nichts**.

### Taschen und Bank vergleichen (Companion 1.12.0)

Ansicht „Taschen“ (`gui/widgets/gear_view.py`): Der Spieler klickt Teile aus
`stock` an, die Companion rechnet jede Zusammenstellung daraus mit dem
Angelegten. Der Kern ist `core/sim/topgear.py`, der Ablauf
`core/sim/topgear_run.py`.

1. **Jede Änderung für sich**, bei Ringen, Schmuck und Waffen jedes Paar.
   Das ist die Rangliste je Platz.
2. **Alle Kombinationen.** Mehr als `LIMITS` (2 000, erlittener Schaden 700)
   sind es nie: Vorher fallen die einzeln schwächsten Möglichkeiten weg,
   Setteile zuletzt, und die Seite nennt die Zahl. Gemessen mit vier Kernen:
   1 000 Zusammenstellungen in 40 bis 60 s, erlittener Schaden dreimal so lang.

Regeln:

- „Einzigartig“, Zweihänder (leert die Schildhand), Beidhändigkeit und welche
  Rüstung die Klasse trägt kommen aus der Datenbank von wowsims und aus
  `dual`. Was wowsims nicht kennt, wird genannt und nicht gerechnet.
- Ein Teil ohne Verzauberung bekommt auf Wunsch die des Angelegten, wenn sie
  darauf passt (`carried`). Eigene Verzauberungen bleiben.
- Unter zwei Standardfehlern gibt es keinen Sieger. Bei gleichem Ergebnis
  steht die Zusammenstellung mit weniger Wechseln vorn.
- Das Ergebnis bleibt in der Companion (`sim_topgear.json`, je Charakter das
  letzte), **ins Addon geht nichts**. `stock` steht nicht im `fingerprint`.

### Wie die Companion rechnet (Phase 2)

1. **wowsims laden** (`core/sim/wowsims.py`): Release `v1.0.99` von
   github.com, Datei je System (`wowsimforever_{windows,linux,darwin}_{amd64,arm64}.zip`),
   Prüfsumme **fest im Code** (`CHECKSUMS`, aus `checksums.txt` des
   Releases) – stimmt sie nicht, wird nichts entpackt. Aus dem Archiv
   wird nur die Programmdatei genommen. Ablage:
   `<Datenordner>/wowsims/v1.0.99/`. Ein neuer Stand von wowsims ist eine
   neue Companion-Version, nie ein stilles Nachladen.
2. **Server starten**: `-host 127.0.0.1:<freier Port> -launch=false -nvc`,
   nur lokal, beendet nach jedem Sim.
3. **Vorlage wählen** (`core/sim/catalog.py`): aus
   `resources/wowsims/templates.json` (erzeugt von
   `scripts/import_wowsims.py` aus den Testkonfigurationen von wowsims:
   Begegnung, Buffs, Rotation, Verbrauchsgüter, Statliste). Die Talente
   der Anfrage (`definitionID → Rang`) werden über
   `resources/wowsims/talents.json` in den Talentstring von wowsims
   übersetzt; vorgewählt ist die Vorlage mit demselben Hauptbaum und dem
   geringsten Abstand. Der Spieler kann eine andere wählen, „allein“
   (ein Ziel, 60 s) oder Schlachtzug, und 2 000/5 000/20 000 Durchläufe.
   **Seit 1.5.0** heißen die Vorlagen nach dem, was sie einstellen
   (`Template.title`: Schwerpunkt – bei Specs über mehrere Bäume der
   Hauptbaum, „Jäger · Treffsicherheit“ –, Begleiter/Dämon aus den
   Klassenoptionen, dazu nur Zusätze, deren Bedeutung in wowsims
   nachgelesen ist – „turret“ = „bleibt auf Distanz“, siehe
   `EXTRA_LABELS`), nie nach den Testnamen von wowsims. **Nicht** mit der
   genauen Verteilung der Vorlage: neben der eigenen Skillung las sich
   „Treffsicherheit 46 · Überleben 5“ wie die eigene. Die steht als
   `Template.built_for` im Tooltip; unter der Auswahl steht, dass mit den
   Talenten aus dem Spiel gerechnet wird und die Vorlage nur Drehung,
   Begleiter und Kampf vorgibt. **Seit 1.5.0** steht beim Jäger kein Tier
   mehr im Namen („ohne Begleiter“ las sich, als rechne der Sim ohne das
   eigene Tier): Tier, Munition und Köcher kommen aus `hunter`
   (`core/sim/hunter.py`), daneben gibt es die Auswahl „Begleiter: wie im
   Spiel / ohne / mit …“; was genommen wird, steht unter der Auswahl und
   als `hunter.text` im Ergebnis und im Verlauf.
3a. **Kampf** (`core/sim/fight.py`, einzeln einstellbar seit 1.9.0):
   „Schlachtzug“ und „Allein“ nehmen den Kampf der Vorlage. „Eigener
   Kampf“ beginnt mit ihren Werten, „Dungeon“ mit gemessenen (35 s,
   Stufe 62: Mitte aus rund 64.000 besiegten Dungeonbossen in
   öffentlichen Berichten von Warcraft Logs Forever, Dezember 2026) und
   nur mit der eigenen Klasse. Jeder Buff und jeder Debuff ist einzeln
   wählbar (`core/sim/options.py`: Klasse, Platz, Rollen; Namen und
   Symbole aus dem Client, Ränge aus der Vorlage, sonst der höchste vom
   Lehrer), ebenso die Verbrauchsgüter – zur Wahl steht, was Vorlagen
   derselben Rolle verwenden. Tanks rechnen immer mit einem Ziel.
3b. **Schlachtzugbosse** (`core/sim/bosses.py`, seit 1.9.0): Onyxias Hort,
   Barrow Deeps, Hyjal Summit, je Boss oder „alle Bosse“. Dauer: Mitte der
   Siege in öffentlichen Berichten, die Zahl der Siege steht dabei; Namen
   wie in Codex (`data/raids.lua`). wowsims bildet **zwei** Bosse nach,
   Onyxia und Umbrinoth (`encounters` in seiner `db.json`). Für **Tanks**
   nimmt die Companion deren Schläge, Fähigkeiten und Heilmodell und
   gewichtet die Widerstände mit, die dort zählen (`FireResistance`,
   `ShadowResistance`; sie stehen dann in `ep`). Bei allen anderen Bossen
   steht als Hinweis dabei, dass nur Dauer und Stufe stimmen. Schaden und
   Heilung bekommen **kein** Gewicht für Widerstände: Die Fähigkeiten
   treffen dort nur den Tank, eine 0 wäre erfunden. Eine Pflichtzahl für
   Feuerwiderstand nennt keine Quelle, also auch die Companion nicht.
3c. **Gespeicherte Kämpfe** (`core/sim/fights.py`, `sim_fights` in der
   Konfiguration): je Charakter und Rolle, auch unter eigenem Namen. Ein
   Sim für einen Boss, einen Dungeon oder einen gespeicherten Kampf
   schlägt ein eigenes Profil vor („Schutz – Onyxia“) und ersetzt nie das
   übliche. Haben zwei Profile dieselben Talente, gilt im Spiel der
   Standard, und das ist der zuletzt gerechnete; die Seite sagt es.
   Das Ergebnis merkt sich den Kampf (`fight`, `fightText`, `custom` in
   `sim_results.json`); ins Addon geht davon nur der Titel, in Klammern
   der Boss, der gespeicherte Name oder die Art des Kampfes.
3d. **Unterstützung je Skillung** (`catalog.support`, seit 1.9.0): aus
   `LaunchStatus` von wowsims (`specs` in `resources/wowsims/options.json`)
   und den vorhandenen Vorlagen, nie von Hand. `none` = kein Sim, Start
   gesperrt; `near` = keine eigene Vorlage; `test` = nur Testeinstellungen;
   `early` = frühe Fassung; `full`. Mit einem neuen Stand von wowsims
   ändert sich die Einstufung beim Import von selbst.
4. **Anfrage bauen** (`core/sim/build.py`): Ausrüstung aus den
   Itemstrings (ID, Verzauberung, Zufallssuffix), Volk, Talente, die zwei
   höchsten Berufe. **Der Release-Server hat keine eigene
   Gegenstandsdatenbank**; die Anfrage trägt deshalb eine Teilmenge der
   Datenbank, die derselbe Server unter
   `/forever/assets/database/db.json` und `leftover_db.json` ausliefert
   (genutzte Gegenstände und Verzauberungen, Buff-Gegenstände der
   Vorlage, alle Zufallssuffixe, Verbrauchsgüter, Zaubereffekte – ohne
   die letzten beiden bricht wowsims ab). Was wowsims nicht kennt, fällt
   heraus und steht als Hinweis im Ergebnis.
5. **Rechnen**: `POST /statWeightsAsync?requestId=…`, dann
   `/asyncProgress` abfragen; Abbrechen über `/abortById`.
5a. **Schaden im Mittel** (seit 1.5.0): dieselbe Rechnung noch einmal als
   einfacher Sim (`/raidSimAsync`, `build.raid_request`), ohne Gewichte.
   Gemerkt werden Mittel und Standardfehler des Spielers (Schaden mit
   Begleiter, bei Heilern Heilung, bei Tanks auch Bedrohung und
   erlittener Schaden). Scheitert dieser Sim, fehlen die Werte – nie 0 –,
   und das Ergebnis sagt es; die Gewichte bleiben gültig.
6. **Merken und schreiben**: `sim_results.json`, danach
   `data/companion_sim.lua`.
7. **Verlauf** (`core/sim/history.py`, seit 1.5.0): jeder Lauf zusätzlich
   in `sim_history.json` im Ordner der Companion, höchstens 30 je
   Charakter – mit den Itemstrings, je Platz Name, Stufe, Verzauberung
   und Zufallswerte, wie wowsims sie kennt (englisch), den Talentrangen
   aus dem Spiel, Kampf und Mittelwerten. **Nichts davon geht ins Addon.**
   Ergebnisse von vor 1.5.0 stehen aus `sim_results.json` als Eintrag
   ohne Verzauberungen und Mittelwerte darin (`legacy`) und werden in den
   Verlauf geschrieben, wenn ein neuer Lauf sie ersetzt. Die Seite zeigt
   deutsche Gegenstandsnamen aus dem Bestand von WeintCodex
   (`WeintCodex_SavedData.inventory.names`, nur gelesen), sonst den Namen
   aus wowsims und sagt das. **Wiederholung**: ein älterer Lauf lässt sich
   mit seiner Ausrüstung und seinen Talenten, aber mit Vorlage, Kampf und
   Durchläufen von heute neu rechnen; so ein Lauf (`replayOf`) steht nur im
   Verlauf, `sim_results.json` und die Datei fürs Addon bleiben beim
   Ergebnis der angelegten Ausrüstung.
8. **Charakteransicht** (seit 1.5.0, neu in 1.8.0,
   `gui/widgets/paperdoll.py`): die Plätze wie im Charakterfenster um das
   Foto (Abschnitt *Foto*), ohne Foto um das Klassenwappen. Symbole
   liefert die Companion nicht aus: `resources/wowsims/names_de.json`
   nennt nur ihre Namen, das Bild kommt beim ersten Bedarf von Blizzards
   Bilderserver (`core/sim/icons.py`, abschaltbar) und wird gemerkt; ohne
   Bild steht der Anfangsbuchstabe. Den Symbolnamen nennt wowsims, wo
   nicht (neue Gegenstände) die Tabellen des Clients (1.8.2).
   **Welche Ausrüstung** (1.8.2): beim neuesten Lauf und beim Lauf, der im
   Spiel steht, die *bereitgelegte* aus der Anfrage (`history.worn_rows`),
   Gewechseltes mit „neu“; Werte und Schaden bleiben die des Laufs, und die
   Seite sagt das. Nur ein im Verlauf gewählter älterer Lauf zeigt seine
   eigene Ausrüstung. `unknown`-Plätze zeigen „nicht geladen“, nie „leer“.
   Die Werte rechnet wowsims (`/computeStats`, gemerkt als
   `stats` im Verlauf): „ohne Buffs“ = nach Ausrüstung und Talenten,
   „im Kampf“ = mit Buffs und Verbrauchsgütern des gewählten Kampfs;
   Prozente gibt wowsims nur im Kampf. Je Platz steht der Wert nach den
   Gewichten dieses Laufs mit Rechenweg im Tooltip (`core/sim/value.py`,
   dieselbe Rechnung wie `SR.Score` im Addon: Menge × Gewicht, Suffix wie
   wowsims, Waffen-DPS nur an Waffenplätzen; Verzauberung, Effekte und
   Setboni nicht mitgerechnet – das steht dabei). Ein Gegenstand, den die
   Werttabelle nicht kennt, hat keinen Wert, keine 0.
9. **Talente** (seit 1.5.0, `core/sim/talents.py`,
   `gui/widgets/talenttree.py`): die drei Bäume eines Laufs mit Lage und
   Voraussetzungen aus wowsims (`layout` in `resources/wowsims/talents.json`,
   erzeugt von `scripts/import_wowsims.py`), Namen aus `talentInfo`.
   Punkte lassen sich setzen und nehmen, nach den Regeln des Spiels (je
   Reihe 5 Punkte mehr im Baum, Voraussetzung auf Höchstrang, 51 Punkte;
   dieselbe Prüfung wie `findBrokenTalents` in wowsims – jede Vorlage hält
   sie, ein Test prüft das). **„Mit diesen Talenten simmen“** rechnet mit
   der Ausrüstung des gewählten Laufs (sonst der angelegten) und den
   geänderten Talenten; „Automatisch“ wählt die Vorlage nach den neuen
   Talenten (andere Drehung, anderer Begleiter). Der Lauf steht als
   „Eigene Talente“ (`label`, `replayOf`) nur im Verlauf, nie im Spiel,
   mit dem Unterschied zum Ausgangslauf: unter zwei Standardfehlern der
   Differenz „kein messbarer Unterschied“.
10. **Fähigkeiten und Ablauf** (seit 1.8.0, `core/sim/casts.py`): zwei
   Quellen, nie vermischt. `abilities` im Verlauf sind die Mittelwerte
   aller Durchläufe aus dem normalen Lauf. `casts` ist das Protokoll
   **eines** Kampfes aus einem zusätzlichen Durchgang mit
   `debug_first_iteration`; die Seite nennt ihn Beispiel und schreibt
   seinen Schaden neben das Mittel. Scheitert der zusätzliche Durchgang,
   fehlt nur der Ablauf. Heiler (`ratios` nur Heilung) werden überall an
   der Heilung gezeigt (`measured_by` in `gui/pages/sim.py`); der Sim zählt
   Überheilung mit. Beides steht nur im Verlauf, nie im Rückweg fürs
   Addon, und nur Schlüssel (`s14266`, `i12662`, `main`, `off`, `shoot`).
   Deutsche Namen nennt `core/sim/names.py` aus
   `resources/wowsims/names_de.json`, **erzeugt** von
   `scripts/import_client_names.py` aus den Tabellen des Clients; ohne
   Übersetzung im Client steht der englische Name, ohne Namen die Nummer.
   Vorlagen mit Waffenwechsel rechnen ohne ihn, mit Hinweis: die zweite
   Waffe steht nicht in der Anfrage, und wowsims bricht sonst ab.

## Grenzen, die auch Phase 2–4 nicht aufheben

- **Skillungen ohne Sim** (Dezember 2026: Wiederherstellung bei Druide und
  Schamane, dafür hat wowsims nur den Gearplaner): Codex und Companion
  nennen sie aus `support`, statt zu raten; steht in der Datei nichts,
  nennt Codex keine.
- **Tanks** sind ein Mix aus Bedrohung und Überleben – mit den
  Verhältnissen von wowsims, nicht mit eigenen (siehe oben).
- **Vorlagen sind Annahmen über den Kampf** (Buffs, Begegnung, Dauer).
  Sie kommen aus den Testkonfigurationen von wowsims und stehen mit ihrem
  Namen am Ergebnis; Gewichte gelten für diese Vorlage, nicht für jeden
  Kampf.
- **Unter Stufe 60** rechnet wowsims nicht. Beim Leveln gibt es deshalb
  keine Gewichte aus dem Sim, und Codex erfindet keine.
