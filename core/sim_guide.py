"""
Die Sim-Anleitung: Texte und „Dein Stand“ (ohne Qt).

Wunsch des Besitzers (Dezember 2026): wer auf Stufe 60 ist oder sie
erreicht, bekommt einmal eine bebilderte Einweisung in den Sim - im Spiel
und hier - und findet sie danach jederzeit wieder.

Dieselbe Anleitung hat WeintCodex aus Sicht des Spiels
(`modules/simguide.lua`); hier steht die Seite der Companion im
Vordergrund. Die Bilder sind ein Satz für beide, gebaut in
`Codex-Forever/.github/scripts/make_simguide.py` - die Zahlen im Text
sind die Marken im Bild.

Das Fenster dazu ist `gui/dialogs/sim_guide.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from core.sim.requests import SIM_LEVEL

# Steigt sie, bekommen alle die Anleitung noch einmal.
EDITION = 1

EDITION_KEY = "sim_guide_edition"


@dataclass(frozen=True)
class GuideRow:
    """Eine Zeile. `mark` ist die Marke im Bild, `question` nur auf der Hilfeseite."""

    text: str

    mark: int = 0

    question: str = ""


@dataclass(frozen=True)
class GuideStep:

    key: str

    nav: str

    title: str

    rows: tuple[GuideRow, ...]

    image: str = ""


@dataclass(frozen=True)
class GuideCheck:
    """`state`: True erledigt, False fehlt, None unbekannt - nie dasselbe."""

    label: str

    state: bool | None

    text: str

    step: str


R = GuideRow


def _q(question: str, text: str) -> GuideRow:

    return GuideRow(text, question=question)


def text_of(row: GuideRow) -> str:
    """
    Der Text einer Zeile mit dem, was der geladene Stand von wowsims kann.

    Welche Skillung keinen Sim hat, steht nie fest im Text (Wunsch: „das
    muss intelligent sein“): core/sim/catalog.py liest es aus den Vorlagen.
    """

    if "{ohne_sim}" not in row.text:
        return row.text
    from core.sim import catalog

    names = catalog.without_sim()
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " und " + names[-1] if names else ""
    return row.text.replace("{ohne_sim}", f" Noch keinen Sim gibt es für {listed}." if listed else "")


STEPS: tuple[GuideStep, ...] = (

    GuideStep(
        "ziel", "Worum es geht", "Welcher Gegenstand bringt dir mehr?",
        (
            R("Ein Sim spielt deinen Kampf tausende Male durch. Danach steht fest, was dir jeder "
              "Wert wirklich bringt, und WeintCodex sagt es dir im Spiel direkt am Gegenstand."),
            R("Im Spiel legst du deinen Charakter bereit.", 1),
            R("Hier in der Companion startest du den Sim.", 2),
            R("Zurück im Spiel steht an jedem Teil, ob es besser ist als dein angelegtes.", 3),
            R("Tanks bekommen Bedrohung und Überleben, Heiler ihre Heilung.{ohne_sim}"),
        ),
        "kreislauf",
    ),

    GuideStep(
        "bereitlegen", "1 · Bereitlegen", "Schritt 1: Im Spiel bereitlegen",
        (
            R("Klick auf **Bereitlegen & neu laden**. Das Fenster kommt im Spiel von selbst, "
              "sobald sich ein neuer Sim lohnt.", 1),
            R("Oder öffne es jederzeit selbst: auf der Seite *Charakter* mit **Sim bereitlegen** oder mit "
              "**/wc sim bereit**.", 2),
            R("Beim allerersten Mal schaltest du die Sim-Anfrage für den Charakter ein: Mit "
              "**/wc sim hilfe** öffnet sich im Spiel dieselbe Anleitung mit einem Knopf dafür."),
            R("Das Neuladen muss sein: Erst dabei schreibt das Spiel deine Daten in die Datei, die "
              "die Companion liest. Etwa zehn Sekunden später ist dein Charakter hier."),
        ),
        "bereitlegen",
    ),

    GuideStep(
        "rechnen", "2 · Rechnen", "Schritt 2: Den Sim starten",
        (
            R("**Vorlage:** „Automatisch“ nimmt die, die deinen Talenten am nächsten kommt.", 1),
            R("**Kampf:** Schlachtzug, ein bestimmter Boss, Dungeon, allein oder ein eigener. „Kampf anpassen“ zeigt Gruppe und Buffs.", 2),
            R("**Durchläufe:** 5.000 reichen meistens. Mehr ist genauer und dauert länger.", 3),
            R("**Sim starten.** Beim ersten Mal lädt die Companion dafür das Rechenprogramm "
              "wowsims herunter.", 4),
            R("Unter *Einstellungen* kannst du festlegen, dass bereitgelegte Sims sofort von "
              "selbst rechnen."),
        ),
        "starten",
    ),

    GuideStep(
        "ergebnis", "Ergebnis lesen", "Was das Ergebnis dir sagt",
        (
            R("Dein Schaden pro Sekunde und der Unterschied zum Lauf davor. „Steht im Spiel“ heißt: "
              "Dieses Ergebnis bekommt WeintCodex.", 1),
            R("Die Ansichten: *Fähigkeiten* zeigt, woher dein Schaden kommt, *Ablauf* einen "
              "Beispielkampf, *Verlauf* deine früheren Läufe.", 2),
            R("Die Zahl an jedem Platz sagt, wie viel dir dieses Teil bringt. Ein kurzer Balken ist "
              "ein guter Ort für das nächste Upgrade.", 3),
            R("Ein Bild deines Charakters in der Mitte? Im Spiel **/wc foto** eingeben."),
        ),
        "ergebnis",
    ),

    GuideStep(
        "gewichte", "Gewichte verstehen", "Welcher Wert wie viel bringt",
        (
            R("Je länger der Balken, desto mehr bringt dir **ein** Punkt davon. Achte auf die "
              "Einheit: Bei „je 1 %“ zählt ein ganzes Prozent.", 1),
            R("Alles wird in einem Bezugswert gemessen, hier Beweglichkeit. 0,45 heißt: Ein Punkt "
              "bringt knapp halb so viel.", 2),
            R("Das ± ist die Unsicherheit. Liegen zwei Werte näher beieinander, sagt der Sim nicht, "
              "welcher besser ist. Mehr Durchläufe machen sie kleiner."),
            R("Die Gewichte gelten für deine Ausrüstung und deine Talente von heute, nicht für "
              "jeden deiner Klasse."),
        ),
        "gewichte",
    ),

    GuideStep(
        "vergleichen", "3 · Vergleichen", "Schritt 3: Zurück ins Spiel",
        (
            R("Nach dem Sim im Spiel einmal **/reload**. Danach steht der Vergleich an jedem Teil, "
              "das du tragen kannst."),
            R("Besser, schlechter oder kein messbarer Unterschied.", 1),
            R("Warum: Diese Werte sprechen dafür, diese dagegen, und diese zählen nicht.", 2),
            R("**„Im Sim gemessen“** ist am genauesten: Das Teil wurde mit Effekten und Setboni "
              "durchgerechnet. Das gibt es für Schaden, nicht für Tanks und Heiler.", 3),
        ),
        "tooltip",
    ),

    GuideStep(
        "taschen", "Taschen vergleichen", "Welche Teile aus deinen Taschen sind die besten?",
        (
            R("Öffne im Spiel einmal deine Bank und klick danach auf **Sim bereitlegen**. Sonst fehlen die "
              "Teile von dort.", 1),
            R("Hier auf der Seite *Sim* den Reiter **Taschen** wählen und anklicken, was du vergleichen willst.", 2),
            R("**Auswahl simmen** rechnet jede Kombination mit dem, was du trägst, samt Effekten und Setboni. "
              "Viele Teile auf einmal dauern länger.", 3),
            R("Oben steht deine beste Ausrüstung, darunter das beste Teil für jeden Platz.", 4),
        ),
        "taschen",
    ),

    GuideStep(
        "auktion", "Auktionshaus", "Bessere Teile im Auktionshaus finden",
        (
            R("Unten am Auktionshaus gibt es im Spiel den Reiter **Ausrüstung**, sobald dein erster "
              "Sim dort angekommen ist.", 1),
            R("Klick auf einen Platz. Die grüne Zahl sagt, wie viele bessere Teile angeboten "
              "werden.", 2),
            R("Klick auf ein Angebot: WeintCodex sucht es im Reiter „Kaufen“.", 3),
            R("Dafür braucht WeintCodex Preise. Scanne das Auktionshaus also vorher einmal."),
        ),
        "auktion",
    ),

    GuideStep(
        "neu", "Wann neu rechnen?", "Wann sich ein neuer Sim lohnt",
        (
            R("WeintCodex meldet sich im Spiel von selbst. Hier steht dann eine Zahl am Eintrag "
              "*Sim* in der Navigation."),
            R("**Zwei Skillungen?** Speichere unter *Einstellungen* für jede ein eigenes Profil. Im "
              "Spiel gilt immer das, das zu deinen gelernten Talenten passt."),
            R("**Bosse:** Ein Sim für Onyxia oder einen gespeicherten Kampf bekommt ein eigenes Profil. "
              "Bei gleichen Talenten gilt im Spiel das zuletzt gerechnete."),
            R("**Verzauberungen:** Der Reiter „Verzauberungen“ misst, welche dir am meisten bringt."),
            R("**Jäger:** Auch ein anderes Tier, andere Munition oder ein anderer Köcher ändern das "
              "Ergebnis."),
        ),
        "neu",
    ),

    GuideStep(
        "hilfe", "Wenn etwas hakt", "Wenn etwas nicht klappt",
        (
            _q("Mein Charakter fehlt hier.",
               "Ist die Sim-Anfrage für ihn eingeschaltet? Im Spiel /wc sim an, dann /reload."),
            _q("Mein neues Teil fehlt.",
               "Das Spiel speichert nur beim Neuladen und Ausloggen. Also /reload und etwa zehn "
               "Sekunden warten."),
            _q("Unter „Taschen“ fehlen Teile aus meiner Bank.",
               "Öffne die Bank im Spiel einmal mit diesem Charakter und leg den Sim neu bereit."),
            _q("Der Sim startet nicht oder bricht ab.",
               "Die Zeile unter den Knöpfen nennt den Grund. Beim ersten Mal braucht die Companion "
               "Internet, um wowsims zu laden. Manche Virenscanner halten das auf."),
            _q("Im Spiel steht nichts vom Sim.",
               "Nach dem Rechnen einmal /reload. Verglichen wird nur, was deine Klasse trägt und "
               "was wowsims kennt."),
            _q("Im Spiel steht „veraltet“.",
               "Du trägst anderes als beim letzten Sim. Die Vergleiche bleiben ein Anhalt, ein "
               "neuer Sim macht sie wieder genau."),
            _q("Im Kampf mache ich weniger Schaden als im Sim.",
               "Das ist normal. Der Sim rechnet mit allen Buffs der Vorlage und macht keine Fehler. "
               "Nutze ihn zum Vergleichen, nicht als Ziel."),
            _q("Wo finde ich diese Anleitung wieder?",
               "Auf der Seite Sim oben rechts und unter Einstellungen → Allgemein. Im Spiel mit "
               "/wc sim hilfe."),
        ),
    ),
)


def at_level(data, sheets=None) -> list[str]:
    """
    Namen aller Charaktere, die **sicher** auf Stufe 60 sind.

    Zwei Quellen: die Sim-Anfragen (dort steht nur, wer im Spiel schon
    entschieden hat) und die gemeldeten Charaktere
    (`CharacterStore.own_characters()`). Gerade wer noch nie etwas vom
    Sim gehört hat, steht nur in der zweiten. Eine fehlende Stufe zählt
    hier nicht als 60.
    """

    out = {req.key: req.name for req in getattr(data, "characters", None) or [] if req.at_level}

    for sheet in sheets or []:

        level, name = sheet.get("level"), str(sheet.get("name") or "")

        if name and isinstance(level, int) and level >= SIM_LEVEL:
            out.setdefault(f"{name}-{sheet.get('realm') or ''}", name)

    # Derselbe Charakter kann den Realm verschieden geschrieben haben.
    return sorted(set(out.values()))


def sheets_of(manager) -> list[dict]:

    store = getattr(manager, "characters", None)

    return list(store.own_characters()) if hasattr(store, "own_characters") else []


def pending(config, names) -> bool:
    """Steht die Anleitung noch aus? Nur mit einem Charakter auf Stufe 60."""

    try:
        seen = int((getattr(config, "data", None) or {}).get(EDITION_KEY) or 0)
    except (TypeError, ValueError):
        seen = 0

    return seen < EDITION and bool(names)


def _day(at) -> str:

    try:
        return datetime.fromtimestamp(int(at)).strftime("%d.%m.")
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def checks(wow_path, data, sheets=None) -> list[GuideCheck]:
    """
    „Dein Stand“. Gezeigt wird je Zeile der am weitesten gekommene
    Charakter - die Liste fragt „kann es losgehen?“, nicht „für wen?“.
    """

    from core.sim import service

    out = [GuideCheck("Spielordner", bool(wow_path), "gefunden" if wow_path else "fehlt", "hilfe")]

    characters = list(getattr(data, "characters", None) or [])

    names = at_level(data, sheets)

    if names:
        out.append(GuideCheck("Stufe 60", True, names[0] if len(names) == 1 else str(len(names)), "ziel"))
    else:
        # Nicht „fehlt“: das Addon hat bisher keinen 60er genannt.
        out.append(GuideCheck("Stufe 60", None, "keiner bekannt", "ziel"))

    ready = [req for req in characters if req.at_level and req.enabled is True and not req.problems()]

    out.append(GuideCheck("Bereitgelegt", bool(ready),
                          (_day(max(req.updated or 0 for req in ready)) or "ja") if ready else "noch nicht",
                          "bereitlegen"))

    store = getattr(data, "store", None) or {}

    done = [(req, store[req.key]) for req in ready if store.get(req.key)]

    if not done:
        out.append(GuideCheck("Gerechnet", False, "noch nicht", "rechnen"))
    elif all(service.stale(req, rec) for req, rec in done):
        out.append(GuideCheck("Gerechnet", False, "veraltet", "neu"))
    else:
        fresh = [rec for req, rec in done if not service.stale(req, rec)]
        out.append(GuideCheck("Gerechnet", True, _day(max(rec.get("at") or 0 for rec in fresh)) or "ja", "ergebnis"))

    return out
