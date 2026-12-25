# -*- coding: utf-8 -*-
"""Étape 3 : jointure de l'état juridique (nom, prénom, téléphone…)."""
from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QListWidget

from ...core import joiner, layers
from ..widgets import (
    CHECKED, UNCHECKED, TablePicker, add_choice, button, choices, hint, new_card, page, show_card, small,
)
from .base import NO_TABLE, StepBase, recap_html


class JuridiqueStep(StepBase):
    TITLE = "État juridique"

    def build_juridique(self):
        w, v = page()
        hint(v, "Choisissez l'Excel « État juridique » : il ajoute nom, prénom, téléphone… aux parcelles. "
                "Une case vide n'efface rien.")
        self.pick3 = TablePicker()
        self.pick3.loaded.connect(self._fill_fields)
        self.pick3.idcol.currentIndexChanged.connect(self._fill_fields)
        v.addWidget(self.pick3)
        row = QHBoxLayout()
        row.addWidget(QLabel("Champs à joindre"))
        row.addStretch(1)
        button(row, "Tout", lambda: self._set_all(CHECKED), "link")
        button(row, "Aucun", lambda: self._set_all(UNCHECKED), "link")
        v.addLayout(row)
        self.fields_list = QListWidget()
        self.fields_list.setMinimumHeight(110)
        v.addWidget(self.fields_list, 1)
        button(v, "Joindre", self._run_juridique)
        self.card3 = new_card(v)
        return w

    def _fill_fields(self):
        table = self.pick3.table()
        self.fields_list.clear()
        for i, name in enumerate(table.fields if table is not None else []):
            if i != self.pick3.id_index():
                add_choice(self.fields_list, name, i, True)

    def _set_all(self, state):
        for i in range(self.fields_list.count()):
            self.fields_list.item(i).setCheckState(state)

    def _run_juridique(self):
        table = self.pick3.table()
        if table is None:
            show_card(self.card3, "warn", NO_TABLE)
            return
        lyr = self._require_layer(self.card3)
        if lyr is None:
            return
        with self._job(self.card3, "Échec de la jointure") as job:
            rec = joiner.join_etat_juridique(lyr, table, self.pick3.id_index(), choices(self.fields_list))
            layers.setup_form(lyr)          # les champs joints prennent leur place dans le formulaire
            layers.persist_style(lyr)
        if not job.ok:
            return
        show_card(self.card3, "ok", f"<b>Jointure terminée</b> — {len(rec.added_fields)} champ(s) ajouté(s)<br>"
                  + recap_html(rec) + small("Étape suivante : choisissez les champs de l'étiquette (onglet 4)."))
        self._refresh_label_fields()
