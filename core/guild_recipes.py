"""
Rezeptbücher der Gilde - vom Bot holen, merken, ans Addon geben.

Der Bot liest die gelernten Rezepte der ganzen Gilde bei Blizzard (auch von
Spielern ohne Addon) und schlägt auf Wunsch einen beliebigen Charakter nach.
Vertrag: `docs/guild-recipes-bridge.md`.

* **Merken.** `guild_recipes.json` im Cache-Ordner: die Gilde und die
  nachgeschlagenen Bücher. Nichts davon wird älter als 30 Tage (Grenze in
  Blizzards Bedingungen).
* **Zurückgeben.** `data/companion_guild.lua` im Addon-Ordner, wie
  `companion_sim.lua`: erst schreiben, dann umbenennen. Verglichen wird mit
  der Datei - ein Addon-Update legt die leere darüber, beim nächsten Takt
  steht der Stand wieder da. Im Spiel kommt er nach Einloggen oder /reload an.

`unknown ≠ 0`: eine Fertigkeit, die Blizzard nicht nennt, bleibt `None`; wen
Blizzard nicht kennt, der fehlt - er hat nicht "0 Rezepte".
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from core.backend_config import BOT_BASE_URL
from core.discord_account import DiscordAccountStore
from core.lua_table import quote_lua_string
from core.paths import Paths


FILE_NAME = "companion_guild.lua"

CONTRACT_VERSION = 1

REFRESH_SECONDS = 1800

# Der Bot lädt nach einem Neustart erst selbst (rund eine halbe Minute).
IDLE_SECONDS = 120

TIMEOUT = 40

KEEP_SECONDS = 30 * 86400

MAX_BOOKS = 40

PROFESSION_NAMES = {
    "alchemy": "Alchemie",
    "blacksmithing": "Schmiedekunst",
    "enchanting": "Verzauberkunst",
    "engineering": "Ingenieurskunst",
    "leatherworking": "Lederverarbeitung",
    "tailoring": "Schneiderei",
    "mining": "Bergbau",
    "herbalism": "Kräuterkunde",
    "skinning": "Kürschnerei",
    "cooking": "Kochkunst",
    "first-aid": "Erste Hilfe",
    "fishing": "Angeln",
}

CLASS_NAMES = {
    "WARRIOR": "Krieger", "PALADIN": "Paladin", "HUNTER": "Jäger",
    "ROGUE": "Schurke", "PRIEST": "Priester", "SHAMAN": "Schamane",
    "MAGE": "Magier", "WARLOCK": "Hexenmeister", "DRUID": "Druide",
}

HEADER = """--------------------------------------------------
-- WeintCodex :: Rezeptbücher von der Companion
--
-- DIESE DATEI SCHREIBT DIE COMPANION. Von Hand geändert wird sie beim
-- nächsten Schreiben wieder überschrieben. Vertrag:
-- docs/guild-recipes-bridge.md in Companion-Forever. Quelle: Blizzard.
--------------------------------------------------
"""


# --------------------------------------------------
# Daten (rein)
# --------------------------------------------------

@dataclass(frozen=True)
class Book:

    key: str

    rank: int | None

    max: int | None

    recipes: tuple

    @property
    def name(self) -> str:
        return PROFESSION_NAMES[self.key]

    @property
    def rank_text(self) -> str:

        if self.rank is None:
            return "unbekannt"

        return f"{self.rank} / {self.max}" if self.max else str(self.rank)


@dataclass(frozen=True)
class Person:

    name: str

    level: int | None

    class_token: str

    at: int

    books: tuple

    in_guild: bool = True

    # Wann nachgeschlagen (nur außerhalb der Gilde, sonst 0).
    fetched: int = 0

    @property
    def label(self) -> str:

        bits = [str(self.level) if self.level else "", CLASS_NAMES.get(self.class_token, "")]

        extra = " ".join(b for b in bits if b)

        return f"{self.name} ({extra})" if extra else self.name


@dataclass
class GuildRecipes:

    guild: str = ""

    updated_at: int = 0

    people: tuple = ()

    names: dict = field(default_factory=dict)

    def recipe_name(self, spell: int) -> str:
        return self.names.get(spell) or f"Rezept {spell}"

    def find(self, query: str) -> list:
        """[(Person, passende Rezepte oder None)] - None heißt: der Name passt."""

        text = " ".join((query or "").lower().split())

        out = []

        for person in self.people:

            if text in person.name.lower():
                out.append((person, None))
                continue

            hits = {
                spell for book in person.books for spell in book.recipes
                if len(text) >= 3 and text in self.names.get(spell, "").lower()
            }

            if hits:
                out.append((person, hits))

        return out


def _int(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def parse_person(row, in_guild: bool, fetched: int = 0) -> Person | None:

    if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row["name"].strip():
        return None

    books = []

    professions = row.get("professions")

    for key, prof in (professions.items() if isinstance(professions, dict) else ()):

        if key not in PROFESSION_NAMES or not isinstance(prof, dict):
            continue

        recipes = tuple(sorted({s for s in prof.get("recipes") or [] if _int(s) and s > 0}))

        books.append(Book(key, _int(prof.get("rank")), _int(prof.get("max")), recipes))

    order = list(PROFESSION_NAMES)

    books.sort(key=lambda b: order.index(b.key))

    token = row.get("class")

    return Person(
        name=row["name"].strip()[:60],
        level=_int(row.get("level")),
        class_token=token if token in CLASS_NAMES else "",
        at=_int(row.get("at")) or 0,
        books=tuple(books),
        in_guild=in_guild,
        fetched=fetched,
    )


def _names(raw) -> dict:

    out = {}

    for key, name in (raw.items() if isinstance(raw, dict) else ()):
        if str(key).isdigit() and isinstance(name, str):
            out[int(key)] = name

    return out


def build(store: dict, now: float | None = None) -> GuildRecipes:
    """Aus dem gemerkten Stand - ohne alles, was älter als 30 Tage ist."""

    now = time.time() if now is None else now

    guild = store.get("guild") if isinstance(store.get("guild"), dict) else {}

    if now - (_int(guild.get("updated_at")) or 0) > KEEP_SECONDS:
        guild = {}

    people = [p for p in (parse_person(r, True) for r in guild.get("members") or []) if p]

    names = _names(guild.get("names"))

    known = {p.name.lower() for p in people}

    for book in (store.get("books") or {}).values():

        if not isinstance(book, dict) or now - (book.get("fetched_at") or 0) > KEEP_SECONDS:
            continue

        person = parse_person(book.get("member"), False, _int(book.get("fetched_at")) or 0)

        if person is None or person.name.lower() in known:
            continue

        people.append(person)

        for spell, name in _names(book.get("names")).items():
            names.setdefault(spell, name)

    people.sort(key=lambda p: (not p.in_guild, p.name.lower()))

    return GuildRecipes(
        guild=str(guild.get("guild") or ""),
        updated_at=_int(guild.get("updated_at")) or 0,
        people=tuple(people),
        names=names,
    )


def render(data: GuildRecipes) -> str:
    """Die Lua-Datei. Nur Nummern - Namen nennt im Spiel der Client selbst."""

    def number(value):
        return "nil" if value is None else str(int(value))

    lines = [
        HEADER,
        "WeintCodex_CompanionGuild = {",
        f"v={CONTRACT_VERSION},at={number(data.updated_at)},guild={quote_lua_string(data.guild)},",
        "people={",
    ]

    for person in data.people:

        profs = ",".join(
            "{" + ",".join((
                quote_lua_string(book.key), number(book.rank), number(book.max),
                quote_lua_string(" ".join(str(s) for s in book.recipes)),
            )) + "}"
            for book in person.books
        )

        lines.append(
            f"{{n={quote_lua_string(person.name)},l={number(person.level)},"
            f"c={quote_lua_string(person.class_token)},at={number(person.at)},"
            + ("g=true," if person.in_guild else f"g=false,f={person.fetched},")
            + f"p={{{profs}}}}},"
        )

    lines += ["},", "}", ""]

    return "\n".join(lines)


def write_addon_file(addon_path, content: str) -> bool:
    """True, wenn danach der aktuelle Stand im Addon-Ordner liegt."""

    if not addon_path:
        return False

    target = Path(addon_path) / "data" / FILE_NAME

    #
    # Ein älteres Addon lädt die Datei nicht (sie steht nicht in seiner
    # .toc) - dort legen wir keine ab.
    #

    if not target.is_file():
        return False

    try:
        if target.read_text(encoding="utf-8") == content:
            return True
    except (OSError, UnicodeDecodeError):
        pass

    temporary = target.with_suffix(".lua.tmp")

    try:
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, target)
    except OSError:
        try:
            temporary.unlink()
        except OSError:
            pass
        return False

    return True


# --------------------------------------------------
# Abgleich
# --------------------------------------------------

class GuildRecipeSync:

    def __init__(self, manager, path: Path | None = None):

        self.manager = manager

        self.account_store = DiscordAccountStore()

        self._path = path

        self._lock = threading.RLock()

        self._store: dict | None = None

        self._content = ""

        self._written = None

        self._next_fetch = 0.0

        self._data = GuildRecipes()

        # Warum nichts da ist: "", "login", "bot" (alter Stand oder ohne Zugang)
        self.reason = ""

    # --------------------------------------------------

    @property
    def data(self) -> GuildRecipes:

        self._load()

        return self._data

    def path(self) -> Path:
        return self._path or Paths.cache() / "guild_recipes.json"

    def _load(self):

        with self._lock:

            if self._store is not None:
                return

            try:
                store = json.loads(self.path().read_text(encoding="utf-8"))
            except (OSError, ValueError):
                store = {}

            self._store = store if isinstance(store, dict) else {}

            self._rebuild()

    def _rebuild(self):

        self._data = build(self._store)

        self._content = render(self._data)

        self._written = None

    def _save(self):

        target = self.path()

        temporary = target.with_suffix(".tmp")

        try:
            temporary.write_text(json.dumps(self._store, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, target)
        except OSError as exc:
            self.manager.logger.warning(f"Rezeptbücher nicht gemerkt: {exc}")

    def _token(self) -> str | None:

        account = self.account_store.load()

        return account.get("companion_token") if account else None

    # --------------------------------------------------

    def deliver(self):
        """Datei im Addon-Ordner nachziehen; meist nur ein Blick auf sie."""

        addon_path = getattr(self.manager.state, "addon_path", None)

        if not addon_path:
            return

        self._load()

        with self._lock:

            if not self._data.people:
                return

            try:
                info = (Path(addon_path) / "data" / FILE_NAME).stat()
            except OSError:
                return

            mark = (str(addon_path), info.st_mtime_ns, info.st_size)

            if mark == self._written:
                return

            if write_addon_file(addon_path, self._content):
                info = (Path(addon_path) / "data" / FILE_NAME).stat()
                self._written = (str(addon_path), info.st_mtime_ns, info.st_size)

    def process(self) -> bool:
        """Ein Takt: Datei nachziehen, höchstens halbstündlich abrufen."""

        self.deliver()

        now = time.monotonic()

        if now < self._next_fetch:
            return False

        self._next_fetch = now + IDLE_SECONDS

        token = self._token()

        if not token:
            self.reason = "login"
            return False

        self._load()

        stamp = _int((self._store.get("guild") or {}).get("stamp"))

        try:
            response = httpx.get(
                f"{BOT_BASE_URL}/companion/guild-recipes",
                params={"stamp": stamp} if stamp else None,
                headers={"Authorization": f"Bearer {token}"},
                timeout=TIMEOUT,
            )
            body = response.json() if response.status_code == 200 else {}
        except Exception as exc:
            self.manager.logger.info(f"Rezeptbücher nicht abrufbar: {exc}")
            return False

        if response.status_code == 401:
            self.account_store.note_auth_rejected()
            return False

        return self._take(body)

    def _take(self, body) -> bool:

        status = body.get("status") if isinstance(body, dict) else None

        if status not in ("ok", "unchanged"):
            # Ältere Bot-Fassung, kein Zugang zu Blizzard oder noch am Laden.
            self.reason = "bot"
            return False

        self._next_fetch = time.monotonic() + REFRESH_SECONDS

        self.reason = ""

        with self._lock:

            if status == "unchanged":

                guild = self._store.get("guild")

                if isinstance(guild, dict) and _int(body.get("updated_at")):
                    guild["updated_at"] = body["updated_at"]

            else:
                self._store["guild"] = {
                    k: body.get(k) for k in ("guild", "stamp", "updated_at", "members", "names")
                }

            self._rebuild()

            self._save()

        self.deliver()

        return True

    # --------------------------------------------------

    def lookup(self, name: str) -> tuple[str, str]:
        """
        Einen Charakter bei Blizzard nachschlagen. Blockiert - nie aus
        `refresh()`. ("ok", voller Name) oder ("error", Satz für den Spieler).
        """

        clean = " ".join((name or "").split())

        if len(clean.split()) < 2:
            return "error", "Bitte Vor- und Nachname des Charakters eingeben."

        token = self._token()

        if not token:
            return "error", "Dafür brauchst du die Discord-Anmeldung (Seite Verbindungen)."

        try:
            response = httpx.get(
                f"{BOT_BASE_URL}/companion/recipe-book",
                params={"name": clean},
                headers={"Authorization": f"Bearer {token}"},
                timeout=TIMEOUT,
            )
            body = response.json() if response.status_code == 200 else {}
        except Exception as exc:
            self.manager.logger.info(f"Rezeptbuch nicht abrufbar: {exc}")
            return "error", "Der Bot ist gerade nicht erreichbar."

        if response.status_code == 401:
            self.account_store.note_auth_rejected()
            return "error", "Die Discord-Anmeldung wurde abgelehnt."

        if response.status_code == 429:
            return "error", "Gerade zu viele Anfragen – bitte in einer Minute noch einmal."

        if response.status_code == 400:
            return "error", "Bitte Vor- und Nachname des Charakters eingeben."

        if response.status_code != 200:
            return "error", "Blizzard antwortet gerade nicht – bitte später noch einmal."

        person = parse_person(body.get("member"), False) if body.get("status") == "ok" else None

        if person is None:
            return "error", (
                f"Blizzard kennt „{clean}“ nicht. Stimmt der Name? Unter Stufe 10 gibt es "
                "keine Daten, und einzelne Charaktere fehlen auch darüber."
            )

        self._load()

        with self._lock:

            books = self._store.setdefault("books", {})

            books.pop(person.name.lower(), None)

            books[person.name.lower()] = {
                "member": body["member"], "names": body.get("names"), "fetched_at": int(time.time()),
            }

            while len(books) > MAX_BOOKS:
                books.pop(next(iter(books)))

            self._rebuild()

            self._save()

        self.deliver()

        return "ok", person.name

    def lookup_async(self, name: str, done):

        def worker():
            done(*self.lookup(name))

        threading.Thread(target=worker, daemon=True, name="RecipeBookLookup").start()
