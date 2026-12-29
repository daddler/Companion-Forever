# Rezeptbücher von Blizzard: Vertrag zwischen Bot, Companion und Addon

Der Berufslink im Chat öffnet sich in Forever nur zwischen Charakteren mit
derselben internen Serverkennung (`Player-<ID>-…`), und kein Addon kommt daran
vorbei. Blizzards Web-Schnittstelle nennt die gelernten Rezepte jedes
Charakters ab Stufe 10 – auch ohne Addon. Der Bot liest sie, die Companion
legt sie dem Addon hin.

| Seite | Datei |
|-------|-------|
| Bot, Zugang zu Blizzard | `services/blizzard_api.py` |
| Bot, Bestand und Nachschlagen | `services/guild_recipes.py`, `recipe_watch` in `bot.py` |
| Bot, Nummern der Rezepte | `data/recipe_ids.json`, **erzeugt** von `scripts/import_recipe_ids.py` |
| Bot, Endpunkte | `services/sync_server.py` (`companion_guild_recipes`, `companion_recipe_book`) |
| Bot, Discord | `services/profession_board.py` (*Rezept suchen*, *Rezeptbuch öffnen*) |
| Companion | `core/guild_recipes.py`, Reiter *Rezeptbücher* `gui/pages/recipe_books.py` |
| Addon | `data/companion_guild.lua` (leer ausgeliefert), gelesen in `modules/guildbooks.lua`, gezeigt in `modules/proftools.lua` |

## Zugang

`BLIZZARD_CLIENT_ID` und `BLIZZARD_CLIENT_SECRET` stehen **nur in der Umgebung
des Bots**. Weder Companion noch Addon kennen sie – Blizzards Bedingungen
verbieten, das Secret weiterzugeben. Ohne Zugang antwortet der Bot dauerhaft
`idle`, und nur diese Funktion fehlt.

## Blizzard → Bot

Blizzard beschreibt Forever dort nicht; nachgeprüft im Dezember 2026 (EU):
Namensraum `profile-forever-eu`, kein Realm, Pfadname `vorname-nachname`.

- `/data/wow/guild/{gilde}/roster`, dann je Mitglied ab Stufe 10
  `/profile/wow/character/{name}/professions` – **nacheinander** (rund 140
  Abrufe, eine halbe Minute), alle drei Stunden.
- `known_recipes[].id` ist **nicht** die Zaubernummer, sondern die `ID` der
  Client-Tabelle `SkillLineAbility`. Der Bot rechnet um; danach kennen alle
  Seiten nur noch Zaubernummern. Unbekannte Nummern (die Fertigkeit selbst
  oder ein Rezept eines neueren Builds) fallen weg.
- Stand (`at`) = `Last-Modified` der Antwort, also etwa das letzte Ausloggen.
- 404 heißt „Blizzard nennt ihn nicht“, **nicht** „0 Rezepte“: er fehlt.
- Gespeichert wird nur im Speicher, höchstens 30 Tage.

## Bot → Companion

```
GET /companion/guild-recipes?stamp=<letzter Stempel>
Authorization: Bearer <companion_token>
→ {"status": "idle"}                          noch nichts geladen / kein Zugang
→ {"status": "unchanged", "stamp": n, "updated_at": t}
→ {"status": "ok", "guild": "…", "stamp": n, "updated_at": t,
   "members": [{"name": "Laramos Runenstein", "level": 60, "class": "PRIEST",
                "at": 1798555800,
                "professions": {"enchanting": {"rank": 300, "max": 300,
                                               "recipes": [7418, …]}}}],
   "names": {"7418": "Armschiene - Schwache Gesundheit"}}

GET /companion/recipe-book?name=Vorname Nachname
→ {"status": "ok", "member": {…wie oben…}, "names": {…}}
→ {"status": "not_found"}
400 kein voller Name · 429 zu viele Anfragen · 502 Blizzard antwortet nicht ·
503 kein Zugang · 401 wie überall (companion-auth.md)
```

`rank`/`max` können `null` sein (unbekannt). Berufsschlüssel sind die von Codex
(`P.PROFS` in `data/professions.lua`). `stamp` ändert sich nur mit dem Inhalt.

## Companion → Addon

`data/companion_guild.lua`, als ganzer Stand geschrieben (erst daneben, dann
umbenannt) und bei jedem Takt mit der Datei verglichen: ein Addon-Update legt
die leere darüber. Fehlt die Datei, ist das Addon zu alt und es wird **keine**
angelegt. Im Spiel gilt der Stand nach dem nächsten Einloggen oder `/reload`.

```lua
WeintCodex_CompanionGuild = {
v=1,at=1798555800,guild="Bis einer weint",
people={
{n="Laramos Runenstein",l=60,c="PRIEST",at=1798555800,g=true,
 p={{"enchanting",300,300,"7418 7420 …"}}},
},
}
```

`g=false`: nachgeschlagen, nicht in der Gilde; `f` ist dann die Zeit des Abrufs
(für die Gilde gilt `at` ganz oben). Rezepte als Text, weil das Addon
sie erst auseinandernimmt, wenn jemand das Buch ansieht. Namen stehen nicht
darin – die kennt der Client.

## Regeln

- Quelle nennen: „Quelle: Blizzard“ und der Stand auf jeder Fläche.
- Nichts älter als 30 Tage zeigen – im Bot, in der Companion, im Addon.
- Das Addon schickt diese Bücher **nicht** weiter (keine neue Nachricht nach
  außen ohne ausdrücklichen Wunsch): wer sie im Spiel sehen will, braucht die
  Companion. Im Discord geht es ohne.
