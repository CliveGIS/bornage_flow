# -*- coding: utf-8 -*-
"""Étape 5 : plan parcellaire DXF (lignes seules), suppression de layers, chevauchements."""
import json
import math
import os
import unicodedata
from collections import Counter

from qgis.core import (
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature, QgsGeometry, QgsPointXY, QgsProject,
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
PARCEL_LAYERS = ("PLLE", "LIMT")
# Dessinés par leurs deux bords : largeur maximale en mètres. Deux bords = un seul objet.
TWO_EDGES = {"SENTIER": 5, "CHEMIN": 10, "PISTE": 12, "ROUTE": 20, "SAGUIA": 3, "SEGUIA": 3, "CANAL": 10, "OUED": 20}
# Petits symboles faits de plusieurs traits (cercle et trait au centre, carré et diagonales, deux tailles…)
SYMBOLS = ("PUIT", "FORAGE", "SOURCE", "POTEAU", "PYLONE")          # début du nom du layer
SYMBOL_NAMES = ("PE", "AIN")                                        # nom exact
POLES = ("PE", "POTEAU", "PYLONE")      # symbole plus grand que l'objet réel : seul son centre compte
SYMBOL_SIZE = 20            # mètres : au-delà, ce n'est plus un symbole
SYMBOL_GAP = 1              # mètres entre deux morceaux d'un même symbole
OLD_GAP = 2                 # mètres : bout d'un ancien tronçon redessiné un peu à côté de la ligne complète
LINE_GAP = 1                # mètres : deux tracés de la même ligne à l'intérieur d'une parcelle
EDGE_GAP = 0.2              # mètres : un objet qui dépasse moins que cela dans une parcelle est seulement limitrophe
COUNT_KEY = "bornageflow/consistance_par_objet"
NETWORKS = ("LEBT", "LEMT", "LEHT")       # lignes électriques : raccordées dans la parcelle, elles comptent 1
OLD_KEY = "bornageflow/anciens_troncons"               # tronçons retirés à l'import, pour comparer les comptages
COUNT_VERSION = "5"         # à augmenter quand la façon de compter change : évite de fausses alertes
SAME_PLACE = 0.05           # mètres : deux copies superposées ; un mur double est à 0,20 m


class DxfImport(object):
    def __init__(self, layer, gpkg_path, n_lines, n_ignored, duplicates, replaced):
        self.layer = layer
        self.gpkg_path = gpkg_path
        self.n_lines = n_lines
        self.n_ignored = n_ignored      # points, textes, surfaces… non conservés
        self.duplicates = duplicates    # {layer: nombre d'entités superposées retirées}
        self.replaced = replaced        # {layer: nombre d'anciens tronçons remplacés par la ligne complète}


class ConsRecap(object):
    def __init__(self):
        self.n_parcelles = 0
        self.with_dxf = 0
        self.without_dxf = 0
        self.by_layer = {}              # layer -> nombre de parcelles concernées
        self.duplicates = {}            # {layer: nombre d'entités superposées, comptées une seule fois}
        self.values = {}                # identifiant -> nouvelle consistance ('' si aucune entité)
        self.recounted = 0              # parcelles positives ou négatives : même contenu, compté par objet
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


def repeats_parcels(name):
    """Layer qui répète les limites des parcelles, déjà données par le DAT : à supprimer."""
    return name.strip().upper() in PARCEL_LAYERS


def _same_line(a, b):
    """Même tracé, à SAME_PLACE près, quel que soit le sens du dessin ou le nombre de sommets."""
    ra, rb = a.boundingBox(), b.boundingBox()
    if max(abs(ra.xMinimum() - rb.xMinimum()), abs(ra.yMinimum() - rb.yMinimum()),
           abs(ra.xMaximum() - rb.xMaximum()), abs(ra.yMaximum() - rb.yMaximum())) > SAME_PLACE:
        return False
    if abs(a.length() - b.length()) > max(4 * SAME_PLACE, 0.01 * a.length()):
        return False
    gaps = a.hausdorffDistanceDensify(b, 0.25), b.hausdorffDistanceDensify(a, 0.25)
    return all(0 <= gap <= SAME_PLACE for gap in gaps)       # -1 : calcul impossible


def split_duplicates(items):
    """items : [(géométrie, layer)]. Retourne (positions à garder, {layer: doublons}).

    Doublon : même layer (PUIT = puit) et même tracé qu'une entité déjà gardée (ancien plan collé sous le nouveau)."""
    index, kept, found = QgsSpatialIndex(), [], Counter()
    for i, (geom, name) in enumerate(track(items, "Recherche des doublons", len(items))):
        box = geom.boundingBox()
        box.grow(SAME_PLACE)
        near = [items[j] for j in index.intersects(box)]
        if any(n.casefold() == name.casefold() and _same_line(g, geom) for g, n in near):
            found[name] += 1
            continue
        entry = QgsFeature(i)
        entry.setGeometry(geom)
        index.addFeature(entry)
        kept.append(i)
    return kept, dict(found)


def _share(geom, other, gap):
    """Part de `geom` (0 à 1) qui suit `other`, à `gap` mètres près."""
    if geom.distance(other) > gap:
        return 0.0
    length = geom.length()
    return geom.intersection(other.buffer(gap, 8)).length() / length if length > SAME_PLACE else 1.0


def old_parts(items):
    """Positions des anciens tronçons : une ligne plus longue du même layer refait tout leur tracé.

    Exemple : 5 m de ligne électrique levés d'abord, puis la ligne complète de 10 m. Seule la complète compte."""
    index, found = QgsSpatialIndex(), set()
    for i, (geom, name) in enumerate(items):
        entry = QgsFeature(i)
        entry.setGeometry(geom)
        index.addFeature(entry)
    for i, (geom, name) in enumerate(track(items, "Recherche des anciens tronçons", len(items))):
        if _is_symbol_layer(name) or _line(geom).isClosed():
            continue
        length = geom.length()
        for j in index.intersects(geom.boundingBox()):
            other, other_name = items[j]
            if (other_name.casefold() == name.casefold() and other.length() > length and not _line(other).isClosed()
                    and _share(geom, other, SAME_PLACE) >= 0.8 and _share(geom, other, OLD_GAP) >= 0.98):
                found.add(i)
                break
    return found


# ------------------------------------------------------------------ objets
def _plain(name):
    text = unicodedata.normalize("NFKD", name)
    return "".join(c for c in text if not unicodedata.combining(c)).strip().upper()


def _path_width(name):
    """Largeur maximale si ce layer est dessiné par ses deux bords, sinon 0."""
    plain = _plain(name)
    return next((width for word, width in TWO_EDGES.items() if word in plain), 0)


def _is_symbol_layer(name):
    plain = _plain(name)
    return plain in SYMBOL_NAMES or plain.startswith(SYMBOLS)


def _is_edge_pair(a, b, width):
    """Deux bords du même chemin : le plus court suit l'autre sur l'essentiel de sa longueur."""
    if a.distance(b) > width:
        return False
    short, other = (a, b) if a.length() <= b.length() else (b, a)
    n = 20
    near = sum(short.interpolate(short.length() * (i + 0.5) / n).distance(other) <= width for i in range(n))
    return near >= 0.6 * n


def _line(geom):
    part = geom.constGet()
    return part.geometryN(0) if geom.isMultipart() else part


def _diagonal(geom):
    box = geom.boundingBox()
    return math.hypot(box.width(), box.height())


def _filled(geom):
    """Un contour fermé devient une surface : un trait au centre d'un cercle est alors « dedans »."""
    line = _line(geom)
    if not line.isClosed() or line.numPoints() < 4:
        return geom
    return QgsGeometry.fromPolygonXY([[QgsPointXY(p) for p in line.points()]])


def _is_same_symbol(a, b):
    """Deux morceaux du même puits ou poteau : ils se touchent ou l'un est dans l'autre, à SYMBOL_GAP près."""
    return max(_diagonal(a), _diagonal(b)) <= SYMBOL_SIZE and _filled(a).distance(_filled(b)) <= SYMBOL_GAP


def _is_double_outline(a, b):
    """Même objet au contour double (mur intérieur et extérieur) : même centre, contours voisins."""
    if not (_line(a).isClosed() and _line(b).isClosed()) or a.distance(b) > 0.5:
        return False
    return a.boundingBox().center().distance(b.boundingBox().center()) <= 0.05 * max(_diagonal(a), _diagonal(b))


def group_objects(items):
    """items : [(géométrie, layer)]. Retourne le numéro d'objet de chaque entité."""
    parent = list(range(len(items)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    index = QgsSpatialIndex()
    for i, (geom, name) in enumerate(track(items, "Regroupement des objets", len(items))):
        width, key = _path_width(name), name.casefold()
        if width:
            def same(a, b, width=width):
                return _is_edge_pair(a, b, width)
        else:
            same = _is_same_symbol if _is_symbol_layer(name) else _is_double_outline
        box = geom.boundingBox()
        box.grow(width or SYMBOL_GAP)
        for j in index.intersects(box):
            other, other_name = items[j]
            if other_name.casefold() != key or root(i) == root(j):
                continue
            if same(geom, other):
                parent[root(i)] = root(j)
        entry = QgsFeature(i)
        entry.setGeometry(geom)
        index.addFeature(entry)
    return [root(i) for i in range(len(items))]


def _same_stretch(a, b, gap):
    """Deux lignes ont un vrai tronçon commun : ni un croisement, ni une jonction."""
    short, other = (a, b) if a.length() <= b.length() else (b, a)
    common = _share(short, other, gap) * short.length()
    return common >= min(0.9 * short.length(), max(5, 4 * gap))


def _is_joined(ends_of, other, area):
    """Un bout de la première ligne est posé sur l'autre, dans la parcelle : raccord ou branche, pas un croisement."""
    for geom in ends_of:
        line = _line(geom)
        for end in (line.startPoint(), line.endPoint()):
            point = QgsGeometry.fromPointXY(QgsPointXY(end))
            if point.distance(area) <= LINE_GAP and any(point.distance(g) <= LINE_GAP for g in other):
                return True
    return False


def _count_networks(lines, area):
    """Nombre de réseaux séparés parmi des lignes électriques, chacune étant une liste de géométries."""
    networks = []
    for line in lines:
        linked = [n for n in networks if any(_is_joined(line, o, area) or _is_joined(o, line, area) for o in n)]
        networks = [n for n in networks if n not in linked] + [[line] + [o for n in linked for o in n]]
    return len(networks)


def count_objects(area, ids, items, objects, networks=True):
    """{layer: nombre d'objets} dans la surface `area`.

    Deux lignes confondues dans la parcelle comptent 1, même si elles se séparent plus loin.
    networks : les lignes électriques raccordées entre elles comptent 1 aussi."""
    parts = {}
    for i in ids:
        parts.setdefault(objects[i], []).append(i)
    counts, lines = Counter(), {}
    for members in parts.values():
        name = items[members[0]][1]
        if len(ids) == 1 or _is_symbol_layer(name) or any(_line(items[i][0]).isClosed() for i in members):
            counts[name] += 1
        else:
            lines.setdefault(name.casefold(), []).append(members)
    for groups in lines.values():
        name = items[groups[0][0]][1]
        if len(groups) == 1:
            counts[name] += 1
            continue
        gap = _path_width(name) or LINE_GAP
        clipped = [([items[i][0] for i in members],
                    QgsGeometry.unaryUnion([items[i][0].intersection(area) for i in members])) for members in groups]
        seen = []
        for full, inside in sorted(clipped, key=lambda c: -c[1].length()):
            if any(_share(inside, other, gap) >= 0.9 and any(_same_stretch(a, b, gap) for a in full for b in others)
                   for others, other in seen):
                continue
            seen.append((full, inside))
        if networks and _plain(name).startswith(NETWORKS):
            counts[name] += _count_networks([full for full, _inside in seen], area)
        else:
            counts[name] += len(seen)
    return counts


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
    fld = layer_field(mem)
    kept, duplicates = split_duplicates([(f.geometry(), _name(f[fld])) for f in feats])
    feats = [feats[i] for i in kept]
    items = [(f.geometry(), _name(f[fld])) for f in feats]
    old = old_parts(items)
    replaced = dict(Counter(items[i][1] for i in old))
    feats = [f for i, f in enumerate(feats) if i not in old]
    for part in chunks(feats, "Préparation des lignes"):
        pr.addFeatures(part)

    stem = os.path.splitext(os.path.basename(dxf_path))[0]
    gpkg = os.path.join(os.path.dirname(dxf_path), f"{stem}_lignes.gpkg")
    write_gpkg(mem, gpkg, "lignes")
    layer = QgsVectorLayer(f"{gpkg}|layername=lignes", DXF_NAME, "ogr")
    if not layer.isValid():
        raise LayerError("Le GeoPackage des lignes a été écrit mais n'a pas pu être chargé.")
    layer.setCustomProperty(OLD_KEY, json.dumps([[items[i][1], items[i][0].asWkt(3)] for i in sorted(old)]))
    return DxfImport(layer, gpkg, len(feats), ignored, duplicates, replaced)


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


def _inner(area):
    """La parcelle sans sa bande de limite. Une parcelle trop étroite reste entière."""
    inner = area.buffer(-EDGE_GAP, 4)
    return area if inner.isEmpty() else inner


def _objects_inside(touching, areas, items, objects):
    """{parcelle: objets vraiment dedans}, sans les objets limitrophes.

    touching : {parcelle: entités qui la touchent}. Un objet posé sur une limite n'entre vraiment dans aucune parcelle :
    s'il est surtout dans des parcelles, celle qui en contient la plus grande longueur le garde."""
    inside, placed, candidates = {}, set(), {}
    for fid, ids in touching.items():
        inner = _inner(areas[fid]) if ids else None
        inside[fid] = {objects[i] for i in ids if items[i][0].intersects(inner)}
        placed |= inside[fid]
        for i in ids:
            candidates.setdefault(objects[i], {}).setdefault(fid, []).append(i)
    lengths = Counter()
    for i, number in objects.items():
        lengths[number] += items[i][0].length()
    for number, by_area in candidates.items():
        if number in placed:
            continue
        shares = {fid: sum(items[i][0].intersection(areas[fid]).length() for i in ids) for fid, ids in by_area.items()}
        best = max(shares, key=shares.get)
        if sum(shares.values()) >= 0.5 * lengths[number]:
            inside[best].add(number)
    return inside


def _place_poles(inside, touching, areas, items, objects):
    """Un poteau compte dans une seule parcelle : celle de son centre, ou la plus proche si le centre est hors parcelle.

    Retourne une copie de `inside`."""
    placed = {fid: set(found) for fid, found in inside.items()}
    members, near = {}, {}
    for i, number in objects.items():
        if _plain(items[i][1]) in POLES:
            members.setdefault(number, []).append(items[i][0])
    for fid, ids in touching.items():
        for number in {objects[i] for i in ids} & set(members):
            near.setdefault(number, []).append(fid)
    for number, fids in near.items():
        center = QgsGeometry.fromPointXY(QgsGeometry.unaryUnion(members[number]).boundingBox().center())
        gaps = {fid: center.distance(areas[fid]) for fid in fids}
        owner = min(gaps, key=gaps.get)
        keep = gaps[owner] == 0 or any(number in inside[fid] for fid in fids)
        for fid in fids:
            placed[fid].discard(number)
        if keep:
            placed[owner].add(number)
    return placed


def detect(parcelles, dxf):
    """Compte, par parcelle et par Layer, les objets du DXF qui y entrent, sans rien écrire : voir apply().

    Un objet compte une fois, même dessiné en plusieurs entités et même si la parcelle n'en contient qu'un bord.
    Un objet seulement limitrophe (à EDGE_GAP près) ne compte pas."""
    _check(parcelles)
    fld = layer_field(dxf)

    tr = None
    if dxf.crs().isValid() and parcelles.crs().isValid() and dxf.crs() != parcelles.crs():
        tr = QgsCoordinateTransform(dxf.crs(), parcelles.crs(), QgsProject.instance().transformContext())

    items = []
    for f in track(dxf.getFeatures(), "Lecture des lignes", dxf.featureCount()):
        g = f.geometry()
        if g.isNull() or g.isEmpty():
            continue
        if tr is not None:
            g = QgsGeometry(g)
            g.transform(tr)
        items.append((g, _name(f[fld])))
    names = {name for _g, name in items}
    for name, wkt in json.loads(dxf.customProperty(OLD_KEY, "") or "[]"):
        if name in names:               # reconnu ci-dessous comme ancien tronçon : jamais compté
            items.append((QgsGeometry.fromWkt(wkt), name))
    kept, duplicates = split_duplicates(items)      # utile pour une couche importée par une ancienne version
    objects = dict(zip(kept, group_objects([items[i] for i in kept])))
    old = {kept[k] for k in old_parts([items[i] for i in kept])}
    index = QgsSpatialIndex()
    for i, (g, _layer) in enumerate(items):
        entry = QgsFeature(i)
        entry.setGeometry(g)
        index.addFeature(entry)

    titref, statut, consistance = (getter(parcelles, n) for n in (F_TITREF, F_STATUT, F_DXF))
    same_count = parcelles.customProperty(COUNT_KEY, "") == COUNT_VERSION
    rec, first = ConsRecap(), True
    rec.duplicates = duplicates
    areas, touched = {}, {}
    for p in track(parcelles.getFeatures(), "Recherche dans chaque parcelle", parcelles.featureCount()):
        pg, hits = p.geometry(), []
        if not pg.isNull() and not pg.isEmpty():
            engine = QgsGeometry.createGeometryEngine(pg.constGet())
            engine.prepareGeometry()
            hits = [i for i in index.intersects(pg.boundingBox()) if engine.intersects(items[i][0].constGet())]
        areas[p.id()], touched[p.id()] = pg, hits
    current = {fid: sorted(i for i in hits if i in objects and i not in old) for fid, hits in touched.items()}
    present = {i: n for i, n in objects.items() if i not in old}
    inside = _objects_inside(current, areas, items, present)
    placed = _place_poles(inside, current, areas, items, present)

    for p in track(parcelles.getFeatures(), "Comptage des objets", parcelles.featureCount()):
        rec.n_parcelles += 1
        pg, touching = areas[p.id()], current[p.id()]
        counts = count_objects(pg, [i for i in touching if objects[i] in placed[p.id()]], items, objects)
        if counts:
            rec.with_dxf += 1
            for name in counts:
                rec.by_layer[name] = rec.by_layer.get(name, 0) + 1
        else:
            rec.without_dxf += 1
        before, new = consistance(p), format_consistance(counts)
        rec.values[p.id()] = new
        first = first and not before
        if before.casefold() == new.casefold() or statut(p) not in LOCKED:     # PUIT devenu puit : rien de nouveau
            continue
        # Valeur écrite par une version précédente (« 3 PE » pour un poteau) : même contenu, seul le comptage change
        hits = touched[p.id()]
        single = sorted(i for i in hits if i in objects)
        by_entity = [format_consistance(Counter(items[i][1] for i in ids)).casefold() for ids in (single, hits)]
        by_entity.append(format_consistance(Counter({objects[i]: items[i][1] for i in single}.values())).casefold())
        for networks in (True, False):
            counts = count_objects(pg, touching, items, objects, networks=networks)
            by_entity.append(format_consistance(counts).casefold())
        counts = count_objects(pg, [i for i in touching if objects[i] in inside[p.id()]], items, objects)
        by_entity.append(format_consistance(counts).casefold())
        if not same_count and before.casefold() in by_entity:
            rec.recounted += 1
        else:
            rec.changes.append(ConsChange(p.id(), titref(p), statut(p), before, new))
    if first:                           # première détection du projet : rien à comparer
        rec.changes, rec.recounted = [], 0
    rec.changes.sort(key=lambda c: (len(c.titref), c.titref))
    return rec


def apply(parcelles, rec, keep=False):
    """Écrit Consistance_DXF. keep : les parcelles de rec.changes gardent leur ancienne valeur.

    Sinon une copie de sécurité garde la trace de ce que valaient ces parcelles."""
    path = layer_file(parcelles)
    if (rec.recounted or rec.changes and not keep) and path:
        rec.backup = backup(path)
    (fidx,) = _ensure_fields(parcelles, [F_DXF])
    kept = {c.fid for c in rec.changes} if keep else set()
    _write(parcelles, {fid: {fidx: text or NULL} for fid, text in rec.values.items() if fid not in kept})
    parcelles.setCustomProperty(COUNT_KEY, COUNT_VERSION)
