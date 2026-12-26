# -*- coding: utf-8 -*-
"""Briques communes à tous les onglets : style, page, boutons, lignes de fichier, cartes de résultat, avancement."""
import time

from qgis.PyQt.QtCore import QEvent, QEventLoop, QObject, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from ..core.compat import enum
from ..core.tables import TableError, list_sheets, read_table

CHECKED = enum(Qt, "CheckState", "Checked")
UNCHECKED = enum(Qt, "CheckState", "Unchecked")
USER_CHECKABLE = enum(Qt, "ItemFlag", "ItemIsUserCheckable")
USER_ROLE = enum(Qt, "ItemDataRole", "UserRole")
WAIT_CURSOR = enum(Qt, "CursorShape", "WaitCursor")

# Couleurs tirées de la palette QGIS (clair ou sombre) : jamais de blanc/noir codé en dur.
QSS = """
QLabel#title { font-size: 17px; font-weight: 700; color: #14B8A6; }
QLabel#hint { font-size: 11px; }
QTabWidget::pane { border: 1px solid palette(mid); border-radius: 6px; top: -1px; }
QTabBar::tab { padding: 6px 10px; border: none; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { border-bottom: 2px solid #14B8A6; }
QLineEdit, QComboBox, QListWidget {
    border: 1px solid palette(mid); border-radius: 5px; padding: 4px 6px;
    background: palette(base); color: palette(text); }
QComboBox QAbstractItemView {
    background: palette(base); color: palette(text);
    selection-background-color: palette(highlight); selection-color: palette(highlighted-text); }
QListWidget::item { padding: 2px; }
QPushButton { border: 1px solid palette(mid); border-radius: 5px; padding: 5px 12px;
    background: palette(button); color: palette(button-text); }
QPushButton:hover { border-color: #14B8A6; }
QPushButton#primary { background: #0F766E; color: #FFFFFF; border: none; font-weight: 700; padding: 7px 16px; }
QPushButton#primary:hover { background: #0D9488; }
QPushButton#link { border: none; background: transparent; color: #14B8A6; padding: 2px 6px; }
QProgressBar { border: none; border-radius: 3px; background: palette(mid); }
QProgressBar::chunk { background: #14B8A6; border-radius: 3px; }
"""
CARD_COLORS = {"ok": "#16A34A", "warn": "#D97706", "err": "#DC2626"}


# ------------------------------------------------------------------ mise en page
def page():
    """(onglet, mise en page verticale)."""
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(12, 12, 12, 12)
    v.setSpacing(8)
    return w, v


def scroll(widget):
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(enum(QFrame, "Shape", "NoFrame"))
    sa.setWidget(widget)
    return sa


def grid(layout):
    g = QGridLayout()
    g.setContentsMargins(0, 0, 0, 0)
    g.setHorizontalSpacing(8)
    g.setVerticalSpacing(6)
    g.setColumnStretch(1, 1)
    layout.addLayout(g)
    return g


def hint(layout, text):
    lab = QLabel(text)
    lab.setObjectName("hint")
    lab.setWordWrap(True)
    layout.addWidget(lab)
    return lab


def heading(layout, text):
    layout.addWidget(QLabel(f"<b>{text}</b>"))


def button(layout, text, slot, kind="primary"):
    """kind : « primary » (action de l'étape), « link » (texte seul) ou « » (secondaire)."""
    b = QPushButton(text)
    b.setObjectName(kind)
    b.clicked.connect(lambda _=False: slot())
    layout.addWidget(b)
    return b


def path_rows(layout, *rows):
    """Lignes « libellé, chemin, Parcourir… ». rows : (libellé, texte d'aide, fonction(champ)). Retourne les champs."""
    g, edits = grid(layout), []
    for r, (label, placeholder, browse) in enumerate(rows):
        edit = QLineEdit()
        edit.setReadOnly(True)
        edit.setPlaceholderText(placeholder)
        b = QPushButton("Parcourir…")
        b.clicked.connect(lambda _=False, e=edit, f=browse: f(e))
        g.addWidget(QLabel(label), r, 0)
        g.addWidget(edit, r, 1)
        g.addWidget(b, r, 2)
        edits.append(edit)
    return edits


def text_row(layout, label, placeholder=""):
    row, edit = QHBoxLayout(), QLineEdit()
    edit.setPlaceholderText(placeholder)
    row.addWidget(QLabel(label))
    row.addWidget(edit, 1)
    layout.addLayout(row)
    return edit


# ------------------------------------------------------------------ liste à cocher
def add_choice(widget, text, data, checked):
    """Ligne à cocher d'une liste."""
    it = QListWidgetItem(text)
    it.setData(USER_ROLE, data)
    it.setFlags(it.flags() | USER_CHECKABLE)
    it.setCheckState(CHECKED if checked else UNCHECKED)
    widget.addItem(it)


def choices(widget):
    """Données des lignes cochées."""
    items = (widget.item(i) for i in range(widget.count()))
    return [it.data(USER_ROLE) for it in items if it.checkState() == CHECKED]


# ------------------------------------------------------------------ carte de résultat
def new_card(layout):
    lab = QLabel()
    lab.setWordWrap(True)
    lab.setVisible(False)
    lab.setTextInteractionFlags(enum(Qt, "TextInteractionFlag", "TextSelectableByMouse"))
    layout.addWidget(lab)
    return lab


def show_card(card, kind, html):
    card.setStyleSheet(
        f"QLabel {{ background: palette(base); color: palette(text); border: 1px solid palette(mid); "
        f"border-left: 4px solid {CARD_COLORS[kind]}; border-radius: 5px; padding: 8px; }}")
    card.setText(html)
    card.setVisible(True)


def small(text):
    return f"<br><small>{text}</small>"


def notes_html(notes):
    """Avertissements en orange, ou rien."""
    return f"<br><span style='color:{CARD_COLORS['warn']}'>" + "<br>".join(notes) + "</span>" if notes else ""


# ------------------------------------------------------------------ avancement
BLOCKED = ("MouseButtonPress", "MouseButtonRelease", "MouseButtonDblClick", "Wheel", "KeyPress", "KeyRelease", "Close")


class BusyBar(QWidget):
    """Barre d'avancement en bas de la fenêtre. Pendant un traitement, QGIS reste vivant mais ignore les clics."""
    DELAY = 0.3         # un traitement plus court ne montre rien : pas de clignotement

    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self._canvas = canvas
        self._started = 0.0
        self._was_frozen = False
        self._blocked = {enum(QEvent, "Type", n) for n in BLOCKED}
        self.label = QLabel()
        self.label.setObjectName("hint")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 0, 2, 0)
        row.setSpacing(10)
        row.addWidget(self.label)
        row.addWidget(self.bar, 1)
        policy = self.sizePolicy()
        policy.setRetainSizeWhenHidden(True)        # la fenêtre ne bouge pas quand la barre apparaît
        self.setSizePolicy(policy)
        self.setVisible(False)

    def start(self):
        self._started = time.monotonic()
        self.label.setText("Traitement en cours…")
        self.bar.setRange(0, 0)
        QApplication.setOverrideCursor(WAIT_CURSOR)
        QApplication.instance().installEventFilter(self)
        self._was_frozen = self._canvas.isFrozen()
        self._canvas.freeze(True)                   # pas de dessin de la carte sur un fichier en cours d'écriture

    def step(self, text, percent):
        """Appelé par core.progress : affiche l'étape et laisse QGIS traiter ses événements."""
        if time.monotonic() - self._started >= self.DELAY:
            self.setVisible(True)
            self.label.setText(text + ("…" if percent is None else f"… {percent} %"))
            self.bar.setRange(0, 0 if percent is None else 100)
            if percent is not None:
                self.bar.setValue(percent)
        QApplication.processEvents(enum(QEventLoop, "ProcessEventsFlag", "ExcludeUserInputEvents"))

    def stop(self):
        try:
            QApplication.processEvents()            # les clics faits pendant l'attente sont absorbés ici
        finally:
            QApplication.instance().removeEventFilter(self)
            QApplication.restoreOverrideCursor()
            self.setVisible(False)
            self._canvas.freeze(self._was_frozen)
            self._canvas.refresh()

    def eventFilter(self, _target: QObject, event: QEvent) -> bool:
        return event.type() in self._blocked


# ------------------------------------------------------------------ choix d'un tableur
class TablePicker(QWidget):
    """Fichier tableur + feuille + colonne d'identifiant.

    columns : autres colonnes à choisir, (libellé, fonction(noms de colonnes) -> position proposée ou -1)."""
    loaded = pyqtSignal()
    ID_NAMES = ("titref", "titre", "titre_foncier", "id", "num", "numero", "n°")

    def __init__(self, parent=None, columns=()):
        super().__init__(parent)
        self._table = None
        self._path = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        (self.path_edit,) = path_rows(
            v, ("Fichier", "Excel (.xlsx), ODS ou CSV, noms de colonnes en 1re ligne", self._browse))
        g = v.itemAt(0).layout()
        self.sheet = QComboBox()
        self.idcol = QComboBox()
        self._columns = [(QComboBox(), guess) for _text, guess in columns]
        rows = [("Feuille", self.sheet), ("Colonne titref", self.idcol)]
        rows += [(text, combo) for (text, _guess), (combo, _g) in zip(columns, self._columns)]
        for r, (text, combo) in enumerate(rows, 1):
            g.addWidget(QLabel(text), r, 0)
            g.addWidget(combo, r, 1, 1, 2)
        self.sheet.currentIndexChanged.connect(self._load_sheet)

    def _browse(self, _edit):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choisir un tableur", "",
            "Tableurs (*.xlsx *.xlsm *.xls *.ods *.csv *.txt *.tsv);;Tous les fichiers (*)")
        if not path:
            return
        try:
            sheets = list_sheets(path)
        except TableError as e:
            QMessageBox.warning(self, "BornageFlow", str(e))
            return
        self._path = path
        self.path_edit.setText(path)
        self.sheet.blockSignals(True)
        self.sheet.clear()
        self.sheet.addItems(sheets)
        self.sheet.blockSignals(False)
        self._load_sheet()

    def _load_sheet(self):
        if not self._path:
            return
        try:
            self._table = read_table(self._path, self.sheet.currentText())
        except Exception as e:
            self._table = None
            QMessageBox.warning(self, "BornageFlow", f"Lecture impossible : {e}")
            return
        self.idcol.blockSignals(True)
        self.idcol.clear()
        self.idcol.addItems(self._table.fields)
        self.idcol.setCurrentIndex(
            next((i for i, f in enumerate(self._table.fields) if f.strip().lower() in self.ID_NAMES), 0))
        self.idcol.blockSignals(False)
        for combo, guess in self._columns:
            combo.clear()
            combo.addItems(self._table.fields)
            combo.setCurrentIndex(guess(self._table.fields))        # -1 : à choisir
        self.loaded.emit()

    def table(self):
        return self._table

    def id_index(self):
        return self.idcol.currentIndex()

    def column_indexes(self):
        return [combo.currentIndex() for combo, _guess in self._columns]
