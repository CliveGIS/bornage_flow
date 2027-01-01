# -*- coding: utf-8 -*-
"""Création des couches Parcelles (GPKG) et Bornes (CSV), formulaire et projet."""
import csv
import os
import re
import unicodedata
from qgis.core import (
    QgsAttributeEditorField, QgsCoordinateReferenceSystem, QgsDefaultValue, QgsEditorWidgetSetup,
    QgsFeature, QgsField, QgsFillSymbol, QgsGeometry, QgsPalLayerSettings,
    QgsPointXY, QgsProject, QgsSingleSymbolRenderer, QgsTextBufferSettings,
    QgsTextFormat, QgsVectorFileWriter, QgsVectorLayer, QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import QUrl

from .log import log_ignored
from .progress import chunks, feedback, phase, track
from .apple_maps import button_element
from .compat import NULL, STRING, enum, tab_layout
from .constants import (
    BASEMAPS_GROUP, CRS, DEFAULT_STATUT, EXISTANT_GROUP, F_AFFECTEE, F_DATE, F_DXF, F_LEGIBLE,
    F_OBS, F_PV, F_STATUT, F_TEL, F_TITREF, GROUP, STATUTS,
)


class LayerError(Exception):
    pass


def getter(layer, name):
    """Fonction entité -> texte du champ ('' si le champ manque ou est vide)."""
    idx = layer.fields().indexOf(name)

    def read(feature):
        value = feature[idx] if idx >= 0 else None
        return "" if value is None or value == NULL else str(value).strip()
    return read


class ExportResult(object):
    def __init__(self, gpkg_path, csv_path, parcelles, bornes, n_parcelles, n_bornes, skipped):
        self.gpkg_path = gpkg_path
        self.csv_path = csv_path
        self.parcelles = parcelles
        self.bornes = bornes
        self.n_parcelles = n_parcelles
        self.n_bornes = n_bornes
        self.skipped = skipped


def polygon(parcelle):
    pts = []
    for b in parcelle.bornes:
        pt = QgsPointXY(b.x, b.y)
        if not pts or pt != pts[-1]:
            pts.append(pt)
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    if len(pts) < 3:
        return None
    return QgsGeometry.fromPolygonXY([pts + [pts[0]]])


def _remove_gpkg(path):
    for suffix in ("", "-wal", "-shm"):
        p = path + suffix
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                raise LayerError(f"Impossible de remplacer « {os.path.basename(path)} » : "
                                 "retirez d'abord la couche existante du projet.")


def _writer_ok(code):
    """Code retour de QgsVectorFileWriter : 0 / NoError, quelle que soit la version (enum scopé ou non)."""
    return code == enum(QgsVectorFileWriter, "WriterError", "NoError")


def replace_gpkg(new, path):
    """Met `new` à la place de `path`."""
    _remove_gpkg(path)
    os.replace(new, path)


def write_gpkg(layer, path, layer_name, transform=None):
    """Écrit une couche dans un GeoPackage neuf, reprojetée si `transform` est donnée."""
    _remove_gpkg(path)
    phase("Écriture du fichier")
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.fileEncoding = "UTF-8"
    opts.layerName = layer_name
    fb = feedback()             # à garder en variable : QGIS ne conserve pas la référence
    opts.feedback = fb
    if transform is not None:
        opts.ct = transform
    if layer.providerType() == "ogr" and layer.fields().lookupField("fid") >= 0:
        opts.layerOptions = ["FID=id_gpkg"]     # un champ « fid » de la source ne doit pas servir de clé primaire
    ctx = QgsProject.instance().transformContext()
    # V3 : QGIS >= 3.20 · V2 : 3.10 -> 3.x · l'ancienne API n'existe plus en QGIS 4
    writer = (getattr(QgsVectorFileWriter, "writeAsVectorFormatV3", None)
              or getattr(QgsVectorFileWriter, "writeAsVectorFormatV2", None))
    if writer is not None:
        res = writer(layer, path, ctx, opts)
    else:
        res = QgsVectorFileWriter.writeAsVectorFormat(layer, path, opts)
    if not _writer_ok(res[0]):
        raise LayerError(f"Écriture GeoPackage échouée : {res[1] if len(res) > 1 else res[0]}")


def borne_rows(result, keep=lambda parcelle, borne: True):
    """Lignes (nom, x, y) sans doublon, dans l'ordre du DAT."""
    return list(dict.fromkeys((b.name, b.xs, b.ys) for p in result.parcelles for b in p.bornes if keep(p, b)))


def write_bornes(csv_path, rows):
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "x", "y"])
        w.writerows(rows)


def read_bornes(csv_path):
    with open(csv_path, newline="", encoding="utf-8") as fh:
        return [tuple(r) for r in list(csv.reader(fh))[1:] if len(r) == 3]


def load_bornes(csv_path):
    uri = QUrl.fromLocalFile(csv_path).toString() + f"?delimiter=,&xField=x&yField=y&crs={CRS}&detectTypes=no"
    bornes = QgsVectorLayer(uri, "Bornes", "delimitedtext")
    if not bornes.isValid():
        raise LayerError("Le fichier des bornes a été écrit mais n'a pas pu être chargé dans QGIS.")
    return bornes


def find_parcelles(extra_field=None):
    """Couches du projet ayant un titref, la bonne en premier : groupe BornageFlow, nom « Parcelles », puis légende."""
    root = QgsProject.instance().layerTreeRoot()
    grp = root.findGroup(GROUP)
    in_group = {n.layerId() for n in grp.findLayers()} if grp is not None else set()
    old = root.findGroup(EXISTANT_GROUP)        # les titres existants ont aussi un titref
    ignored = {n.layerId() for n in old.findLayers()} if old is not None else set()
    found = []
    for node in root.findLayers():
        lyr = node.layer()
        if isinstance(lyr, QgsVectorLayer) and lyr.isValid() and lyr.id() not in ignored:
            names = [f.name() for f in lyr.fields()]
            if F_TITREF in names and (extra_field is None or extra_field in names):
                found.append(lyr)
    return sorted(found, key=lambda lyr: (lyr.id() not in in_group, lyr.name() != "Parcelles"))


def export(result, out_dir, stem):
    gpkg = os.path.join(out_dir, f"{stem}_parcelles.gpkg")
    csv_path = os.path.join(out_dir, f"{stem}_bornes.csv")

    mem = QgsVectorLayer(f"Polygon?crs={CRS}", "parcelles", "memory")
    pr = mem.dataProvider()
    pr.addAttributes([QgsField(F_TITREF, STRING), QgsField(F_DXF, STRING),
                      QgsField(F_STATUT, STRING), QgsField(F_OBS, STRING), QgsField(F_DATE, STRING)])
    mem.updateFields()
    feats, skipped = [], []
    for p in track(result.parcelles, "Dessin des parcelles", len(result.parcelles)):
        geom = polygon(p)
        if geom is None:
            skipped.append(p.titref)
            continue
        f = QgsFeature(mem.fields())
        f.setGeometry(geom)
        f.setAttributes([p.titref, NULL, DEFAULT_STATUT, NULL, NULL])
        feats.append(f)
    for part in chunks(feats, "Dessin des parcelles"):
        pr.addFeatures(part)

    write_gpkg(mem, gpkg, "parcelles")

    rows = borne_rows(result)
    write_bornes(csv_path, rows)
    parcelles = QgsVectorLayer(f"{gpkg}|layername=parcelles", "Parcelles", "ogr")
    bornes = load_bornes(csv_path)
    if not parcelles.isValid():
        raise LayerError("Les fichiers ont été écrits mais n'ont pas pu être chargés dans QGIS.")

    style_neutral(parcelles)   # le style de bornage s'applique après l'étape 2
    setup_form(parcelles)
    persist_style(parcelles)
    return ExportResult(gpkg, csv_path, parcelles, bornes, len(feats), len(rows), skipped)


# ------------------------------------------------------------------ formulaire / style de base
def style_neutral(layer):
    """Style provisoire (étape 1) : le champ Bornage_Legible n'existe pas encore."""
    from qgis.PyQt.QtGui import QColor
    sym = QgsFillSymbol.createSimple({"color": "15,118,110,45", "outline_color": "#0F766E", "outline_width": "0.5"})
    layer.setRenderer(QgsSingleSymbolRenderer(sym))
    s = QgsPalLayerSettings()
    s.fieldName = F_TITREF
    fmt = QgsTextFormat()
    fmt.setSize(8)
    fmt.setColor(QColor("#1E293B"))
    buf = QgsTextBufferSettings()
    buf.setEnabled(True)
    buf.setSize(0.8)
    fmt.setBuffer(buf)
    s.setFormat(fmt)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(s))
    layer.setLabelsEnabled(True)


def hide_fid(layer):
    """Masque la clé primaire « fid » du GeoPackage (table attributaire + formulaires).

    Un GeoPackage exige cette clé : elle ne peut pas être supprimée, seulement cachée."""
    try:
        fields = layer.fields()
        names = {f.name() for f in fields if f.name().lower() == "fid"}
        try:
            for i in layer.dataProvider().pkAttributeIndexes():
                names.add(fields.at(i).name())
        except Exception:
            log_ignored("(core/layers.py)")
        if not names:
            return
        for n in names:
            idx = fields.indexOf(n)
            if idx >= 0:
                layer.setEditorWidgetSetup(idx, QgsEditorWidgetSetup("Hidden", {}))
        cfg = layer.attributeTableConfig()
        cfg.update(fields)
        cols = cfg.columns()
        for c in cols:
            if c.name in names:
                c.hidden = True
        cfg.setColumns(cols)
        layer.setAttributeTableConfig(cfg)
    except Exception:       # purement esthétique : ne doit jamais bloquer le workflow
        log_ignored("(core/layers.py)")


_TEL_RE = re.compile(r"\b(tel|tele|tels|telephones?|telephonique|gsm|portable|mobile|phone)\b")


def is_phone_field(name):
    """« Tél », « tele », « N° Téléphone », « NUM_TEL », « GSM (F) »… (le nom varie selon l'Excel)."""
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return _TEL_RE.search(re.sub(r"[^a-z]+", " ", s)) is not None


def form_order(names):
    """Ordre de saisie terrain : Statut, Observation, téléphone(s), titref, date, puis les autres dans leur ordre."""
    first = [n for n in (F_STATUT, F_OBS) if n in names]
    first += [n for n in names if n not in first and is_phone_field(n)]
    first += [n for n in (F_TITREF, F_DATE) if n in names]
    return first + [n for n in names if n not in first]


def _set_form(layer, names, button_at):
    """Formulaire = champs visibles dans l'ordre `names` + bouton Apple Maps après les `button_at` premiers."""
    fields = layer.fields()
    cfg = layer.editFormConfig()
    cfg.setLayout(tab_layout())
    cfg.clearTabs()
    root = cfg.invisibleRootContainer()
    button = button_element(layer, root)
    for i, n in enumerate(names + [None]):
        if i == button_at and button is not None:
            root.addChildElement(button)
        idx = fields.indexOf(n) if n is not None else -1
        if idx >= 0 and layer.editorWidgetSetup(idx).type() != "Hidden":
            root.addChildElement(QgsAttributeEditorField(n, idx, root))
    layer.setEditFormConfig(cfg)


def setup_point_form(layer):
    """Bornes et DETAILS_BORNAGE : leurs champs, puis le bouton Apple Maps."""
    names = [f.name() for f in layer.fields()]
    _set_form(layer, names, len(names))


def order_form(layer):
    """Applique form_order() au formulaire (QGIS et QField) et aux colonnes de la table attributaire.

    Le bouton Apple Maps vient entre le téléphone et titref."""
    fields = layer.fields()
    names = form_order([f.name() for f in fields])
    head = sum(1 for n in names if n in (F_STATUT, F_OBS) or is_phone_field(n))
    _set_form(layer, names, head)

    rank = {n: i for i, n in enumerate(names)}
    table = layer.attributeTableConfig()
    table.update(fields)
    table.setColumns(sorted(table.columns(), key=lambda c: rank.get(c.name, len(rank))))
    layer.setAttributeTableConfig(table)


ALIASES = {F_STATUT: "Statut Bornage", F_OBS: "Observation Bornage", F_LEGIBLE: "Bornage Légible",
           F_DXF: "Consistance DXF", F_TEL: "Téléphone", F_DATE: "Date de sortie terrain",
           F_AFFECTEE: "Parcelle affectée à", F_PV: "Date de bornage (PV)"}
READ_ONLY = (F_DATE, F_AFFECTEE)       # remplis par le plugin


def setup_form(layer):
    """Liste de valeurs, valeurs par défaut, alias et champs en lecture seule (idempotent)."""
    fields = layer.fields()
    for name, alias in ALIASES.items():
        if fields.indexOf(name) >= 0:
            layer.setFieldAlias(fields.indexOf(name), alias)
    idx = fields.indexOf(F_STATUT)
    if idx >= 0:
        choices = [{label: value} for label, value in STATUTS]
        layer.setEditorWidgetSetup(idx, QgsEditorWidgetSetup("ValueMap", {"map": choices}))
        layer.setDefaultValueDefinition(idx, QgsDefaultValue(f"'{DEFAULT_STATUT}'"))
    idx = fields.indexOf(F_DATE)
    if idx >= 0:
        from .tracking import date_expression       # import tardif : tracking dépend de joiner, qui dépend de layers
        layer.setDefaultValueDefinition(idx, QgsDefaultValue(date_expression(), True))
    idx = fields.indexOf(F_PV)
    if idx >= 0:            # modifiable : une date peut être corrigée à la main
        layer.setEditorWidgetSetup(idx, QgsEditorWidgetSetup("DateTime", {
            "field_format": "dd/MM/yyyy", "display_format": "dd/MM/yyyy", "calendar_popup": True, "allow_null": True}))
    cfg = layer.editFormConfig()
    for name in READ_ONLY:
        if fields.indexOf(name) >= 0:
            cfg.setReadOnly(fields.indexOf(name), True)
    layer.setEditFormConfig(cfg)
    hide_fid(layer)
    order_form(layer)


def persist_style(layer):
    """Enregistre style + formulaire dans le GPKG (réouverture hors projet)."""
    try:
        # Les anciennes versions de QGIS demandent s'il faut remplacer un style existant : on le retire d'abord.
        _n, ids, names, _descriptions, _error = layer.listStylesInDatabase()
        for style_id, name in zip(ids, names):
            if name == "BornageFlow":
                layer.deleteStyleFromDatabase(style_id)
        layer.saveStyleToDatabase("BornageFlow", "Style BornageFlow", True, "")
    except Exception:        # non bloquant : le style reste dans le projet
        log_ignored("(core/layers.py)")


# ------------------------------------------------------------------ projet
def add_to_project(layer, visible=True, bottom=False, group=GROUP):
    prj = QgsProject.instance()
    root = prj.layerTreeRoot()
    grp = root.findGroup(group) or root.insertGroup(0, group)
    for node in list(grp.findLayers()):
        if node.layer() and node.layer().name() == layer.name():
            prj.removeMapLayer(node.layerId())
    prj.addMapLayer(layer, False)
    node = grp.addLayer(layer) if bottom else grp.insertLayer(0, layer)
    if node is not None:
        node.setItemVisibilityChecked(visible)


def pause_feature_count(layer):
    """Suspend le décompte pendant un changement de style : QGIS compterait avec des règles incomplètes ([N/A])."""
    node = QgsProject.instance().layerTreeRoot().findLayer(layer.id())
    if node is not None:
        node.setCustomProperty("showFeatureCount", 0)


def enable_feature_count(layer):
    """Affiche le décompte des entités à côté de chaque règle dans le panneau des couches."""
    node = QgsProject.instance().layerTreeRoot().findLayer(layer.id())
    if node is not None:
        node.setCustomProperty("showFeatureCount", 0)   # bascule : force le recalcul
        node.setCustomProperty("showFeatureCount", 1)


def prepare_project_crs():
    """EPSG:26191 si le projet est vide ou ne contient que les fonds de carte (qui l'auraient mis en 3857)."""
    prj = QgsProject.instance()
    root = prj.layerTreeRoot()
    base = root.findGroup(BASEMAPS_GROUP)
    base_ids = {n.layerId() for n in base.findLayers()} if base is not None else set()
    if not (set(prj.mapLayers()) - base_ids):
        prj.setCrs(QgsCoordinateReferenceSystem(CRS))
