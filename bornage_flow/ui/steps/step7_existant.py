# -*- coding: utf-8 -*-
"""Étape 7 : couches de référence = existant cadastral (riverains) et fonds de carte."""
import os

from qgis.PyQt.QtWidgets import QFileDialog

from ...core import basemaps, existant
from ..widgets import button, heading, hint, new_card, notes_html, page, path_rows, show_card, small
from .base import StepBase


class ExistantStep(StepBase):
    TITLE = "Existant"

    def build_existant(self):
        w, v = page()
        heading(v, "Existant cadastral")
        hint(v, "Ajoute les titres et les bornes existants pour consulter les riverains. "
                "Une seule fois par projet : le groupe reste décoché.")
        self.ex_edits = path_rows(v, ("Titres", "Polygones des titres (.shp)", self._browse_existant),
                                  ("Bornes", "Points des bornes (.shp), facultatif", self._browse_existant))
        button(v, "Ajouter l'existant cadastral", self._run_existant)
        self.card7a = new_card(v)
        heading(v, "Fonds de carte")
        hint(v, "Ajoute trois images satellite sous vos couches. Internet est nécessaire.")
        button(v, "Ajouter les fonds de carte", self._run_basemaps)
        self.card7 = new_card(v)
        v.addStretch(1)
        return w

    def _browse_existant(self, edit):
        start = next((os.path.dirname(e.text()) for e in [edit] + self.ex_edits if e.text()), "")
        path, _ = QFileDialog.getOpenFileName(self, "Existant cadastral", start,
                                              "Shapefile, GeoPackage (*.shp *.SHP *.gpkg);;Tous (*)")
        if path:
            edit.setText(path)

    def _run_existant(self):
        paths = [e.text() for e in self.ex_edits if e.text()]
        if not paths:
            show_card(self.card7a, "warn", "Choisissez d'abord le fichier des titres.")
            return
        lyr = self._require_layer(self.card7a)
        if lyr is None:
            return
        with self._job(self.card7a, "Échec de l'ajout") as job:
            res = existant.setup(paths, self._work_dir(), lyr)
        if not job.ok:
            return
        rows = "<br>".join(f"▸ <b>{n}</b> {name.lower()}" for name, n in res.counts.items())
        show_card(self.card7a, "warn" if res.warnings else "ok",
                  f"<b>Groupe « Existant Cadastral » ajouté</b><br>{rows}"
                  + small("Cochez le groupe dans la légende pour voir les riverains.") + notes_html(res.warnings))

    def _run_basemaps(self):
        with self._job(self.card7, "Échec de l'ajout") as job:
            res = basemaps.add_basemaps()
        if not job.ok:
            return
        shown = {name for name, _url, _zmin, _zmax, visible in basemaps.BASEMAPS if visible}
        rows = "<br>".join(f"▸ {n}" + (" — <b>affiché</b>" if n in shown else " — décoché") for n in res.added)
        show_card(self.card7, "warn" if res.failed else "ok",
                  f"<b>Groupe BASEMAPS ajouté</b> (en bas de la légende)<br>{rows}"
                  + notes_html(["Non chargé : " + ", ".join(res.failed)] if res.failed else []))
