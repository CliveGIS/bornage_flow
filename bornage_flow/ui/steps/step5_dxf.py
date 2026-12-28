# -*- coding: utf-8 -*-
"""Étape 5 : plan parcellaire DXF, nettoyage des layers et contenu de chaque parcelle."""
import os

from qgis.core import QgsProject, QgsVectorLayer
from qgis.PyQt.QtWidgets import QFileDialog, QListWidget, QMessageBox

from ...core import dxf as core
from ...core import layers, styles
from ...core.compat import enum
from ...core.constants import BACKUP_DIR, DXF_NAME, F_LEGIBLE
from ..widgets import (
    add_choice, button, choices, heading, hint, new_card, notes_html, page, path_rows, show_card, small,
)
from .base import StepBase

NO_DXF = "Importez d'abord les lignes du DXF (bouton « Importer les lignes »)."
SHOWN = 15          # parcelles listées dans la carte


def _by_layer(counts, text):
    """« 12 doublon(s) superposé(s) retiré(s) : 9 PUITS, 3 SENTIER », ou ''."""
    if not counts:
        return ""
    parts = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return notes_html([f"{sum(counts.values())} {text} : " + ", ".join(f"{n} {name}" for name, n in parts)])


class DxfStep(StepBase):
    TITLE = "DXF"

    def build_dxf(self):
        w, v = page()
        hint(v, "Importez le plan parcellaire (DXF), supprimez les layers inutiles, puis détectez "
                "ce que contient chaque parcelle.")
        (self.dxf_edit,) = path_rows(v, ("Fichier DXF", "Plan parcellaire .dxf", self._browse_dxf))
        button(v, "Importer les lignes", self._run_dxf_import)
        self.card5a = new_card(v)
        heading(v, "Layers à supprimer")
        self.dxf_list = QListWidget()
        self.dxf_list.setMinimumHeight(100)
        v.addWidget(self.dxf_list, 1)
        button(v, "Supprimer les layers cochés", self._run_dxf_delete, "")
        self.card5b = new_card(v)
        heading(v, "Chevauchement avec les parcelles")
        button(v, "Détecter les entités par parcelle", self._run_dxf_intersect)
        self.card5c = new_card(v)
        return w

    def _browse_dxf(self, edit):
        path, _ = QFileDialog.getOpenFileName(self, "Plan parcellaire DXF", "", "DXF (*.dxf *.DXF);;Tous (*)")
        if path:
            edit.setText(path)

    def _require_dxf(self, card):
        """Couche DXF du projet, ou None après avoir affiché le message."""
        prj = QgsProject.instance()
        found = [prj.mapLayer(self._dxf_id)] if self._dxf_id else []
        for lyr in found + prj.mapLayersByName(DXF_NAME):
            if isinstance(lyr, QgsVectorLayer) and lyr.isValid():
                return lyr
        show_card(card, "warn", NO_DXF)
        return None

    def _fill_dxf_layers(self, layer):
        self.dxf_list.clear()
        for name, n in core.layer_counts(layer):
            add_choice(self.dxf_list, f"{name}   ·   {n} entité(s)", name, core.repeats_parcels(name))

    def _run_dxf_import(self):
        path = self.dxf_edit.text().strip()
        if not os.path.isfile(path):
            show_card(self.card5a, "warn", "Choisissez d'abord un fichier DXF.")
            return
        if not os.access(os.path.dirname(path), os.W_OK):
            show_card(self.card5a, "err", "Le dossier du DXF n'est pas accessible en écriture.")
            return
        self._out_dir = self._out_dir or os.path.dirname(path)
        with self._job(self.card5a, "Échec de l'import DXF") as job:
            res = core.import_lines(path)
            styles.apply_dxf_style(res.layer)
            layers.add_to_project(res.layer, bottom=True)
            self._dxf_id = res.layer.id()
            self._fill_dxf_layers(res.layer)
        if job.ok:
            show_card(self.card5a, "ok",
                      f"<b>{res.n_lines}</b> ligne(s) importée(s) — <b>{res.n_ignored}</b> autre(s) entité(s) "
                      f"(points, textes…) ignorée(s)." + small(os.path.basename(res.gpkg_path))
                      + _by_layer(res.duplicates, "doublon(s) superposé(s) retiré(s)")
                      + _by_layer(res.replaced, "ancien(s) tronçon(s) remplacé(s) par la ligne complète"))

    def _run_dxf_delete(self):
        lyr = self._require_dxf(self.card5b)
        if lyr is None:
            return
        names = choices(self.dxf_list)
        if not names:
            show_card(self.card5b, "warn", "Cochez au moins un layer à supprimer.")
            return
        with self._job(self.card5b, "Échec de la suppression") as job:
            n = core.delete_layers(lyr, names)
            self._fill_dxf_layers(lyr)
            styles.apply_dxf_style(lyr)
        if job.ok:
            show_card(self.card5b, "ok", f"<b>{n}</b> entité(s) supprimée(s) : {', '.join(names)}.")

    def _run_dxf_intersect(self):
        lyr = self._require_layer(self.card5c)
        dxf = self._require_dxf(self.card5c) if lyr is not None else None
        if dxf is None:
            return
        legible, style_error = lyr.fields().indexOf(F_LEGIBLE) >= 0, None
        with self._job(self.card5c, "Échec de la détection") as job:
            rec = core.detect(lyr, dxf)
        if not job.ok:
            return
        keep = self._ask_consistance(rec.changes)
        if keep is None:
            show_card(self.card5c, "warn", "Détection annulée : aucune parcelle n'a été modifiée.")
            return
        with self._job(self.card5c, "Échec de la détection") as job:
            core.apply(lyr, rec, keep)
            if rec.changes:
                lyr.selectByIds([c.fid for c in rec.changes])       # visibles tout de suite sur la carte
            if legible:
                try:
                    styles.apply_parcelles_style(lyr)       # ajoute la ligne « Consistance DXF » à l'étiquette
                except Exception as e:
                    style_error = e
        if not job.ok:
            return
        html = (f"<b>{rec.with_dxf}</b> parcelle(s) avec entités DXF (champ « Consistance DXF » renseigné)<br>"
                f"▸ <b>{rec.without_dxf}</b> parcelle(s) sans aucune entité")
        if rec.by_layer:
            top = sorted(rec.by_layer.items(), key=lambda kv: -kv[1])[:10]
            html += small("Parcelles concernées par layer : " + ", ".join(f"{k} ({n})" for k, n in top))
        html += _by_layer(rec.duplicates, "doublon(s) superposé(s) compté(s) une seule fois")
        if rec.recounted:
            html += small(f"{rec.recounted} parcelle(s) déjà positive(s) ou négative(s) : même contenu, maintenant "
                          "compté par objet (1 poteau = 1, 1 sentier = 1).")
        if rec.backup:
            html += small(f"Copie de sécurité : {BACKUP_DIR}/{os.path.basename(rec.backup)}")
        if style_error is not None:
            html += f"<br>Champ rempli, mais l'étiquette n'a pas pu être mise à jour : {style_error}"
        elif legible:
            html += small("Étiquette mise à jour : la consistance DXF s'affiche sous le nom.")
        else:
            html += small("Faites l'étape 2 pour que l'étiquette affiche la consistance DXF.")
        self._refresh_label_fields()
        if rec.changes:
            html += notes_html(
                [f"{len(rec.changes)} parcelle(s) déjà positive(s) ou négative(s) à vérifier, sélectionnée(s) sur la "
                 f"carte ({'ancienne consistance gardée' if keep else 'consistance mise à jour'}) :"]
                + [f"▸ {c}" for c in rec.changes[:SHOWN]]
                + ([f"et {len(rec.changes) - SHOWN} autre(s)."] if len(rec.changes) > SHOWN else []))
        show_card(self.card5c, "ok" if style_error is None else "warn", html)

    def _ask_consistance(self, changes):
        """Parcelles déjà bornées : True = garder l'ancienne consistance, False = mettre à jour, None = annulé."""
        if not changes:
            return False
        box = QMessageBox(self)
        box.setWindowTitle("BornageFlow — le plan a changé")
        box.setIcon(enum(QMessageBox, "Icon", "Warning"))
        box.setText(f"{len(changes)} parcelle(s) déjà positive(s) ou négative(s) n'ont plus le même contenu "
                    "dans ce DXF. Mettre à jour leur consistance ?")
        box.setInformativeText("Le statut, l'observation et les dates sont gardés dans les deux cas. "
                               "La liste est dans les détails.")
        box.setDetailedText("Parcelle ; statut ; avant → après\n" + "\n".join(str(c) for c in changes))
        return (True, False, None)[self._choose(
            box, ("Non, garder l'ancienne", "Oui, mettre à jour", "Annuler"), 0)]
