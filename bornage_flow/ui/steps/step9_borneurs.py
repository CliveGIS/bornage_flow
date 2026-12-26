# -*- coding: utf-8 -*-
"""Étape 9 : borneur et date de bornage des parcelles, repris d'un Excel."""
import os

from ...core import borneurs as core
from ...core.constants import BACKUP_DIR, STATUTS
from ..widgets import TablePicker, button, hint, new_card, notes_html, page, show_card, small
from .base import NO_TABLE, StepBase

SHOWN = 15          # numéros listés dans un message
LABELS = {value: label for label, value in STATUTS}


def _list(items):
    return ", ".join(items[:SHOWN]) + (" …" if len(items) > SHOWN else "")


def _statuts(counts):
    """« Positif 12 · Négatif 3 »"""
    return " · ".join(f"{LABELS[s]} <b>{counts[s]}</b>" for s in core.CONCERNED)


class BorneursStep(StepBase):
    TITLE = "Borneurs"

    def build_borneurs(self):
        w, v = page()
        hint(v, "Choisissez l'Excel avec trois colonnes : titref, borneur et date de bornage (jj/mm/aaaa). "
                "Seules les parcelles Positif et Négatif de même titref sont mises à jour. "
                "Une case vide n'efface rien.")
        self.pick9 = TablePicker(columns=(("Colonne borneur", core.guess_borneur),
                                          ("Colonne date de bornage", core.guess_date)))
        v.addWidget(self.pick9)
        button(v, "Mettre à jour les parcelles", self._run_borneurs)
        self.card9 = new_card(v)
        v.addStretch(1)
        return w

    def _run_borneurs(self):
        table = self.pick9.table()
        if table is None:
            show_card(self.card9, "warn", NO_TABLE)
            return
        lyr = self._require_layer(self.card9)
        if lyr is None:
            return
        with self._job(self.card9, "Échec de la mise à jour") as job:
            res = core.update(lyr, table, self.pick9.id_index(), *self.pick9.column_indexes())
        if not job.ok:
            return
        html = f"<b>{res.updated}</b> parcelle(s) mise(s) à jour"
        html += f", <b>{res.same}</b> déjà à jour" if res.same else ""
        if res.by_statut:
            html += "<br>Total : " + _statuts(res.by_statut)
        html += "".join(f"<br>▸ <b>{name}</b> : {sum(counts.values())} ({_statuts(counts)})"
                        for name, counts in res.shares)
        if res.backup:
            html += small(f"{res.replaced} parcelle(s) avaient un autre borneur ou une autre date : remplacés.<br>"
                          f"Copie de sécurité : {BACKUP_DIR}/{os.path.basename(res.backup)}")
        if res.updated:
            html += small("Relancez l'étape 8 pour envoyer ces informations dans QField.")
        notes = []
        if res.skipped:
            total = sum(len(keys) for keys in res.skipped.values())
            notes.append(f"{total} parcelle(s) non concernée(s), non modifiée(s) :")
            notes += [f"▸ {LABELS.get(s, s)} : {len(keys)} ({_list(keys)})" for s, keys in sorted(res.skipped.items())]
        notes += [f"{len(items)} {text} : {_list(items)}" for items, text in (
            (res.missing, "numéro(s) de l'Excel absent(s) de Parcelles"),
            ([f"{key} (« {text} »)" for key, text in res.bad_dates],
             "date(s) illisible(s), parcelle(s) non modifiée(s)"),
            (res.conflicts, "numéro(s) avec deux borneurs ou deux dates, parcelle(s) non modifiée(s)"),
            (res.empty, "numéro(s) sans borneur ni date, ignoré(s)")) if items]
        show_card(self.card9, "ok" if res.updated or res.same else "warn", html + notes_html(notes))
