# -*- coding: utf-8 -*-
"""Étape 8 : projet enregistré et ZIP léger pour QField."""
import os

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import QApplication, QFileDialog

from ...core import qfield as core
from ..widgets import button, hint, new_card, notes_html, page, path_rows, show_card, small
from .base import StepBase


class QFieldStep(StepBase):
    TITLE = "QField"
    QF_BIG = 300 * 1024 * 1024      # taille des couches au-delà de laquelle une confirmation est demandée

    def build_qfield(self):
        w, v = page()
        hint(v, "Enregistre le projet et crée un ZIP léger pour QField : seulement les couches du projet.<br>"
                "<b>Récupérez d'abord les saisies des téléphones.</b>")
        (self.qf_dir,) = path_rows(
            v, ("Dossier de travail", "Dossier du DAT (rempli automatiquement)", self._browse_qfield))
        button(v, "Enregistrer le projet et créer le ZIP", self._run_qfield)
        self.card8 = new_card(v)
        self.qf_open = button(v, "Ouvrir le dossier", self._open_qfield_dir, "")
        self.qf_open.setVisible(False)
        v.addStretch(1)
        self._qf_auto = ""
        return w

    def qfield_shown(self):
        """À l'ouverture de l'onglet : suit le dossier des Parcelles, sinon garde le choix de l'utilisateur."""
        auto = self._work_dir()
        if auto and auto != self._qf_auto:
            self._qf_auto = auto
            self._set_qfield_dir(auto)

    def _set_qfield_dir(self, folder):
        if folder != self.qf_dir.text():
            self.qf_open.setVisible(False)
            self.card8.setVisible(False)
        self.qf_dir.setText(folder)

    def _browse_qfield(self, edit):
        path = QFileDialog.getExistingDirectory(self, "Dossier de travail", edit.text())
        if path:
            self._set_qfield_dir(path)

    def _open_qfield_dir(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.qf_dir.text()))

    def _default_qfield_name(self, folder):
        cur = core.current_project_in(folder)
        if cur:
            return cur
        lyr = self._work_layer()
        path = core.layer_file(lyr) if lyr is not None else None
        stem = os.path.splitext(os.path.basename(path))[0] if path else ""
        if stem.endswith("_parcelles"):
            stem = stem[:-len("_parcelles")]
        return (stem or os.path.basename(folder) or "Bornage") + ".qgz"

    def _run_qfield(self):
        folder = self.qf_dir.text()
        if not folder:
            show_card(self.card8, "warn", "Importez d'abord un fichier DAT (étape 1), ou choisissez le dossier.")
            return
        self.qf_open.setVisible(False)
        filename = self._default_qfield_name(folder)
        if (os.path.exists(os.path.join(folder, filename))
                and core.current_project_in(folder).lower() != filename.lower()
                and not self._ask(f"Un autre projet « {filename} » existe déjà dans ce dossier. Le remplacer ?")):
            return
        size = core.layers_size()
        if size > self.QF_BIG and not self._ask(
                f"Les couches du projet pèsent {core.human_size(size)}.\n\nCréer quand même le ZIP ?"):
            return
        with self._job(self.card8, "Échec de l'export QField") as job:
            res = core.build(folder, filename, self._work_layer())
        if not job.ok:
            return
        show_card(self.card8, "warn" if res.warnings else "ok", self._qfield_html(res, folder))
        self.qf_open.setVisible(True)
        QApplication.processEvents()                # la mise en page doit être à jour avant de défiler
        self.tabs.currentWidget().ensureWidgetVisible(self.qf_open)

    @staticmethod
    def _qfield_html(res, folder):
        html = (f"<b>Projet enregistré et ZIP prêt à envoyer</b><br>"
                f"▸ Projet : <b>{os.path.basename(res.project_path)}</b><br>"
                f"▸ ZIP : <b>{os.path.basename(res.zip_path)}</b> — {res.n_files} fichier(s), "
                f"{core.human_size(res.size)}" + small(f"Dossier : {folder}"))
        if res.left_out:
            kinds = sorted({os.path.splitext(f)[1].lower() for f in res.left_out} - {""})
            html += small(f"ZIP léger : {len(res.left_out)} fichier(s) inutile(s) sur le terrain non inclus "
                          f"({', '.join(kinds)}).")
        if res.copied:
            html += small("Copié dans ce dossier (le projet utilise maintenant ces copies) : " + ", ".join(res.copied))
        html += small("Formulaire : Statut, Observation, Téléphone, bouton Apple Maps, titref, Date, "
                      "puis les autres champs.")
        if res.search_button:
            html += small("Dans QField : bouton « N° » pour chercher une parcelle, « Bilan » pour le jour et le mois. "
                          "La date de l'export s'y affiche.")
        if res.tel_created:
            html += small("Aucun champ téléphone trouvé : « Téléphone » (vide) a été ajouté aux Parcelles.")
        return html + notes_html(res.warnings)
