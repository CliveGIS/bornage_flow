# -*- coding: utf-8 -*-
"""Étape 1 : import du DAT, ou mise à jour des Parcelles avec une nouvelle livraison."""
import os

from qgis.core import QgsProject
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox

from ...core import layers, monthly, styles
from ...core.compat import enum
from ...core.constants import BACKUP_DIR
from ...core.dat_parser import parse_dat, parse_prefixes, scan_prefixes
from ...core.qfield import layer_file
from ..widgets import button, hint, new_card, notes_html, page, path_rows, show_card, small, text_row
from .base import StepBase

MAX_NOTES = 8


class ImportStep(StepBase):
    TITLE = "Import DAT"

    def build_import(self):
        w, v = page()
        hint(v, "Choisissez le DAT : il crée les Parcelles et les Bornes. "
                "Pour une nouvelle livraison, ouvrez d'abord le projet en cours.")
        (self.dat_edit,) = path_rows(v, ("Fichier DAT", "Fichier .dat / .txt", self._browse_dat))
        self.prefix_edit = text_row(v, "Préfixe à supprimer",
                                    "ex. P, Plle — détecté automatiquement, modifiable (vide = aucun)")
        self.prefix_info = hint(v, "Le titref est un numéro seul (774). Un préfixe comme P774 est détecté "
                                   "et retiré à l'import.")
        button(v, "Importer et convertir", self._run_import)
        self.card1 = new_card(v)
        v.addStretch(1)
        return w

    def _browse_dat(self, _edit):
        path, _ = QFileDialog.getOpenFileName(self, "Fichier DAT/TXT", "",
                                              "DAT / TXT (*.dat *.DAT *.txt *.TXT);;Tous (*)")
        if path:
            self._set_dat(path)

    def _set_dat(self, path):
        self.dat_edit.setText(path)
        self._detect_prefix(path)

    def _detect_prefix(self, path):
        """Détection automatique du préfixe (P, Plle…) devant les numéros de titref."""
        try:
            found = scan_prefixes(path)
        except Exception:
            self.prefix_edit.clear()
            self.prefix_info.setText("Détection du préfixe impossible (le fichier sera contrôlé à l'import).")
            return
        self.prefix_edit.setText(", ".join(p for p, _ in found))
        self.prefix_info.setText(
            "Préfixe détecté : " + ", ".join(f"<b>{p}</b> ({n} titref)" for p, n in found)
            + ". Il sera supprimé à l'import ; corrigez ou videz le champ si besoin."
            if found else "Aucun préfixe détecté : les titref sont déjà des numéros seuls.")

    def _run_import(self):
        path = self.dat_edit.text().strip()
        if not os.path.isfile(path):
            show_card(self.card1, "warn", "Choisissez d'abord un fichier DAT/TXT.")
            return
        out_dir = os.path.dirname(path)
        self._out_dir = out_dir
        if not os.access(out_dir, os.W_OK):
            show_card(self.card1, "err", f"Le dossier du fichier DAT n'est pas accessible en écriture :<br>{out_dir}")
            return
        stem = os.path.splitext(os.path.basename(path))[0]
        target = os.path.join(out_dir, f"{stem}_parcelles.gpkg")
        with self._job(self.card1, "Échec de l'import") as job:
            result = parse_dat(path, parse_prefixes(self.prefix_edit.text()))
            old = monthly.previous_layer(self._work_layer(), target)
            plan = monthly.make_plan(old, result) if old is not None else None
        if not job.ok:
            return
        if plan is not None and plan.n_done:            # du travail existe déjà : ne jamais l'écraser en silence
            choice = self._ask_update(plan)
            if choice == "update":
                keep = self._ask_limits([c for c in plan.changes if c.done])
                if keep is not None:
                    self._run_update(plan.layer, result, keep)
            if choice != "new":
                return
        self._create(result, out_dir, stem, target, plan is not None and plan.n_done)

    def _create(self, result, out_dir, stem, target, keep_copy):
        saved = ""
        with self._job(self.card1, "Échec de l'import") as job:
            if keep_copy and os.path.isfile(target):
                saved = monthly.backup(target)
            layers.prepare_project_crs()
            exp = layers.export(result, out_dir, stem)
            layers.add_to_project(exp.parcelles)
            self._add_bornes(exp.bornes)
            self._parcelles_id = exp.parcelles.id()
            self._zoom_to(exp.parcelles)
        if not job.ok:
            return
        notes = self._dat_notes(result)
        if saved:
            notes.append(f"Ancien fichier sauvegardé : {BACKUP_DIR}/{os.path.basename(saved)}")
        if exp.skipped:
            notes.append(f"{len(exp.skipped)} parcelle(s) sans polygone valide ignorée(s).")
        stripped = ", ".join(f"{p} ({n})" for p, n in result.stripped.items())
        show_card(self.card1, "ok",
                  f"<b>Fichier importé avec succès</b><br>"
                  f"<b>{exp.n_parcelles}</b> Parcelles + <b>{exp.n_bornes}</b> Bornes — fichiers prêts."
                  + small(f"{os.path.basename(exp.gpkg_path)}<br>{os.path.basename(exp.csv_path)}<br>"
                          f"Dossier : {out_dir}")
                  + (f"<br>Préfixe supprimé : {stripped}" if stripped else "") + notes_html(notes[:MAX_NOTES]))
        self.tabs.setCurrentIndex(1)

    def _run_update(self, lyr, result, keep_limits):
        with self._job(self.card1, "Échec de la mise à jour") as job:
            res = monthly.update(lyr, result, keep_limits)
            if QgsProject.instance().mapLayer(lyr.id()) is None:     # rechargée depuis le dossier
                layers.prepare_project_crs()
                layers.add_to_project(lyr)
                layers.enable_feature_count(lyr)
            self._add_bornes(res.bornes)
            self._parcelles_id = lyr.id()
            self._out_dir = os.path.dirname(layer_file(lyr))         # le dossier de travail ne change pas
            self._zoom_to(lyr)
        if not job.ok:
            return
        notes = []
        for kept, text in ((True, "anciennes limites gardées, à vérifier"), (False, "limites mises à jour")):
            names = [c.titref for c in res.changes if (keep_limits and c.done) == kept]
            if names:
                notes.append(f"{len(names)} parcelle(s), {text} : {', '.join(names[:30])}"
                             + (f" et {len(names) - 30} autre(s)." if len(names) > 30 else "."))
        notes += self._dat_notes(result)
        if res.skipped:
            notes.append(f"{len(res.skipped)} parcelle(s) du DAT sans polygone valide : non dessinée(s).")
        if res.n_absent:
            notes.append(f"{res.n_absent} parcelle(s) absentes de ce DAT : conservées.")
        show_card(self.card1, "ok",
                  f"<b>Parcelles mises à jour</b><br><b>{res.n_kept}</b> conservée(s) avec leurs résultats + "
                  f"<b>{res.n_added}</b> nouvelle(s) · {res.n_bornes} Bornes"
                  + small(f"{os.path.basename(layer_file(lyr))}<br>Dossier : {self._out_dir}<br>"
                          f"Copie de sécurité : {BACKUP_DIR}/{os.path.basename(res.backup)}")
                  + notes_html(notes[:MAX_NOTES]))
        if not res.changes:         # sinon, rester ici : la liste est à lire
            self.tabs.setCurrentIndex(1)

    @staticmethod
    def _add_bornes(bornes):
        styles.apply_bornes_style(bornes)
        layers.add_to_project(bornes, visible=False)        # décochée par défaut

    @staticmethod
    def _dat_notes(result):
        notes, dup = list(result.warnings), monthly.duplicates(result)
        if dup:
            notes.append("Titref en double dans le DAT, à vérifier : "
                         + ", ".join(f"{k} ({n} fois)" for k, n in dup[:10]) + (" …" if len(dup) > 10 else ""))
        return notes

    def _ask_update(self, plan):
        """'update', 'new' ou '' (annulé)."""
        box = QMessageBox(self)
        box.setWindowTitle("BornageFlow — nouvelle livraison")
        box.setText("Une couche Parcelles contient déjà du travail "
                    f"({plan.n_done} parcelle(s) traitée(s) ou légible(s)).")
        info = (f"Avec ce DAT :\n• {plan.n_common} parcelle(s) déjà présentes : résultats conservés\n"
                f"• {plan.n_new} nouvelle(s) parcelle(s) ajoutée(s)\n")
        if plan.n_absent:
            info += f"• {plan.n_absent} parcelle(s) absentes de ce DAT : conservées\n"
        if not plan.n_common:
            info += "\nAttention : aucun numéro en commun. Est-ce bien la même sous-zone ?\n"
        if plan.changes:
            n_done = sum(c.done for c in plan.changes)
            info += f"\nAttention : {len(plan.changes)} parcelle(s) ont des limites différentes dans ce DAT\n"
            if n_done:
                info += f"• {n_done} déjà positive(s) ou négative(s) : vous choisirez les limites ensuite\n"
            if n_done < len(plan.changes):
                info += f"• {len(plan.changes) - n_done} autre(s) : nouvelles limites\n"
            info += "La liste est dans les détails.\n"
            box.setIcon(enum(QMessageBox, "Icon", "Warning"))
            box.setDetailedText(self._changes_text(plan.changes))
        box.setInformativeText(info + "\nUne copie de sécurité est faite avant toute modification.")
        return ("update", "new", "")[self._choose(
            box, ("Mettre à jour", "Nouvelle couche", "Annuler"), 0 if plan.n_common else 2)]

    def _ask_limits(self, changes):
        """Parcelles déjà bornées : True = garder les anciennes limites, False = remplacer, None = annulé."""
        if not changes:
            return True
        box = QMessageBox(self)
        box.setWindowTitle("BornageFlow — limites différentes")
        box.setIcon(enum(QMessageBox, "Icon", "Warning"))
        box.setText(f"{len(changes)} parcelle(s) déjà positive(s) ou négative(s) ont des limites différentes "
                    "dans le nouveau DAT. Remplacer les anciennes limites ?")
        box.setInformativeText("Le statut, l'observation et les dates sont gardés dans les deux cas.")
        box.setDetailedText(self._changes_text(changes))
        return (True, False, None)[self._choose(
            box, ("Non, garder les anciennes", "Oui, remplacer", "Annuler"), 0)]

    @staticmethod
    def _changes_text(changes):
        return "Parcelle ; statut ; plus grand écart\n" + "\n".join(
            f"{c.titref} ; {c.statut} ; {c.gap:.2f} m" for c in changes)

    @staticmethod
    def _choose(box, texts, default):
        """Numéro du bouton choisi ; le dernier annule (touche Échap)."""
        buttons = [box.addButton(text, enum(QMessageBox, "ButtonRole", role))
                   for text, role in zip(texts, ("AcceptRole", "DestructiveRole", "RejectRole"))]
        box.setDefaultButton(buttons[default])
        box.setEscapeButton(buttons[-1])
        (getattr(box, "exec", None) or box.exec_)()
        return next((i for i, b in enumerate(buttons) if b == box.clickedButton()), len(buttons) - 1)
