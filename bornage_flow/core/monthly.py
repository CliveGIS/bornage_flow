# -*- coding: utf-8 -*-
"""Livraisons successives : un nouveau DAT complète la couche Parcelles sans perdre les résultats saisis.

Règles :
  * clé = titref ; une parcelle déjà présente garde tous ses attributs, seule sa géométrie suit le DAT ;
  * une parcelle absente du nouveau DAT est conservée ;
  * une copie de sécurité du GeoPackage est faite avant toute modification (dossier SAUVEGARDES, hors du ZIP QField).
"""
import os
import re
from collections import Counter, OrderedDict, defaultdict
from datetime import datetime

from qgis.core import QgsFeature, QgsVectorLayer

from .compat import NULL
from .constants import (
    BACKUP_DIR, DEFAULT_STATUT, F_LEGIBLE, F_OBS, F_STATUT, F_TITREF, F_TRANCHE, STATUTS,
)
from .joiner import _check
from .layers import (
    LayerError, borne_rows, enable_feature_count, load_bornes, persist_style, polygon, read_bornes, setup_form,
    write_bornes,
)
from .qfield import _copy, layer_file
from .progress import chunks, track
from .tables import norm_id
from .tracking import ensure_date_field


class Plan(object):
    """Ce que donnerait la mise à jour, pour que l'utilisateur choisisse en connaissance de cause."""

    def __init__(self, layer, n_common, n_new, n_absent, n_done):
        self.layer = layer
        self.n_common = n_common
        self.n_new = n_new
        self.n_absent = n_absent
        self.n_done = n_done            # parcelles avec un résultat, une observation ou déjà légibles


class UpdateResult(object):
    def __init__(self):
        self.n_kept = 0
        self.n_added = 0
        self.n_moved = 0                # géométries modifiées par le nouveau DAT
        self.n_absent = 0
        self.skipped = []
        self.backup = ""
        self.bornes = None
        self.n_bornes = 0


def _text(value):
    return "" if value is None or value == NULL else str(value).strip()


def _getter(layer, name):
    idx = layer.fields().indexOf(name)
    return (lambda f: _text(f[idx])) if idx >= 0 else (lambda f: "")


def count_done(layer):
    statut, obs, legible = (_getter(layer, n) for n in (F_STATUT, F_OBS, F_LEGIBLE))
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
    old = Counter(norm_id(f[F_TITREF]) for f in layer.getFeatures())
    new = Counter(norm_id(p.titref) for p in result.parcelles)
    common = sum((old & new).values())
    return Plan(layer, common, sum(new.values()) - common, sum(old.values()) - common, count_done(layer))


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


def update(layer, result):
    _check(layer)
    path = layer_file(layer)
    if not path:
        raise LayerError("La couche Parcelles n'est pas enregistrée dans un fichier : mise à jour impossible.")
    res = UpdateResult()
    res.backup = backup(path)
    ensure_date_field(layer)

    existing = defaultdict(list)
    for f in layer.getFeatures():
        existing[norm_id(f[F_TITREF])].append((f.id(), f.geometry()))
    moved, added = {}, []
    for p in track(result.parcelles, "Comparaison des parcelles", len(result.parcelles)):
        geom = polygon(p)
        if geom is None:
            res.skipped.append(p.titref)
        same = existing.get(norm_id(p.titref))
        if same:
            fid, old = same.pop(0)
            res.n_kept += 1
            if geom is not None and not old.isGeosEqual(geom):
                moved[fid] = geom
        elif geom is not None:
            f = QgsFeature(layer.fields())
            f.setGeometry(geom)
            f[F_TITREF] = p.titref
            f[F_STATUT] = DEFAULT_STATUT
            added.append(f)
    res.n_absent = sum(len(v) for v in existing.values())

    pr = layer.dataProvider()
    for part in chunks(moved.items(), "Mise à jour des limites"):
        if not pr.changeGeometryValues(dict(part)):
            raise LayerError("Mise à jour des géométries impossible (couche en lecture seule ?).")
    for part in chunks(added, "Ajout des nouvelles parcelles"):
        if not pr.addFeatures(part)[0]:
            raise LayerError("Ajout des nouvelles parcelles impossible (couche en lecture seule ?).")
    res.n_moved, res.n_added = len(moved), len(added)
    setup_form(layer)
    persist_style(layer)
    layer.updateExtents()
    layer.triggerRepaint()
    enable_feature_count(layer)

    csv_path = _bornes_path(path)
    rows = borne_rows(result)
    if res.n_absent and os.path.isfile(csv_path):       # parcelles conservées : garder aussi leurs bornes
        known = set(rows)
        rows += [r for r in read_bornes(csv_path) if r not in known]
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
    statut, legible, tranche = (_getter(layer, n) for n in (F_STATUT, F_LEGIBLE, F_TRANCHE))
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
