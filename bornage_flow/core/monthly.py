# -*- coding: utf-8 -*-
"""Livraisons successives : un nouveau DAT complète la couche Parcelles sans perdre les résultats saisis.

Règles :
  * clé = titref ; une parcelle déjà présente garde tous ses attributs, sa géométrie suit le DAT ;
  * si elle est déjà positive ou négative, l'utilisateur choisit : garder ses limites et ses bornes, ou non ;
  * une parcelle absente du nouveau DAT est conservée, avec ses bornes ;
  * les bornes suivent le nouveau DAT : un numéro changé remplace l'ancien ;
  * une copie de sécurité du GeoPackage est faite avant toute modification (dossier SAUVEGARDES, hors du ZIP QField).
"""
import os
import re
from collections import Counter, OrderedDict, defaultdict
from datetime import datetime

from qgis.core import QgsFeature, QgsVectorLayer

from .constants import (
    BACKUP_DIR, DEFAULT_STATUT, F_LEGIBLE, F_OBS, F_STATUT, F_TITREF, F_TRANCHE, S_NEGATIF, S_POSITIF,
    STATUTS,
)
from .joiner import _check
from .layers import (
    LayerError, borne_rows, enable_feature_count, getter, load_bornes, persist_style, polygon, read_bornes, setup_form,
    write_bornes,
)
from .qfield import _copy, layer_file
from .progress import chunks, track
from .tables import norm_id
from .tracking import ensure_date_field


LOCKED = (S_POSITIF, S_NEGATIF)         # résultat acquis : les limites ne changent pas sans accord


class Change(object):
    """Parcelle déjà présente dont le nouveau DAT change les limites."""

    def __init__(self, titref, statut, old, new):
        self.titref = titref
        self.statut = statut or DEFAULT_STATUT
        self.done = self.statut in LOCKED
        self.gap = old.hausdorffDistance(new)       # plus grand écart entre les deux limites, en mètres


class Match(object):
    """Comparaison du DAT avec la couche, par titref."""

    def __init__(self, layer, result, keep_limits=True):
        statut = getter(layer, F_STATUT)
        existing = defaultdict(list)
        for f in layer.getFeatures():
            existing[norm_id(f[F_TITREF])].append((f.id(), f.geometry(), statut(f)))
        self.n_common, self.new, self.skipped = 0, [], []
        self.moved, self.frozen, self.changes = {}, {}, []
        for p in track(result.parcelles, "Comparaison des parcelles", len(result.parcelles)):
            geom = polygon(p)
            if geom is None:
                self.skipped.append(p.titref)
            same = existing.get(norm_id(p.titref))
            if not same:
                self.new.append((p, geom))
                continue
            fid, old, state = same.pop(0)
            self.n_common += 1
            if geom is None or old.isGeosEqual(geom):
                continue
            keep = keep_limits and state in LOCKED
            if not keep:
                self.moved[fid] = geom
            if _spots(old) != _spots(geom):
                self.changes.append(Change(p.titref, state, old, geom))
                if keep:
                    self.frozen[id(p)] = old
        self.absent = [geom for rows in existing.values() for _fid, geom, _statut in rows]


class Plan(object):
    """Ce que donnerait la mise à jour, pour que l'utilisateur choisisse en connaissance de cause."""

    def __init__(self, layer, match, n_done):
        self.layer = layer
        self.n_common = match.n_common
        self.n_new = len(match.new)
        self.n_absent = len(match.absent)
        self.changes = match.changes
        self.n_done = n_done            # parcelles avec un résultat, une observation ou déjà légibles


class UpdateResult(object):
    def __init__(self):
        self.n_kept = 0
        self.n_added = 0
        self.changes = []               # [Change] : limites différentes dans le nouveau DAT
        self.n_absent = 0
        self.skipped = []
        self.backup = ""
        self.bornes = None
        self.n_bornes = 0


def count_done(layer):
    statut, obs, legible = (getter(layer, n) for n in (F_STATUT, F_OBS, F_LEGIBLE))
    return sum(1 for f in layer.getFeatures()
               if statut(f) not in ("", DEFAULT_STATUT) or obs(f) or legible(f))


def previous_layer(work_layer, target_gpkg):
    """Couche à mettre à jour : celle du projet, sinon le GeoPackage déjà présent dans le dossier du DAT."""
    if work_layer is not None and layer_file(work_layer):
        return work_layer
    if os.path.isfile(target_gpkg):
        lyr = QgsVectorLayer(f"{target_gpkg}|layername=parcelles", "Parcelles", "ogr")
        if lyr.isValid() and lyr.fields().indexOf(F_TITREF) >= 0:
            return lyr
    return None


def make_plan(layer, result):
    return Plan(layer, Match(layer, result), count_done(layer))


def duplicates(result):
    """[(titref, nombre)] des numéros présents plusieurs fois dans le DAT (normalement aucun)."""
    return sorted((k, n) for k, n in Counter(norm_id(p.titref) for p in result.parcelles).items() if n > 1)


def backup(path):
    folder = os.path.join(os.path.dirname(path), BACKUP_DIR)
    os.makedirs(folder, exist_ok=True)
    stem, ext = os.path.splitext(os.path.basename(path))
    base = os.path.join(folder, f"{stem}_{datetime.now():%Y-%m-%d_%Hh%M}")
    target, i = base + ext, 2
    while os.path.exists(target):
        target, i = f"{base}_{i}{ext}", i + 1
    _copy(path, target)
    return target


def _bornes_path(gpkg):
    stem = os.path.splitext(gpkg)[0]
    return (stem[:-len("_parcelles")] if stem.endswith("_parcelles") else stem) + "_bornes.csv"


def _spot(x, y):
    """Position au centimètre."""
    return round(float(x), 2), round(float(y), 2)


def _spots(geom):
    return {_spot(v.x(), v.y()) for v in geom.vertices()}


def _kept_bornes(old, new, geoms):
    """Anciennes bornes des parcelles gardées telles quelles, sauf si le nouveau DAT a déjà une borne à cet endroit."""
    wanted = {s for g in geoms for s in _spots(g)} - {_spot(x, y) for _name, x, y in new}
    return [r for r in old if _spot(r[1], r[2]) in wanted]


def update(layer, result, keep_limits=True):
    """keep_limits : garder les limites des parcelles positives ou négatives que le DAT change."""
    _check(layer)
    path = layer_file(layer)
    if not path:
        raise LayerError("La couche Parcelles n'est pas enregistrée dans un fichier : mise à jour impossible.")
    res = UpdateResult()
    res.backup = backup(path)
    ensure_date_field(layer)

    match = Match(layer, result, keep_limits)
    res.n_kept, res.n_absent, res.changes, res.skipped = (
        match.n_common, len(match.absent), match.changes, match.skipped)
    added = []
    for p, geom in match.new:
        if geom is not None:
            f = QgsFeature(layer.fields())
            f.setGeometry(geom)
            f[F_TITREF] = p.titref
            f[F_STATUT] = DEFAULT_STATUT
            added.append(f)

    pr = layer.dataProvider()
    for part in chunks(match.moved.items(), "Mise à jour des limites"):
        if not pr.changeGeometryValues(dict(part)):
            raise LayerError("Mise à jour des géométries impossible (couche en lecture seule ?).")
    for part in chunks(added, "Ajout des nouvelles parcelles"):
        if not pr.addFeatures(part)[0]:
            raise LayerError("Ajout des nouvelles parcelles impossible (couche en lecture seule ?).")
    res.n_added = len(added)
    setup_form(layer)
    persist_style(layer)
    layer.updateExtents()
    layer.triggerRepaint()
    enable_feature_count(layer)

    csv_path = _bornes_path(path)
    frozen = {key: _spots(geom) for key, geom in match.frozen.items()}
    rows = borne_rows(result, lambda p, b: id(p) not in frozen or _spot(b.xs, b.ys) in frozen[id(p)])
    kept = match.absent + list(match.frozen.values())
    if kept and os.path.isfile(csv_path):               # parcelles gardées telles quelles : leurs bornes aussi
        rows += _kept_bornes(read_bornes(csv_path), rows, kept)
    write_bornes(csv_path, rows)
    res.bornes, res.n_bornes = load_bornes(csv_path), len(rows)
    return res


def tranche_key(name):
    """Tri chronologique des tranches : jj/mm/aaaa, aaaa-mm (avant la 1.18.1), puis les noms libres."""
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})$", name)
    if m:
        return 1, f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return (1 if re.match(r"\d{4}-\d{2}", name) else 2 if name else 0), name


def progress(layer):
    """(total, avancement global, avancement par tranche). Avancement = {statut: nombre} des parcelles légibles."""
    statut, legible, tranche = (getter(layer, n) for n in (F_STATUT, F_LEGIBLE, F_TRANCHE))
    total, overall, by_tranche = 0, Counter(), defaultdict(Counter)
    for f in layer.getFeatures():
        total += 1
        if legible(f) == "OUI":
            s = statut(f) or DEFAULT_STATUT
            overall[s] += 1
            by_tranche[tranche(f)][s] += 1
    return total, overall, OrderedDict((k, by_tranche[k]) for k in sorted(by_tranche, key=tranche_key))


def progress_html(layer):
    total, overall, by_tranche = progress(layer)
    if not overall:
        return ""

    def line(c):
        parts = [f"{c[value]} {label}" for label, value in STATUTS if value != DEFAULT_STATUT and c[value]]
        return " · ".join(parts + [f"{c[DEFAULT_STATUT]} à faire"])

    html = (f"<b>Avancement</b> : {sum(overall.values())} parcelle(s) livrée(s) sur {total}<br>"
            f"▸ {line(overall)}")
    if any(by_tranche):
        for name, c in by_tranche.items():
            html += f"<br><small>{name or 'Sans tranche'} : {sum(c.values())} livrée(s) — {line(c)}</small>"
    return html
