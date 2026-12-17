"""
Talentbäume zum Ansehen und Ändern (1.0.16) - ohne Qt.

Die Bäume (Lage, Höchstrang, Voraussetzung) kommen aus wowsims/forever
(resources/wowsims/talents.json, "layout", erzeugt von
scripts/import_wowsims.py). Namen und Beschreibungen auf Deutsch nennt nur
das Spiel: WeintCodex legt sie ab 1.1.23.0 in die Sim-Anfrage
(`talentInfo`); ohne sie stehen die englischen Namen von wowsims da, als
solche gekennzeichnet, und es gibt keine Beschreibung - erfunden wird keine.

Regeln wie im Spiel (und wie `findBrokenTalents` in wowsims):

* Ein Talent in Reihe N braucht 5 × N Punkte in den Reihen darüber
  desselben Baums.
* Ein Talent mit Voraussetzung braucht diese auf dem Höchstrang.
* Auf Stufe 60 gibt es 51 Punkte.

Punkte werden als `[[Rang je Talent] je Baum]` gehalten, in der
Reihenfolge der Bäume von wowsims; zum Rechnen gehen sie als
{definitionID: Rang} zurück in die Anfrage.
"""

from __future__ import annotations

from dataclasses import dataclass

from core.sim import catalog


POINTS_PER_ROW = 5

MAX_POINTS = 51   # Stufe 60: Stufe - 9


@dataclass(frozen=True)
class Talent:

    definition: int

    max_rank: int

    row: int

    col: int

    prereq: int      # Index im selben Baum oder -1

    spell: int

    english: str


def trees(cls: str) -> list[list[Talent]]:
    out = []
    for tree in catalog.trees(cls):
        layout = tree.get("layout") or []
        if len(layout) != len(tree["talents"]):
            return []   # alte Datei ohne Lage: keine Ansicht statt einer falschen
        out.append([
            Talent(int(d), int(m), int(l[0]), int(l[1]), int(l[2]), int(l[3]), str(l[4]))
            for (d, m), l in zip(tree["talents"], layout)
        ])
    return out


def tree_names(cls: str) -> list[str]:
    german = catalog.TREE_LABELS.get(cls)
    return list(german) if german else [t.get("name", "?") for t in catalog.trees(cls)]


def points_of(cls: str, ranks: dict | None) -> list[list[int]]:
    """{definitionID: Rang} -> Punkte je Baum; über dem Höchstrang gekappt."""

    ranks = ranks or {}
    return [[max(0, min(int(ranks.get(t.definition, 0) or 0), t.max_rank)) for t in tree] for tree in trees(cls)]


def ranks_of(cls: str, points: list[list[int]]) -> dict:
    out = {}
    for tree, pts in zip(trees(cls), points):
        for t, p in zip(tree, pts):
            if p > 0:
                out[t.definition] = int(p)
    return out


def total(points) -> int:
    return sum(sum(t) for t in points)


def broken(cls: str, points) -> list[list[bool]]:
    """
    [Baum][Talent]: True, wo Punkte stehen, die das Spiel so nicht zuließe.
    Reihen darunter zählen nur Punkte nicht gebrochener Talente.
    """

    out = []
    for tree, pts in zip(trees(cls), points):
        flags = [False] * len(tree)
        decided = [False] * len(tree)
        state = {"above": 0}

        def decide(i):
            if decided[i]:
                return flags[i]
            decided[i] = True
            if pts[i] == 0:
                return False
            t = tree[i]
            bad = state["above"] < t.row * POINTS_PER_ROW
            if not bad and t.prereq >= 0:
                bad = decide(t.prereq) or pts[t.prereq] < tree[t.prereq].max_rank
            flags[i] = bad
            return bad

        row, row_active = 0, 0
        for i in sorted(range(len(tree)), key=lambda k: (tree[k].row, tree[k].col)):
            if tree[i].row != row:
                state["above"] += row_active
                row_active, row = 0, tree[i].row
            if not decide(i):
                row_active += pts[i]
        out.append(flags)
    return out


def is_valid(cls: str, points) -> bool:
    return total(points) <= MAX_POINTS and not any(any(t) for t in broken(cls, points))


def spent_above(tree: list[Talent], pts: list[int], row: int) -> int:
    return sum(p for t, p in zip(tree, pts) if t.row < row)


def _with(points, ti, i, delta):
    new = [list(t) for t in points]
    new[ti][i] += delta
    return new


def can_add(cls: str, points, ti: int, i: int) -> tuple[bool, str]:
    """Darf hier ein Punkt dazu? Und wenn nicht, warum nicht - in Worten."""

    tree = trees(cls)[ti]
    t = tree[i]
    if points[ti][i] >= t.max_rank:
        return False, "Höchstrang erreicht."
    if total(points) >= MAX_POINTS:
        return False, f"Alle {MAX_POINTS} Punkte sind verteilt."
    need = t.row * POINTS_PER_ROW
    have = spent_above(tree, points[ti], t.row)
    if have < need:
        return False, f"Braucht {need} Punkte in den Reihen darüber (jetzt {have})."
    if t.prereq >= 0 and points[ti][t.prereq] < tree[t.prereq].max_rank:
        return False, "Braucht zuerst das Talent mit dem Pfeil auf dem Höchstrang."
    if not is_valid(cls, _with(points, ti, i, 1)):
        return False, "Das ließe das Spiel so nicht zu."
    return True, ""


def can_remove(cls: str, points, ti: int, i: int) -> tuple[bool, str]:
    if points[ti][i] <= 0:
        return False, "Kein Punkt gesetzt."
    if not is_valid(cls, _with(points, ti, i, -1)):
        return False, "Talente weiter unten brauchen diesen Punkt."
    return True, ""


def add(cls: str, points, ti: int, i: int):
    ok, _ = can_add(cls, points, ti, i)
    return _with(points, ti, i, 1) if ok else points


def remove(cls: str, points, ti: int, i: int):
    ok, _ = can_remove(cls, points, ti, i)
    return _with(points, ti, i, -1) if ok else points


def names(cls: str, info: dict | None) -> tuple[list[list[str]], bool]:
    """
    Namen je Talent und ob alle aus dem Spiel kommen. Fehlt einer im Spiel,
    steht dort der englische von wowsims.
    """

    info = info or {}
    german = True
    out = []
    for tree in trees(cls):
        row = []
        for t in tree:
            name = (info.get(t.definition) or {}).get("name")
            if not name:
                german = False
                name = t.english
            row.append(name)
        out.append(row)
    return out, german


def description(info: dict | None, t: Talent) -> str:
    return ((info or {}).get(t.definition) or {}).get("text") or ""


def summary(cls: str, points) -> str:
    return "/".join(str(sum(t)) for t in points) if points else ""


def diff(cls: str, a, b) -> tuple[int, int]:
    """(Talente mit mehr Punkten in b, mit weniger) - für „geändert“."""

    more = less = 0
    for ta, tb in zip(a, b):
        for x, y in zip(ta, tb):
            more += y > x
            less += y < x
    return more, less
