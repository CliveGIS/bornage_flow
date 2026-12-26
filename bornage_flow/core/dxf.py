# -*- coding: utf-8 -*-
"""Étape 5 : plan parcellaire DXF (lignes seules), suppression de layers, chevauchements."""
import os
from collections import Counter

from qgis.core import (
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature, QgsGeometry, QgsProject,
    QgsSpatialIndex, QgsVectorLayer,
)

from .log import log_ignored
from .compat import NULL
from .constants import CRS, DXF_NAME, F_DXF, F_STATUT, F_TITREF
from .joiner import _check, _ensure_fields, _write
from .layers import LayerError, getter, write_gpkg
from .monthly import LOCKED, backup
from .progress import chunks, track
from .qfield import layer_file

NO_LAYER = "(sans layer)"


class DxfImport(object):
    def __init__(self, layer, gpkg_path, n_lines, n_ignored):
        self.layer = layer
        self.gpkg_path = gpkg_path
        self.n_lines = n_lines
        self.n_ignored = n_ignored      # points, textes, surfaces… non conservés


class ConsRecap(object):
    def __init__(self):
        self.n_parcelles = 0
        self.with_dxf = 0
        self.without_dxf = 0
        self.by_layer = {}              # layer -> nombre de parcelles concernées
        self.values = {}                # identifiant -> nouvelle consistance ('' si aucune entité)
        self.changes = []               # [ConsChange] : parcelles positives ou négatives dont la consistance change
        self.backup = ""


class ConsChange(object):
    """Parcelle déjà positive ou négative : le nouveau plan ne dit plus la même chose."""

    def __init__(self, fid, titref, statut, old, new):
        self.fid = fid
        self.titref = titref
        self.statut = statut
        self.old = old
        self.new = new

    def __str__(self):
        return f"{self.titref} ; {self.statut} ; {self.old or 'rien'} → {self.new or 'rien'}"


def _is_line(geom):
    """Ligne ? Test par dimension (0 point, 1 ligne, 2 surface) : identique de QGIS 3.10 à 4.x,
    sans dépendre de QgsWkbTypes / Qgis.GeometryType dont l'API a changé."""
    try:
        return geom.constGet().dimension() == 1
    except Exception:
        return False


def _name(v):
    return NO_LAYER if v is None or v == NULL or not str(v).strip() else str(v).strip()


def format_consistance(counts):
    """{'PUITS': 3, 'SENTIER': 4} -> '3 PUITS + 4 SENTIER' (ordre alphabétique)."""
    return " + ".join(f"{n} {name}" for name, n in sorted(counts.items(), key=lambda kv: kv[0].casefold()))


def layer_field(layer):
    for f in layer.fields():
        if f.name().lower() == "layer":
            return f.name()
    raise LayerError("Le DXF ne contient pas de champ « Layer ».")


def _source_layer(path):
    """Couche « entities » du DXF (celle que QGIS affiche) via OGR."""
    names = []
    try:
        from osgeo import ogr
        ds = ogr.Open(path)
        if ds is not None:
            names = [ds.GetLayerByIndex(i).GetName() for i in range(ds.GetLayerCount())]
    except Exception:
        log_ignored("(core/dxf.py)")
    name = next((n for n in names if n.lower() == "entities"), names[0] if names else "entities")
    options = QgsVectorLayer.LayerOptions()
    options.skipCrsValidation = True        # un DXF n'a pas de SCR : évite l'alerte « Le SCR n'est pas défini »
    src = QgsVectorLayer(f"{path}|layername={name}", "dxf_source", "ogr", options)
    if not src.isValid():
        raise LayerError("DXF illisible : QGIS/GDAL n'a pas pu l'ouvrir.")
    src.setCrs(QgsCoordinateReferenceSystem(CRS))
    return src


def import_lines(dxf_path):
    """Ne garde que les lignes du DXF (sans points), les copie dans <dxf>_lignes.gpkg (EPSG:26191)."""
    src = _source_layer(dxf_path)
    mem = QgsVectorLayer(f"MultiLineString?crs={CRS}", "lignes", "memory")
    pr = mem.dataProvider()
    pr.addAttributes(list(src.fields()))
    mem.updateFields()

    feats, ignored = [], 0
    for f in track(src.getFeatures(), "Lecture du DXF", src.featureCount()):
        g = f.geometry()
        if g.isNull() or g.isEmpty() or not _is_line(g):
            ignored += 1
            continue
        g = QgsGeometry(g)
        try:
            if g.constGet().hasCurvedSegments():
                g = QgsGeometry(g.constGet().segmentize())
        except Exception:
            try:
                g.convertToStraightSegment()
            except Exception:
                log_ignored("(core/dxf.py)")
        try:
            g.get().dropZValue()
            g.get().dropMValue()
        except Exception:
            log_ignored("(core/dxf.py)")
        if not g.isMultipart():
            g.convertToMultiType()
        nf = QgsFeature(mem.fields())
        nf.setAttributes(f.attributes())
        nf.setGeometry(g)
        feats.append(nf)
    if not feats:
        raise LayerError("Aucune ligne trouvée dans ce DXF.")
    for part in chunks(feats, "Préparation des lignes"):
        pr.addFeatures(part)

    stem = os.path.splitext(os.path.basename(dxf_path))[0]
    gpkg = os.path.join(os.path.dirname(dxf_path), f"{stem}_lignes.gpkg")
    write_gpkg(mem, gpkg, "lignes")
    layer = QgsVectorLayer(f"{gpkg}|layername=lignes", DXF_NAME, "ogr")
    if not layer.isValid():
        raise LayerError("Le GeoPackage des lignes a été écrit mais n'a pas pu être chargé.")
    return DxfImport(layer, gpkg, len(feats), ignored)


def layer_counts(layer):
    """[(nom de layer, nombre d'entités)] sans doublon, triés par nom."""
    fld = layer_field(layer)
    c = Counter(_name(f[fld]) for f in track(layer.getFeatures(), "Liste des layers", layer.featureCount()))
    return sorted(c.items(), key=lambda kv: kv[0].casefold())


def delete_layers(layer, names):
    """Supprime toutes les entités dont le Layer est dans `names`. Retourne leur nombre."""
    if layer.isEditable():
        raise LayerError("La couche DXF est en mode édition : fermez l'édition avant de supprimer.")
    fld = layer_field(layer)
    targets = set(names)
    ids = [f.id() for f in layer.getFeatures() if _name(f[fld]) in targets]
    for part in chunks(ids, "Suppression des layers"):
        if not layer.dataProvider().deleteFeatures(part):
            raise LayerError("Suppression impossible (couche en lecture seule ?).")
    try:
        layer.dataProvider().reloadData()
    except Exception:
        log_ignored("(core/dxf.py)")
    layer.updateExtents()
    layer.triggerRepaint()
    return len(ids)


def detect(parcelles, dxf):
    """Compte, par parcelle et par Layer, les entités DXF qui l'intersectent, sans rien écrire : voir apply()."""
    _check(parcelles)
    fld = layer_field(dxf)

    tr = None
    if dxf.crs().isValid() and parcelles.crs().isValid() and dxf.crs() != parcelles.crs():
        tr = QgsCoordinateTransform(dxf.crs(), parcelles.crs(), QgsProject.instance().transformContext())

    index, geoms = QgsSpatialIndex(), {}
    for f in track(dxf.getFeatures(), "Lecture des lignes", dxf.featureCount()):
        g = f.geometry()
        if g.isNull() or g.isEmpty():
            continue
        if tr is not None:
            g = QgsGeometry(g)
            g.transform(tr)
        nf = QgsFeature(f.id())
        nf.setGeometry(g)
        index.addFeature(nf)
        geoms[f.id()] = (g, _name(f[fld]))

    titref, statut, consistance = (getter(parcelles, n) for n in (F_TITREF, F_STATUT, F_DXF))
    rec, first = ConsRecap(), True
    for p in track(parcelles.getFeatures(), "Recherche dans chaque parcelle", parcelles.featureCount()):
        rec.n_parcelles += 1
        pg, counts = p.geometry(), {}
        if not pg.isNull() and not pg.isEmpty():
            engine = QgsGeometry.createGeometryEngine(pg.constGet())
            engine.prepareGeometry()
            for fid in index.intersects(pg.boundingBox()):
                g, name = geoms[fid]
                if engine.intersects(g.constGet()):
                    counts[name] = counts.get(name, 0) + 1
        if counts:
            rec.with_dxf += 1
            for name in counts:
                rec.by_layer[name] = rec.by_layer.get(name, 0) + 1
        else:
            rec.without_dxf += 1
        old, new = consistance(p), format_consistance(counts)
        rec.values[p.id()] = new
        first = first and not old
        if old != new and statut(p) in LOCKED:
            rec.changes.append(ConsChange(p.id(), titref(p), statut(p), old, new))
    if first:                           # première détection du projet : rien à comparer
        rec.changes = []
    rec.changes.sort(key=lambda c: (len(c.titref), c.titref))
    return rec


def apply(parcelles, rec, keep=False):
    """Écrit Consistance_DXF. keep : les parcelles de rec.changes gardent leur ancienne valeur.

    Sinon une copie de sécurité garde la trace de ce que valaient ces parcelles."""
    path = layer_file(parcelles)
    if rec.changes and not keep and path:
        rec.backup = backup(path)
    (fidx,) = _ensure_fields(parcelles, [F_DXF])
    kept = {c.fid for c in rec.changes} if keep else set()
    _write(parcelles, {fid: {fidx: text or NULL} for fid, text in rec.values.items() if fid not in kept})
