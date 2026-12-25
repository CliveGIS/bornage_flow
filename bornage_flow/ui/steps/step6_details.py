# -*- coding: utf-8 -*-
"""Étape 6 : groupe DETAILS_BORNAGE."""
import os

from qgis.PyQt.QtWidgets import QFileDialog

from ...core import details as core
from ..widgets import button, hint, new_card, notes_html, page, path_rows, show_card, small
from .base import StepBase


class DetailsStep(StepBase):
    TITLE = "Détails"

    def build_details(self):
        w, v = page()
        hint(v, "Crée trois couches (polygones, lignes, points) pour dessiner les détails du terrain. "
                "Les détails existants sont conservés.")
        (self.det_dir,) = path_rows(v, ("Dossier", "Dossier où enregistrer DETAILS_BORNAGE.gpkg", self._browse_details))
        button(v, "Créer le groupe DETAILS_BORNAGE", self._run_details)
        self.card6 = new_card(v)
        v.addStretch(1)
        return w

    def details_shown(self):
        if not self.det_dir.text().strip():
            self.det_dir.setText(self._work_dir())

    def _browse_details(self, edit):
        path = QFileDialog.getExistingDirectory(self, "Dossier du GeoPackage DETAILS_BORNAGE",
                                                edit.text().strip() or self._work_dir())
        if path:
            edit.setText(path)

    def _run_details(self):
        self.details_shown()
        with self._job(self.card6, "Échec de la création du groupe") as job:
            res = core.setup(self.det_dir.text().strip())
        if not job.ok:
            return
        head = "Groupe créé" if res.created else "Groupe rechargé (GeoPackage existant conservé)"
        rows = "<br>".join(f"▸ <b>{k}</b> : {res.counts[k]} entité(s)" for k in core.KINDS)
        show_card(self.card6, "warn" if res.warnings else "ok",
                  f"<b>{head}</b> — DETAILS_BORNAGE<br>{rows}"
                  + small(f"{os.path.basename(res.gpkg_path)}<br>Dossier : {os.path.dirname(res.gpkg_path)}<br>"
                          "Pour ajouter un détail : sélectionnez la couche, activez l'édition (crayon), dessinez "
                          "l'objet puis renseignez « Name ».") + notes_html(res.warnings))
