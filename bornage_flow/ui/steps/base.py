# -*- coding: utf-8 -*-
"""Ce que toutes les étapes partagent : couche de travail, dossier, messages, traitement avec avancement.

Chaque étape est une classe avec :
    TITLE               nom de l'onglet, sans numéro
    build_<nom>()       construit l'onglet et le retourne
    <nom>_shown()       facultatif : appelé quand l'utilisateur ouvre l'onglet
La fenêtre hérite de toutes les étapes : elles se partagent donc `self`.
"""
import os
from contextlib import contextmanager

from qgis.core import QgsCoordinateTransform, QgsProject
from qgis.PyQt.QtWidgets import QMessageBox

from ...core import layers, progress
from ...core.compat import enum
from ...core.log import log_ignored
from ...core.qfield import layer_file
from ..widgets import show_card, small

NO_LAYER = ("Aucune couche Parcelles trouvée.<br>Importez d'abord un fichier DAT (étape 1), "
            "ou chargez une couche contenant le champ « titref ».")
NO_TABLE = "Choisissez d'abord le fichier Excel."


def recap_html(rec):
    """Bilan d'une jointure (étapes 2 et 3)."""
    lines = [f"<b>{rec.merged}</b> parcelle(s) fusionnée(s) avec succès",
             f"▸ <b>{rec.only_layer}</b> parcelle(s) dans Parcelles, absentes de l'Excel",
             f"▸ <b>{rec.only_table}</b> parcelle(s) dans l'Excel, absentes de Parcelles"]
    lines += [f"▸ <b>{n}</b> {text}" for n, text in (
        (rec.kept, "déjà légible(s) auparavant, conservée(s)"),
        (rec.phones, "téléphone(s) saisi(s) sur le terrain, conservé(s)"),
        (rec.multi, "parcelle(s) avec plusieurs lignes (valeurs jointes par « | »)"),
        (rec.deduped, "parcelle(s) avec valeurs répétées : doublons supprimés")) if n]
    html = "<br>".join(lines)
    if rec.only_table_ids:
        more = " …" if rec.only_table > len(rec.only_table_ids) else ""
        html += small(f"Absents de Parcelles : {', '.join(rec.only_table_ids)}{more}")
    return html


class Job(object):
    ok = False


class StepBase(object):
    # ------------------------------------------------------------ messages
    def _warn(self, msg):
        QMessageBox.warning(self, "BornageFlow", msg)

    def _ask(self, msg):
        yes, no = (enum(QMessageBox, "StandardButton", n) for n in ("Yes", "No"))
        return QMessageBox.question(self, "BornageFlow", msg, yes | no, no) == yes

    @staticmethod
    def _choose(box, texts, default):
        """Numéro du bouton choisi ; le dernier annule (touche Échap)."""
        buttons = [box.addButton(text, enum(QMessageBox, "ButtonRole", role))
                   for text, role in zip(texts, ("AcceptRole", "DestructiveRole", "RejectRole"))]
        box.setDefaultButton(buttons[default])
        box.setEscapeButton(buttons[-1])
        (getattr(box, "exec", None) or box.exec_)()
        return next((i for i, b in enumerate(buttons) if b == box.clickedButton()), len(buttons) - 1)

    # ------------------------------------------------------------ traitement
    @contextmanager
    def _job(self, card, failure):
        """Exécute un traitement avec la barre d'avancement ; une erreur s'affiche dans la carte.

            with self._job(self.card, "Échec de l'import") as job:
                result = core.fonction(...)
            if job.ok:
                show_card(...)
        """
        job, error = Job(), None
        self.busy.start()
        try:
            with progress.listening(self.busy.step):
                yield job
            job.ok = True
        except Exception as e:
            error = e
        finally:
            self.busy.stop()
        if error is not None:
            show_card(card, "err", f"<b>{failure}</b><br>{error}")

    # ------------------------------------------------------------ couche et dossier de travail
    def _work_layer(self):
        """Couche Parcelles : celle de l'étape 1, sinon une couche du projet ayant le champ titref."""
        lyr = QgsProject.instance().mapLayer(self._parcelles_id) if self._parcelles_id else None
        if lyr is not None and lyr.isValid():
            return lyr
        return next(iter(layers.find_parcelles()), None)

    def _require_layer(self, card):
        """Couche de travail, ou None après avoir affiché le message."""
        lyr = self._work_layer()
        if lyr is None:
            show_card(card, "warn", NO_LAYER)
        return lyr

    def _work_dir(self):
        """Dossier du GeoPackage des Parcelles (valable aussi sur un projet rouvert), sinon celui du projet."""
        lyr = self._work_layer()
        path = layer_file(lyr) if lyr is not None else None
        if path and os.path.isfile(path):
            return os.path.dirname(path)
        return next((d for d in (self._out_dir, QgsProject.instance().homePath()) if d and os.path.isdir(d)), "")

    def _zoom_to(self, layer):
        """Zoom sur la couche, en convertissant l'emprise vers le CRS du canvas (ex. fonds en EPSG:3857)."""
        canvas = self.iface.mapCanvas()
        ext = layer.extent()
        dest = canvas.mapSettings().destinationCrs()
        if dest.isValid() and layer.crs().isValid() and dest != layer.crs():
            try:
                tr = QgsCoordinateTransform(layer.crs(), dest, QgsProject.instance().transformContext())
                ext = tr.transformBoundingBox(ext)
            except Exception:
                log_ignored("(ui/steps/base.py)")
        canvas.setExtent(ext)
        canvas.refresh()
