# -*- coding: utf-8 -*-
"""Étape 4 : champs affichés dans l'étiquette des Parcelles."""
from qgis.PyQt.QtWidgets import QComboBox, QLabel

from ...core import styles
from ...core.constants import F_LEGIBLE
from ..widgets import button, grid, hint, new_card, page, show_card
from .base import StepBase

# (clé du style, libellé, facultatif ?)
LABEL_ROWS = (("id", "Titref", False), ("nom", "Nom requérant", True), ("prenom", "Prénom requérant", True),
              ("parcelle", "Nom parcelle", True), ("dxf", "Consistance DXF", True))


class EtiquetteStep(StepBase):
    TITLE = "Étiquette"

    def build_etiquette(self):
        w, v = page()
        hint(v, "Choisissez ce qui s'affiche sur chaque parcelle. L'observation s'ajoute en rouge.")
        g = grid(v)
        self.lbl_combos = {}
        for r, (key, text, _optional) in enumerate(LABEL_ROWS):
            self.lbl_combos[key] = QComboBox()
            g.addWidget(QLabel(text), r, 0)
            g.addWidget(self.lbl_combos[key], r, 1)
        button(v, "Appliquer l'étiquette", self._run_label)
        self.card4 = new_card(v)
        v.addStretch(1)
        self._refresh_label_fields()
        return w

    def etiquette_shown(self):
        self._refresh_label_fields()

    def _refresh_label_fields(self):
        """Remplit les listes avec les champs actuels de Parcelles (garde le choix mémorisé)."""
        lyr = self._work_layer()
        names = [f.name() for f in lyr.fields() if f.name().lower() != "fid"] if lyr is not None else []
        chosen = styles.get_label_map(lyr) if lyr is not None else {}
        for key, _text, optional in LABEL_ROWS:
            cb = self.lbl_combos[key]
            cb.blockSignals(True)
            cb.clear()
            if optional:
                cb.addItem("— aucun —", "")
            for n in names:
                cb.addItem(n, n)
            cb.setCurrentIndex(max(0, cb.findData(chosen.get(key, ""))))
            cb.blockSignals(False)

    def _run_label(self):
        lyr = self._require_layer(self.card4)
        if lyr is None:
            return
        if lyr.fields().indexOf(F_LEGIBLE) < 0:
            show_card(self.card4, "warn", "Faites d'abord l'étape 2 : le style de bornage s'appuie sur "
                                          "le champ « Bornage_Legible ».")
            return
        chosen = {k: (cb.itemData(cb.currentIndex()) or "") for k, cb in self.lbl_combos.items()}
        if not chosen["id"]:
            show_card(self.card4, "warn", "Choisissez le champ titref.")
            return
        with self._job(self.card4, "Échec de l'étiquette") as job:
            used = styles.apply_parcelles_style(lyr, chosen)
        if job.ok:
            show_card(self.card4, "ok", "<b>Étiquette appliquée</b><br>" + " + ".join(used))
