# -*- coding: utf-8 -*-
"""Étape 7 : groupe « Existant Cadastral » = titres et bornes existants, pour consulter les riverains.

Les fichiers d'origine (SHP en général) sont copiés en GeoPackage dans le dossier de travail : un seul fichier par
couche, prêt pour QField. Ces couches sont en lecture seule et ne servent jamais de couche Parcelles.
"""
import os

from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsProject, QgsVectorLayer, QgsWkbTypes

from . import layers, styles
from .compat import enum
from .constants import BASEMAPS_GROUP, CRS, EXISTANT_GROUP, GROUP
from .layers import LayerError
from .log import log_ignored

TITRES, BORNES = "Titres existants", "Bornes existantes"
FILES = {TITRES: "EXISTANT_titres.gpkg", BORNES: "EXISTANT_bornes.gpkg"}
TABLES = {TITRES: "titres", BORNES: "bornes"}
VISIBLE = {TITRES: True, BORNES: False}         # le groupe entier est décoché
LABELS = {TITRES: ("titref", "titre", "num_titre", "numero", "num"),
          BORNES: ("name", "nom", "borne", "num_borne", "numero", "num")}
NEAR = 5000.0       # au-delà de cette distance (m) des Parcelles, le fichier est sans doute celui d'un autre secteur


class ExistantResult(object):
    def __init__(self, counts, warnings):
        self.counts = counts            # {nom de la couche: nombre d'entités}
        self.warnings = warnings


def _open(path):
    """(couche source, nom de la couche finale) ; le type de géométrie décide, pas le nom du fichier."""
    base = os.path.basename(path)
    options = QgsVectorLayer.LayerOptions()
    options.skipCrsValidation = True            # SHP sans .prj : pas d'alerte, voir _source_crs
    src = QgsVectorLayer(path, "existant_source", "ogr", options)
    if not src.isValid():
        raise LayerError(f"« {base} » est illisible. "
                         "Un SHP a besoin de ses fichiers .shx et .dbf dans le même dossier.")
    geom = QgsWkbTypes.geometryType(src.wkbType())
    if geom == enum(QgsWkbTypes, "GeometryType", "PolygonGeometry"):
        kind = TITRES
    elif geom == enum(QgsWkbTypes, "GeometryType", "PointGeometry"):
        kind = BORNES
    else:
        raise LayerError(f"« {base} » ne contient ni polygones ni points.")
    if src.featureCount() == 0:
        raise LayerError(f"« {base} » est vide.")
    return src, kind


def _same_lambert(crs):
    """Vrai si le SCR est Lambert Nord Maroc sous un autre nom (.prj d'ArcGIS, de Covadis…)."""
    text = crs.toProj() if hasattr(crs, "toProj") else crs.toProj4()
    params = dict(p.lstrip("+").split("=", 1) for p in text.split() if "=" in p)
    try:
        return params.get("proj") == "lcc" and all(
            abs(float(params[k]) - v) < tol for k, v, tol in
            (("lat_0", 33.3, 1e-4), ("lon_0", -5.4, 1e-4), ("x_0", 500000, 1), ("y_0", 300000, 1)))
    except (KeyError, ValueError):
        return False


def _transform(src, target):
    """Transformation vers EPSG:26191, ou None si les coordonnées sont déjà bonnes (ou sans SCR déclaré)."""
    crs = src.crs()
    if not crs.isValid() or crs == target or _same_lambert(crs):
        return None
    return QgsCoordinateTransform(crs, target, QgsProject.instance())


def _group():
    """Le groupe, placé juste après « BornageFlow » ; un groupe déjà présent garde sa place et son état."""
    root = QgsProject.instance().layerTreeRoot()
    grp = root.findGroup(EXISTANT_GROUP)
    if grp is not None:
        return grp
    children = root.children()
    work, base = root.findGroup(GROUP), root.findGroup(BASEMAPS_GROUP)
    if work in children:
        pos = children.index(work) + 1
    else:
        pos = children.index(base) if base in children else len(children)
    grp = root.insertGroup(pos, EXISTANT_GROUP)
    grp.setItemVisibilityChecked(False)
    grp.setExpanded(False)
    return grp


def _release(kind):
    """Retire du projet l'ancienne couche ; retourne son état coché, ou None si elle n'existait pas."""
    prj = QgsProject.instance()
    grp = prj.layerTreeRoot().findGroup(EXISTANT_GROUP)
    state = None
    for node in list(grp.findLayers()) if grp is not None else []:
        if node.name() == kind:
            state = node.itemVisibilityChecked()
            prj.removeMapLayer(node.layerId())
    return state


def _label_field(layer, kind):
    names = {f.name().lower(): f.name() for f in layer.fields()}
    return next((names[n] for n in LABELS[kind] if n in names), None)


def _far(layer, parcelles):
    if parcelles is None or parcelles.featureCount() == 0 or parcelles.crs() != layer.crs():
        return False
    return not layer.extent().intersects(parcelles.extent().buffered(NEAR))


def _load(path, folder):
    src, kind = _open(path)
    target_crs = QgsCoordinateReferenceSystem(CRS)
    transform = _transform(src, target_crs)
    if transform is None:
        src.setCrs(target_crs)
    target = os.path.join(folder, FILES[kind])
    part = target[:-len(".gpkg")] + "_nouveau.gpkg"     # l'ancienne couche n'est remplacée qu'une fois la copie réussie
    try:
        layers.write_gpkg(src, part, TABLES[kind], transform)
        del src
        state = _release(kind)
        layers.replace_gpkg(part, target)
    finally:
        if os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                log_ignored("(core/existant.py)")
    lyr = QgsVectorLayer(f"{target}|layername={TABLES[kind]}", kind, "ogr")
    if not lyr.isValid():
        raise LayerError(f"La couche « {kind} » n'a pas pu être chargée.")
    field = _label_field(lyr, kind)
    styles.apply_existant_style(lyr, kind == TITRES, field)
    lyr.setReadOnly(True)
    return lyr, kind, field, VISIBLE[kind] if state is None else state


def setup(paths, folder, parcelles=None):
    """Ajoute (ou remplace) les titres et les bornes existants. `paths` : un ou deux fichiers, sans ordre imposé."""
    if not folder or not os.path.isdir(folder) or not os.access(folder, os.W_OK):
        raise LayerError("Le dossier de travail est introuvable ou protégé en écriture.")
    kinds = [_open(p)[1] for p in paths]        # contrôle des deux fichiers avant toute écriture
    if len(set(kinds)) != len(kinds):
        raise LayerError("Les deux fichiers contiennent le même type de géométrie : choisissez les titres (polygones) "
                         "et les bornes (points).")
    counts, warnings = {}, []
    for path in paths:
        lyr, kind, field, visible = _load(path, folder)
        grp = _group()
        QgsProject.instance().addMapLayer(lyr, False)
        node = grp.insertLayer(0, lyr) if kind == BORNES else grp.addLayer(lyr)     # les points au-dessus
        node.setItemVisibilityChecked(visible)
        node.setExpanded(False)
        counts[kind] = lyr.featureCount()
        if field is None:
            warnings.append(f"« {kind} » : champ « {LABELS[kind][0]} » introuvable, couche sans étiquette.")
        if _far(lyr, parcelles):
            warnings.append(f"« {kind} » est à plus de 5 km de vos Parcelles : vérifiez le fichier et ses coordonnées.")
    return ExistantResult(counts, warnings)
