# -*- coding: utf-8 -*-
"""Étape 2 : parcelles à borner (Excel « légible »), couleurs et avancement."""
from datetime import date

from qgis.PyQt.QtWidgets import QCheckBox

from ...core import joiner, monthly, styles, tracking
from ..widgets import TablePicker, button, hint, new_card, page, show_card, small, text_row
from .base import NO_TABLE, StepBase, recap_html


class LegibleStep(StepBase):
    TITLE = "Bornage légible"

    def build_legible(self):
        w, v = page()
        hint(v, "Choisissez l'Excel des parcelles à borner. Elles passent à « légible » et les couleurs s'appliquent.")
        self.pick2 = TablePicker()
        v.addWidget(self.pick2)
        self.keep_check = QCheckBox("Garder les parcelles déjà légibles (livraisons précédentes)")
        self.keep_check.setChecked(True)
        self.keep_check.setToolTip("Décochez pour repartir de zéro avec cet Excel, "
                                   "par exemple après une erreur de fichier.")
        v.addWidget(self.keep_check)
        self.tranche_edit = text_row(v, "Tranche", "ex. 24/12/2026 (vide = pas de tranche)")
        self.tranche_edit.setToolTip("Date du jour, proposée automatiquement et modifiable. "
                                     "Écrite dans le champ « Tranche » des nouvelles parcelles.")
        self._auto_tranche = ""
        self._refresh_tranche()
        button(v, "Joindre", self._run_legible)
        self.card2 = new_card(v)
        v.addStretch(1)
        return w

    def _refresh_tranche(self):
        """Date du jour (jj/mm/aaaa), sauf si l'utilisateur a saisi autre chose."""
        if self.tranche_edit.text() == self._auto_tranche:
            self._auto_tranche = date.today().strftime("%d/%m/%Y")
            self.tranche_edit.setText(self._auto_tranche)

    def _run_legible(self):
        table = self.pick2.table()
        if table is None:
            show_card(self.card2, "warn", NO_TABLE)
            return
        lyr = self._require_layer(self.card2)
        if lyr is None:
            return
        style_error = None
        with self._job(self.card2, "Échec de la jointure") as job:
            rec = joiner.join_legible(lyr, table, self.pick2.id_index(), self.keep_check.isChecked(),
                                      self.tranche_edit.text())
            tracking.ensure_date_field(lyr)     # avant le style, qui configure le formulaire
            try:
                styles.apply_parcelles_style(lyr)
            except Exception as e:              # la jointure est faite : le dire quand même
                style_error = e
            summary = monthly.progress_html(lyr)
        if not job.ok:
            return
        html = "<b>Jointure terminée</b><br>" + recap_html(rec)
        if style_error is None:
            html += small("Style appliqué. Les parcelles non légibles sont masquées : cochez « NOT LEGIBLE » dans la "
                          "légende pour les afficher. Le décompte apparaît à côté de chaque règle.")
        else:
            html += f"<br>Jointure faite, mais le style n'a pas pu être appliqué : {style_error}"
        show_card(self.card2, "ok" if style_error is None else "warn",
                  html + (f"<br><br>{summary}" if summary else ""))
