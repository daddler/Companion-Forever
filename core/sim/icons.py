"""
Symbole von Gegenständen und Zaubern für die Sim-Seite (1.8.0).

Die Bilder sind Material von Blizzard und liegen der Companion nicht bei.
Sie kommen erst beim Anzeigen vom öffentlichen Bilderserver von Blizzard
und bleiben danach im Zwischenspeicher. Übertragen wird nur der Name des
Symbols ("inv_helmet_05") - kein Charakter, kein Konto. Ohne Netz oder
mit dem Schalter der Seite aus zeichnet die Oberfläche ein eigenes
Zeichen; es fehlt dann nur der Schmuck.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

import httpx

from core.paths import Paths

URL = "https://render.worldofwarcraft.com/eu/icons/56/{name}.jpg"
CONFIG_KEY = "sim_icons"
MAX_BYTES = 200_000
RETRY = 7 * 24 * 3600        # so lange gilt "gibt es dort nicht"

_NAME = re.compile(r"^[a-z0-9_\-]{1,80}$")
_JPEG, _PNG = b"\xff\xd8\xff", b"\x89PNG"


def enabled(config) -> bool:
    data = getattr(config, "data", None)
    return bool(data.get(CONFIG_KEY, True)) if isinstance(data, dict) else True


def folder() -> Path:
    return Paths.cache() / "icons"


def valid(name: str) -> bool:
    return bool(_NAME.match(name or ""))


def cached(name: str, base: Path | None = None) -> Path | None:
    if not valid(name):
        return None
    path = (base or folder()) / f"{name}.jpg"
    return path if path.is_file() else None


def missing(name: str, base: Path | None = None) -> bool:
    """Hat der Server vor Kurzem gesagt, dass es dieses Symbol nicht gibt?"""

    try:
        return time.time() - ((base or folder()) / f"{name}.fehlt").stat().st_mtime < RETRY
    except OSError:
        return False


def fetch(name: str, client: httpx.Client, base: Path | None = None) -> Path | None:
    """Ein Symbol laden. None: gibt es nicht. httpx.HTTPError: kein Netz - dann später noch einmal."""

    if not valid(name):
        return None
    base = base or folder()
    known = cached(name, base)
    if known or missing(name, base):
        return known
    answer = client.get(URL.format(name=name))
    base.mkdir(parents=True, exist_ok=True)
    body = answer.content
    if answer.status_code in (403, 404):
        (base / f"{name}.fehlt").touch()
        return None
    answer.raise_for_status()
    if len(body) > MAX_BYTES or not (body.startswith(_JPEG) or body.startswith(_PNG)):
        return None
    path = base / f"{name}.jpg"
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(body)
    os.replace(temporary, path)
    return path
