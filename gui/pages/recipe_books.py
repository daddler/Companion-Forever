"""
Reiter *Rezeptbücher* der Seite Berufe (1.10.0).

Links die Gilde (und nachgeschlagene Spieler) mit ihren Berufen, rechts die
Rezepte des gewählten Buchs. Ein Feld für alles: es filtert die Liste nach
Spieler oder Rezept; steht dort ein voller Name, schlägt der Knopf genau
diesen Charakter bei Blizzard nach - auch außerhalb der Gilde und ohne Addon.

Zeichnet nur, was `core/guild_recipes.py` hält. Das Nachschlagen läuft im
eigenen Thread, das Ergebnis kommt über ein Signal zurück.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.guild_recipes import GuildRecipes
from gui.widgets.card import Card
from gui.widgets.eyebrow import eyebrow_label


def when(at: int) -> str:
    return datetime.fromtimestamp(at).strftime("%d.%m.%Y %H:%M") if at else "unbekannt"


class RecipeBooksTab(QWidget):

    looked_up = Signal(str, str)

    def __init__(self, manager, style_tree, muted_label, parent=None):

        super().__init__(parent)

        self.manager = manager

        self._drawn = None

        self._message = ""

        outer = QVBoxLayout(self)

        outer.setContentsMargins(0, 0, 0, 0)

        outer.setSpacing(20)

        top = Card()

        top.addWidget(eyebrow_label("REZEPTBUCH ÖFFNEN"))

        row = QHBoxLayout()

        row.setSpacing(8)

        self.search = QLineEdit()

        self.search.setPlaceholderText("Spieler oder Rezept – für Spieler außerhalb der Gilde Vor- und Nachname")

        self.search.setClearButtonEnabled(True)

        self.search.textChanged.connect(self._on_text)

        self.search.returnPressed.connect(self._lookup)

        row.addWidget(self.search, 1)

        self.button = QPushButton("Bei Blizzard nachschlagen")

        self.button.setObjectName("secondary")

        self.button.setCursor(Qt.PointingHandCursor)

        self.button.clicked.connect(self._lookup)

        row.addWidget(self.button)

        top.addLayout(row)

        self.note = muted_label()

        top.addWidget(self.note)

        outer.addWidget(top)

        columns = QHBoxLayout()

        columns.setSpacing(20)

        left = Card()

        left.addWidget(eyebrow_label("SPIELER"))

        self.people = QTreeWidget()

        self.people.setColumnCount(3)

        self.people.setHeaderLabels(["Spieler / Beruf", "Stufe", "Rezepte"])

        self.people.setMinimumHeight(260)

        style_tree(self.people)

        head = self.people.header()

        head.setStretchLastSection(False)

        head.setSectionResizeMode(0, QHeaderView.Stretch)

        head.setSectionResizeMode(1, QHeaderView.ResizeToContents)

        head.setSectionResizeMode(2, QHeaderView.ResizeToContents)

        self.people.currentItemChanged.connect(lambda *_: self._draw_book())

        left.addWidget(self.people, 1)

        self.source = muted_label()

        left.addWidget(self.source)

        columns.addWidget(left, 1)

        right = Card()

        self.book_title = eyebrow_label("REZEPTE")

        right.addWidget(self.book_title)

        self.recipes = QTreeWidget()

        self.recipes.setColumnCount(1)

        self.recipes.setHeaderLabels(["Rezept"])

        self.recipes.setRootIsDecorated(False)

        self.recipes.setMinimumHeight(260)

        style_tree(self.recipes)

        right.addWidget(self.recipes, 1)

        self.book_note = muted_label()

        right.addWidget(self.book_note)

        columns.addWidget(right, 1)

        outer.addLayout(columns, 1)

        self.looked_up.connect(self._on_looked_up)

        self.refresh()

    # --------------------------------------------------

    def _sync(self):
        return getattr(self.manager, "guild_recipe_sync", None)

    def _data(self) -> GuildRecipes:

        sync = self._sync()

        return sync.data if sync is not None else GuildRecipes()

    def refresh(self):
        """Nur zeichnen - und die Liste nur, wenn sich etwas geändert hat."""

        data = self._data()

        state = (id(data), self.search.text())

        if state != self._drawn:

            self._drawn = state

            self._draw_people(data)

        self._draw_note(data)

    def _draw_note(self, data):

        if self._message:
            text = self._message

        elif data.people:
            text = "Neue Bücher sind im Spiel nach dem nächsten Einloggen oder /reload da."

        else:
            sync = self._sync()
            text = (
                "Dafür brauchst du die Discord-Anmeldung (Seite Verbindungen)."
                if sync is not None and sync.reason == "login"
                else "Die Bücher der Gilde sind noch nicht da. Einen einzelnen Spieler kannst du schon nachschlagen."
            )

        self.note.setText(text)

        self.source.setText(
            "Quelle: Blizzard, Stand des letzten Ausloggens je Charakter. Wer hier fehlt, ist unter "
            "Stufe 10 oder Blizzard nennt ihn nicht."
            + (f" Zuletzt abgerufen: {when(data.updated_at)}." if data.updated_at else "")
        )

    def _draw_people(self, data, select: str = ""):

        current = self.people.currentItem()

        before = current.data(0, Qt.UserRole) if current is not None else None

        wanted = select or (before[0].name if before else "")

        key = before[1].key if before and before[1] and not select else ""

        self.people.blockSignals(True)

        self.people.clear()

        rows = data.find(self.search.text())

        chosen = None

        for person, hits in rows:

            label = person.label + ("" if person.in_guild else " – nachgeschlagen")

            top = QTreeWidgetItem([label, "", ""])

            top.setData(0, Qt.UserRole, (person, None, None))

            for book in person.books:

                found = None if hits is None else [s for s in book.recipes if s in hits]

                if hits is not None and not found:
                    continue

                count = str(len(book.recipes)) if hits is None else f"{len(found)} von {len(book.recipes)}"

                child = QTreeWidgetItem([book.name, book.rank_text, count])

                child.setData(0, Qt.UserRole, (person, book, hits))

                top.addChild(child)

                if person.name == wanted and (chosen is None or book.key == key):
                    chosen = child

            self.people.addTopLevelItem(top)

            top.setExpanded(len(rows) <= 12 or person.name == wanted)

        if chosen is None and rows and self.search.text().strip() and self.people.topLevelItem(0).childCount():
            chosen = self.people.topLevelItem(0).child(0)

        if chosen is not None:
            self.people.setCurrentItem(chosen)

        self.people.blockSignals(False)

        self._draw_book()

    def _draw_book(self):

        self.recipes.clear()

        item = self.people.currentItem()

        person, book, hits = item.data(0, Qt.UserRole) if item is not None else (None, None, None)

        if book is None:
            self.book_title.setText("REZEPTE")
            self.book_note.setText("Links einen Beruf auswählen.")
            return

        data = self._data()

        self.book_title.setText(f"{person.name} · {book.name} {book.rank_text}")

        spells = [s for s in book.recipes if hits is None or s in hits]

        for name in sorted((data.recipe_name(s) for s in spells), key=str.lower):
            self.recipes.addTopLevelItem(QTreeWidgetItem([name]))

        count = f"{len(spells)} Rezepte" if len(spells) != 1 else "1 Rezept"

        if hits is not None:
            count += f" passen zur Suche, {len(book.recipes)} insgesamt" if len(spells) != 1 \
                else f" passt zur Suche, {len(book.recipes)} insgesamt"

        self.book_note.setText(f"{count} · Stand {when(person.at)}")

    # --------------------------------------------------

    def _on_text(self, _text: str):

        self._message = ""

        self.refresh()

    def _lookup(self):

        sync = self._sync()

        if sync is None or not self.search.text().strip() or not self.button.isEnabled():
            return

        self.button.setEnabled(False)

        self._message = "Blizzard wird gefragt …"

        self.refresh()

        sync.lookup_async(self.search.text(), self.looked_up.emit)

    def _on_looked_up(self, status: str, text: str):

        self.button.setEnabled(True)

        self._message = ""

        if status == "ok":

            self.search.blockSignals(True)

            self.search.setText(text)

            self.search.blockSignals(False)

            data = self._data()

            self._drawn = (id(data), text)

            self._draw_people(data, select=text)

        else:
            self._message = text

        self.refresh()
