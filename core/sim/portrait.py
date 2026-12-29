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

1.9.1 (Bericht eines Spielers: „Das Foto ließ sich nicht freistellen“): die
strengen Prüfungen verwarfen brauchbare Fotos - eine leuchtende Waffe galt als
Bewegung, eine andere Helligkeit im Spiel als „kein Schwarz und Weiß“. Jetzt:

* Schwarz und Weiß werden am Rand der Fläche gemessen, nicht angenommen.
* Liegt die Fläche nicht, wo sie soll, wird sie im Bild gesucht (`_locate`).
* Bewegung ist nur, was vor Weiß farbig steht, wo vor Schwarz nichts ist;
  Leuchten ist vor Schwarz zu sehen.
* Passen die beiden nicht zusammen, genügt das Foto vor Schwarz
  (`_from_black`) - Kanten und Haare etwas gröber, aber ein Bild.

Kein Bild gibt es nur noch, wenn eine Datei fehlt oder keine schwarze Fläche
mit einer Figur zu finden ist; dann bleibt das bisherige Foto, und die Seite
nennt den Grund.
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from pathlib import Path

from core.paths import Paths

log = logging.getLogger(__name__)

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


def _open(path: Path):
    from PIL import Image

    with Image.open(path) as image:
        return image.convert("RGB")


def _box(size, photo: dict):
    w, h = size
    # Zwei Bildpunkte Rand weg: dort mischt das Spiel mit dem Hintergrund.
    box = (round(photo["l"] * w) + 2, round(photo["t"] * h) + 2, round(photo["r"] * w) - 2, round(photo["b"] * h) - 2)
    return box if box[2] - box[0] >= 40 and box[3] - box[1] >= 40 else None


def _spots(image) -> list:
    """Mittlere Farbe von sechs Flecken am Rand der Fläche."""

    from PIL import ImageStat

    w, h = image.size
    n = max(4, min(w, h) // 20)
    spots = ((0, 0), (w - n, 0), (0, h // 3), (w - n, h // 3), (0, h - n), (w - n, h - n))
    return [ImageStat.Stat(image.crop((x, y, x + n, y + n))).mean for x, y in spots]


def _ground(means) -> tuple[float, float, float]:
    """
    Farbe des Hintergrunds: je Farbkanal der mittlere Fleck - ragt eine
    Waffe oder ihr Schein in eine Ecke, zählt sie nicht.
    """

    return tuple(sum(sorted(m[c] for m in means)[2:4]) / 2 for c in range(3))


def _is_black(ground) -> bool:
    return max(ground) <= 90 and max(ground) - min(ground) <= 30


def _is_pair(black, white) -> bool:
    return _is_black(black) and min(w - b for b, w in zip(black, white)) >= 110


def _level(image, black, white):
    """Gemessenes Schwarz auf 0, gemessenes Weiß auf 255."""

    table = []
    for b, w in zip(black, white):
        table += [max(0, min(255, round((v - b) * 255 / (w - b)))) for v in range(256)]
    return image.point(table)


def _brightest(image):
    from PIL import ImageChops

    r, g, b = image.split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b)


def _darkest(image):
    from PIL import ImageChops

    r, g, b = image.split()
    return ImageChops.darker(ImageChops.darker(r, g), b)


def _share(mask) -> float:
    """Anteil einer Maske aus 0 und 255 am Bild."""

    from PIL import ImageStat

    return ImageStat.Stat(mask).mean[0] / 255


def _locate(one, two):
    """
    Die Fläche im ganzen Bild: das Rechteck, in dem das eine Bild deutlich
    heller ist als das andere. None, wenn es keines gibt.
    """

    from PIL import Image, ImageChops

    best = None
    for a, b in ((one, two), (two, one)):
        lit = _darkest(ImageChops.subtract(b, a)).point([0] * 110 + [255] * 146)
        # Anteil je Spalte und je Zeile; die Figur deckt nie eine ganze ab.
        columns = [x for x, v in enumerate(lit.resize((lit.width, 1), Image.BOX).tobytes()) if v >= 25]
        if not columns:
            continue
        left, right = columns[0], columns[-1] + 1
        rows = lit.crop((left, 0, right, lit.height)).resize((1, lit.height), Image.BOX).tobytes()
        rows = [y for y, v in enumerate(rows) if v >= 60]
        if not rows:
            continue
        box = (left + 2, rows[0] + 2, right - 2, rows[-1] - 1)
        if box[2] - box[0] < 40 or box[3] - box[1] < 40:
            continue
        # Eine Fläche, nicht verstreute helle Stellen.
        if _share(lit.crop(box)) >= 0.25 and (best is None or _share(lit.crop(box)) > best[0]):
            best = (_share(lit.crop(box)), box)
    return best[1] if best else None


def _colored(black, alpha):
    """Farbe ohne den schwarzen Anteil: Farbe = schwarz / Deckung."""

    from PIL import Image, ImageMath

    solid = alpha.point([max(1, v) for v in range(256)])
    colors = [ImageMath.lambda_eval(lambda v: v["convert"](v["min"](v["c"] * 255 / v["a"], 255), "L"), c=band, a=solid)
              for band in black.split()]
    return Image.merge("RGBA", [*colors, alpha])


def _from_both(black, white):
    """Figur aus beiden Bildern (Hintergrund schon 0 und 255); None, wenn sie sich bewegt hat."""

    from PIL import ImageChops

    difference = ImageChops.subtract(white, black)
    # Der kleinste Unterschied der drei Farben: Überstrahlung darf nicht als Loch gelten.
    clear = _darkest(difference)
    figure = _share(clear.point([255] * 200 + [0] * 56))
    # Bewegt? Dann steht vor Weiß Farbe, wo vor Schwarz nichts ist. Leuchten
    # (Waffe, Verzauberung) ist umgekehrt gerade vor Schwarz zu sehen.
    nothing = _brightest(black).point([255] * 13 + [0] * 243)
    tinted = ImageChops.subtract(_brightest(white), _darkest(white)).point([0] * 45 + [255] * 211)
    if figure <= 0 or _share(ImageChops.multiply(nothing, tinted)) > 0.04 * figure:
        return None
    # Kompression rauscht: fast durchsichtig ist durchsichtig, fast deckend ist deckend.
    alpha = clear.point([255 if d <= 10 else 0 if d >= 243 else round(255 * (243 - d) / 233) for d in range(256)])
    return _colored(black, alpha)


def _from_black(black):
    """
    Figur nur aus dem Bild vor Schwarz: was hell genug ist, ist Figur, dazu
    alles Dunkle, das sie ganz umschließt (schwarzer Stoff).
    """

    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    alpha = _brightest(black).point([0 if v <= 12 else 255 if v >= 48 else round(255 * (v - 12) / 36) for v in range(256)])
    # Von außen fluten, klein gerechnet; was trocken bleibt, liegt innen.
    small = (max(1, black.width // 3), max(1, black.height // 3))
    mask = Image.new("L", (small[0] + 2, small[1] + 2), 0)
    mask.paste(alpha.resize(small, Image.BOX).point([0] * 40 + [255] * 216), (1, 1))
    ImageDraw.floodfill(mask, (0, 0), 128)
    inner = mask.crop((1, 1, small[0] + 1, small[1] + 1)).point([255] * 128 + [0] + [255] * 127)
    inner = inner.filter(ImageFilter.MinFilter(3)).resize(black.size, Image.BILINEAR)
    return _colored(black, ImageChops.lighter(alpha, inner))


def _trim(figure):
    """Auf die Figur zuschneiden; None, wenn da keine ist."""

    from PIL import Image

    if figure is None:
        return None
    alpha = figure.getchannel("A")
    box = alpha.point([0] * 40 + [255] * 216).getbbox()
    if box is None or (box[2] - box[0]) * (box[3] - box[1]) < 0.02 * alpha.width * alpha.height:
        return None
    margin = 6
    figure = figure.crop((max(0, box[0] - margin), max(0, box[1] - margin), min(alpha.width, box[2] + margin),
                          min(alpha.height, box[3] + margin)))
    if figure.height > MAX_HEIGHT:
        figure = figure.resize((round(figure.width * MAX_HEIGHT / figure.height), MAX_HEIGHT), Image.LANCZOS)
    return figure


def develop(first: Path, second: Path, photo: dict):
    """(Figur mit Deckung oder None, wie bzw. warum nicht) aus den beiden Dateien, Reihenfolge egal."""

    one, two = _open(first), _open(second)
    if one.size != two.size:
        return None, f"die beiden Bilder sind verschieden groß ({one.width}×{one.height} und {two.width}×{two.height})"

    seen = []

    def look(box):
        a, b = one.crop(box), two.crop(box)
        sa, sb = _spots(a), _spots(b)
        ga, gb = _ground(sa), _ground(sb)
        if sum(ga) > sum(gb):
            a, b, sa, sb, ga, gb = b, a, sb, sa, gb, ga
        seen.append(f"{sum(ga) / 3:.0f}/{sum(gb) / 3:.0f}")
        # An wie vielen der sechs Flecken liegt wirklich Hintergrund?
        fits = sum(max(abs(v - g) for v, g in zip((*x, *y), (*ga, *gb))) <= 25 for x, y in zip(sa, sb))
        return a, b, ga, gb, fits if _is_pair(ga, gb) else 0

    box = _box(one.size, photo)
    found = look(box) if box else None
    where = ""
    if not found or found[4] < 5:                      # verschoben, oder es ragt mehr als eine Ecke hinein
        other = _locate(one, two)
        again = look(other) if other else None
        if again and again[4] > (found[4] if found else 0):
            found, where = again, ", Fläche im Bild gesucht"

    if not found or not _is_black(found[2]):
        return None, f"keine schwarze Fläche gefunden, Helligkeit am Rand {', '.join(seen) or 'unbekannt'}"

    black, white, dark, light, _ = found
    if _is_pair(dark, light):
        black, white = _level(black, dark, light), _level(white, dark, light)
        figure = _trim(_from_both(black, white))
        if figure is not None:
            return figure, "aus beiden Bildern" + where
    else:
        black = _level(black, dark, (255, 255, 255))
    figure = _trim(_from_black(black))
    if figure is None:
        return None, f"auf der schwarzen Fläche ist keine Figur zu sehen, Helligkeit am Rand {', '.join(seen)}"
    return figure, "nur aus dem Bild vor Schwarz" + where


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
        figure, how = develop(first, second, photo)
        log.info("Foto aus %s und %s: %s", first.name, second.name, how)
        if figure is None:
            return f"Das Foto ließ sich nicht freistellen: {how}. Mach im Spiel ein neues: /wc foto"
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
