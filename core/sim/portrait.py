"""
Das Foto des Charakters für die Sim-Seite (1.8.0).

Ein 3D-Modell zeigt die Companion nicht: Modelle und Texturen gehören
Blizzard. WeintCodex (ab 1.1.33.0) macht stattdessen im Spiel zwei
Bildschirmfotos derselben, angehaltenen Figur - vor Schwarz und vor Weiß.
Aus beiden folgt je Bildpunkt genau, was Figur ist:

    schwarz = Farbe · Deckung
    weiß    = Farbe · Deckung + (1 - Deckung)
    Deckung = 1 - (weiß - schwarz)

`SavedData.sim[Name-Realm].photo` nennt nur Zeitpunkte und die Lage auf dem
Bild (docs/sim-bridge.md, „Foto“). Die Dateien liegen im Ordner
„Screenshots“ des Spiels; sie werden nur gelesen, nie verändert oder
gelöscht. Der Ausschnitt liegt als PNG bei den Daten der Companion.

Was nicht eindeutig ist, ergibt kein Bild: fehlt eine Datei, sind es nicht
Schwarz und Weiß oder hat sich die Figur bewegt, bleibt das bisherige Foto.
"""

from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

from core.paths import Paths

TOLERANCE = 3                     # Sekunden zwischen Meldung und Dateiname
MAX_HEIGHT = 1100                 # höher zeigt es die Seite nie
_NAME = re.compile(r"^WoWScrnShot_(\d{6})_(\d{6}).*\.(jpe?g|png|tga)$", re.IGNORECASE)


def parse(raw) -> dict | None:
    """Der Eintrag `photo` aus den SavedVariables - geprüft oder None."""

    if not isinstance(raw, dict):
        return None
    out = {}
    for key in ("first", "second"):
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            return None
        out[key] = int(value)
    for key in ("l", "t", "r", "b"):
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            return None
        out[key] = float(value)
    if out["r"] - out["l"] < 0.02 or out["b"] - out["t"] < 0.02 or out["second"] <= out["first"]:
        return None
    return out


def folder() -> Path:
    path = Paths.base() / "portraits"
    path.mkdir(parents=True, exist_ok=True)
    return path


def target(key: str, base: Path | None = None) -> Path:
    # Der Name-Realm steht nicht im Dateinamen: Sonderzeichen und Groß-/Kleinschreibung.
    return (base or folder()) / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]}.png"


def shots_folder(wow_path) -> Path | None:
    if not wow_path:
        return None
    for name in ("Screenshots", "ScreenShots"):
        path = Path(wow_path) / name
        if path.is_dir():
            return path
    return None


def find(shots: Path, at: int, taken=()) -> Path | None:
    """Die Datei, deren Name (Ortszeit) `at` am nächsten liegt."""

    best, distance = None, TOLERANCE + 1
    try:
        files = list(shots.iterdir())
    except OSError:
        return None
    for path in files:
        m = _NAME.match(path.name)
        if not m or path in taken:
            continue
        try:
            stamp = time.mktime(time.strptime(m.group(1) + m.group(2), "%m%d%y%H%M%S"))
        except (ValueError, OverflowError):
            continue
        if abs(stamp - at) < distance:
            best, distance = path, abs(stamp - at)
    return best


def _crop(path: Path, photo: dict):
    from PIL import Image

    with Image.open(path) as image:
        w, h = image.size
        # Zwei Bildpunkte Rand weg: dort mischt das Spiel mit dem Hintergrund.
        box = (round(photo["l"] * w) + 2, round(photo["t"] * h) + 2, round(photo["r"] * w) - 2, round(photo["b"] * h) - 2)
        if box[2] - box[0] < 40 or box[3] - box[1] < 40:
            return None
        return image.convert("RGB").crop(box)


def _corner(image) -> float:
    """Helligkeit der vier Ecken (0..255) - dort steht nur Hintergrund."""

    from PIL import ImageStat

    w, h = image.size
    n = max(4, min(w, h) // 20)
    corners = ((0, 0), (w - n, 0), (0, h - n), (w - n, h - n))
    means = [sum(ImageStat.Stat(image.crop((x, y, x + n, y + n))).mean) / 3 for x, y in corners]
    return sum(means) / 4


def cut_out(one, two):
    """Aus zwei gleich großen Bildern (Schwarz und Weiß, Reihenfolge egal) die Figur mit Deckung; None, wenn es nicht passt."""

    from PIL import Image, ImageChops, ImageMath, ImageStat

    if one is None or two is None or one.size != two.size:
        return None
    black, white = (one, two) if _corner(one) < _corner(two) else (two, one)
    if _corner(black) > 30 or _corner(white) < 225:
        return None
    bands = ImageChops.subtract(white, black).split()
    # Der kleinste Unterschied der drei Farben: Überstrahlung darf nicht als Loch gelten.
    difference = ImageChops.darker(ImageChops.darker(bands[0], bands[1]), bands[2])
    # Bewegt? Steht die Figur still, unterscheiden sich alle drei Farben gleich
    # stark; hat sie sich bewegt, schlägt ihre Farbe durch.
    widest = ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), bands[2])
    colored = ImageChops.subtract(widest, difference).point([0] * 45 + [255] * 211)
    figure_area = ImageStat.Stat(difference.point([255] * 200 + [0] * 56)).mean[0]
    if figure_area <= 0 or ImageStat.Stat(colored).mean[0] > 0.10 * figure_area:
        return None
    # Kompression rauscht: fast durchsichtig ist durchsichtig, fast deckend ist deckend.
    alpha = difference.point([255 if d <= 10 else 0 if d >= 243 else round(255 * (243 - d) / 233) for d in range(256)])
    box = alpha.point([0] * 40 + [255] * 216).getbbox()
    if box is None or (box[2] - box[0]) * (box[3] - box[1]) < 0.02 * alpha.width * alpha.height:
        return None
    # Farbe ohne den schwarzen Anteil: Farbe = schwarz / Deckung.
    solid = alpha.point([max(1, v) for v in range(256)])
    colors = [ImageMath.lambda_eval(lambda v: v["convert"](v["min"](v["c"] * 255 / v["a"], 255), "L"), c=band, a=solid)
              for band in black.split()]
    figure = Image.merge("RGBA", [*colors, alpha])
    margin = 6
    box = (max(0, box[0] - margin), max(0, box[1] - margin), min(alpha.width, box[2] + margin),
           min(alpha.height, box[3] + margin))
    figure = figure.crop(box)
    if figure.height > MAX_HEIGHT:
        figure = figure.resize((round(figure.width * MAX_HEIGHT / figure.height), MAX_HEIGHT), Image.LANCZOS)
    return figure


def update(key: str, photo: dict | None, wow_path, base: Path | None = None) -> str:
    """
    Das Foto eines Charakters auf den neuesten Stand bringen (im Ladethread).
    Rückgabe: "" (nichts Neues oder fertig) oder warum es nicht ging.
    """

    if not photo:
        return ""
    path = target(key, base)
    note = path.with_suffix(".txt")
    stamp = str(photo["first"])
    try:
        if path.is_file() and note.read_text(encoding="utf-8") == stamp:
            return ""
    except OSError:
        pass
    shots = shots_folder(wow_path)
    first = find(shots, photo["first"]) if shots else None
    second = find(shots, photo["second"], (first,)) if first else None
    if first is None or second is None:
        return "Die Bildschirmfotos aus dem Spiel sind nicht mehr da – mach im Spiel ein neues: /wc foto"
    try:
        figure = cut_out(_crop(first, photo), _crop(second, photo))
        if figure is None:
            return "Das Foto ließ sich nicht freistellen – mach im Spiel ein neues: /wc foto"
        temp = path.with_suffix(".tmp")
        figure.save(temp, "PNG")
        temp.replace(path)
        note.write_text(stamp, encoding="utf-8")
    except (OSError, ValueError, SyntaxError) as exc:
        return f"Das Foto ließ sich nicht lesen ({exc})."
    return ""


def stored(key: str, base: Path | None = None) -> Path | None:
    path = target(key, base)
    return path if path.is_file() else None
