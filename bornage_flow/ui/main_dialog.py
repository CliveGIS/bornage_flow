# -*- coding: utf-8 -*-
"""Fenêtre principale : en-tête, menu Aide, onglets et barre d'avancement. Le contenu des onglets est dans steps/."""
import os

from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLabel, QMenu, QTabWidget, QVBoxLayout

from ..core import guide
from ..core.compat import enum
from .steps import ALL
from .widgets import QSS, BusyBar, button, scroll, show_card, small


def _key(step):
    """« build_dxf » -> « dxf »."""
    return next(name[len("build_"):] for name in vars(step) if name.startswith("build_"))


class BornageFlowDialog(*ALL, QDialog):
    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self._parcelles_id = None
        self._dxf_id = None
        self._out_dir = ""          # dossier de travail (celui du DAT / du DXF)
        self.setWindowTitle("BornageFlow")
        self.resize(930, 580)
        self.setMinimumSize(640, 420)
        self.setStyleSheet(QSS)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 8)
        root.setSpacing(8)
        root.addLayout(self._header())
        self.busy = BusyBar(iface.mapCanvas())
        self.tabs = QTabWidget()
        self._keys = [_key(step) for step in ALL]
        for number, (step, key) in enumerate(zip(ALL, self._keys), 1):
            self.tabs.addTab(scroll(getattr(self, "build_" + key)()), f"{number} · {step.TITLE}")
        self._setup_tab_bar()
        self.tabs.currentChanged.connect(self._on_tab_changed)
        root.addWidget(self.tabs, 1)
        root.addWidget(self.busy)

    def _header(self):
        head = QHBoxLayout()
        for text, name in (("BornageFlow", "title"),
                           ("DAT → Parcelles & Bornes → jointures → DXF → détails → existant → QField → borneurs",
                            "hint")):
            lab = QLabel(text)
            lab.setObjectName(name)
            head.addWidget(lab)
        head.addStretch(1)
        menu = QMenu(self)
        menu.addAction("Guide d'utilisation").triggered.connect(self._open_guide)
        menu.addAction("Essayer avec un exemple…").triggered.connect(self._copy_example)
        self.help_button = button(head, "Aide", lambda: None, "link")
        self.help_button.setAutoDefault(False)
        self.help_button.setMenu(menu)
        return head

    def _setup_tab_bar(self):
        bar = self.tabs.tabBar()
        # Gras via la police du widget et non via le QSS : en Qt5 (QGIS 3.x) un « font-weight » QSS rend le texte
        # plus large que l'onglet calculé avec la police normale, d'où le texte rogné.
        font = bar.font()
        font.setBold(True)
        bar.setFont(font)
        bar.setElideMode(enum(Qt, "TextElideMode", "ElideNone"))
        bar.setUsesScrollButtons(True)                          # flèches si la fenêtre est trop étroite
        bar.setExpanding(False)

    def _on_tab_changed(self, i):
        shown = getattr(self, self._keys[i] + "_shown", None)
        if shown is not None:
            shown()

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_tranche()     # fenêtre rouverte un autre jour

    # ------------------------------------------------------------ aide
    def _open_guide(self):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(guide.GUIDE)):
            self._warn(f"Le guide n'a pas pu s'ouvrir. Il se trouve ici :\n{guide.GUIDE}")

    def _copy_example(self):
        folder = QFileDialog.getExistingDirectory(self, "Où créer le dossier d'exemple ?", "")
        if not folder:
            return
        try:
            dat = guide.copy_example(folder)
        except OSError as e:
            self._warn(f"Le dossier d'exemple n'a pas pu être créé : {e}")
            return
        self.tabs.setCurrentIndex(0)
        self._set_dat(dat)
        show_card(self.card1, "ok", "<b>Exemple prêt</b> (données fictives) : cliquez sur « Importer et convertir »."
                  + small("Les fichiers Excel et DXF des étapes 2, 3 et 5 sont dans : " + os.path.dirname(dat)))
