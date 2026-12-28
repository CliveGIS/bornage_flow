# -*- coding: utf-8 -*-
"""Étape 8 : projet QGIS enregistré dans le dossier du DAT + archive ZIP prête pour QField.

Règles appliquées :
  * chemins relatifs : le projet s'ouvre sur n'importe quel téléphone ;
  * couches hors du dossier : copiées dans le dossier, puis le projet pointe vers la copie
    (l'original n'est jamais modifié) ;
  * GeoPackage : copie par l'API de sauvegarde SQLite. QGIS les ouvre en mode WAL : les dernières saisies
    peuvent n'exister que dans le fichier « -wal », une simple copie du .gpkg les perdrait ;
  * ZIP léger : le projet, le bouton de recherche et les fichiers des couches du projet, rien d'autre. Les DAT, Excel,
    DXF, SHP… du dossier restent sur l'ordinateur ; les GeoPackage sont compactés avant la compression ;
  * recherche : titref est le nom d'affichage des Parcelles et un petit plugin QField (projet.qml, à côté du projet)
    ajoute les boutons « N° » (recherche) et « Bilan » (jour et mois) ;
  * projet en première position dans le ZIP : QField ouvre le premier .qgs/.qgz qu'il rencontre.
"""
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime

from qgis.core import QgsDataProvider, QgsMapLayer, QgsProject
from qgis.PyQt.QtCore import QUrl, QUrlQuery

from .compat import enum
from .constants import (
    BACKUP_DIR, DEFAULT_STATUT, DETAILS_GROUP, DXF_NAME, EXISTANT_GROUP, F_DATE, F_LEGIBLE, F_OBS, F_STATUT, F_TEL,
    F_TITREF, STATUT_COLORS, STATUTS,
)
from .joiner import _ensure_fields
from .layers import LayerError, find_parcelles, is_phone_field, persist_style, setup_form, setup_point_form
from .log import log_ignored
from .progress import phase, pulse, track
from .tracking import ensure_date_field
from .styles import ensure_retour_rule, get_label_map

PROJECT_EXT = (".qgz", ".qgs")
SQLITE_EXT = (".gpkg", ".sqlite")
_OUR_ZIP = re.compile(r"_QField(_\d{4}-\d\d-\d\d_\d\dh\d\d)?\.zip$", re.IGNORECASE)
_JUNK_EXT = ("-wal", "-shm", "-journal", ".lock", ".tmp", ".bak", "~")
_JUNK_NAMES = ("thumbs.db", "desktop.ini", ".ds_store")
PLUGIN_QML = os.path.join(os.path.dirname(os.path.dirname(__file__)), "qfield", "terrain.qml")
PLUGIN_MARK = "// BornageFlow"
_FORBIDDEN = '\\/:*?"<>|'
_ONLINE = ("wms", "wfs", "oapif", "wcs", "arcgismapserver", "arcgisfeatureserver", "vectortile", "xyzvectortiles")


class PackageResult(object):
    def __init__(self, project_path, zip_path, n_files, size, copied, warnings, tel_created,
                 search_button, left_out):
        self.project_path = project_path
        self.zip_path = zip_path
        self.n_files = n_files
        self.size = size
        self.copied = copied
        self.warnings = warnings
        self.tel_created = tel_created
        self.search_button = search_button
        self.left_out = left_out            # fichiers du dossier non envoyés (chemins relatifs)


# ------------------------------------------------------------------ chemins
def _norm(path):
    return os.path.normcase(os.path.realpath(path))


def _same(a, b):
    return _norm(a) == _norm(b)


def _inside(path, folder):
    try:
        base = _norm(folder)
        return os.path.commonpath([_norm(path), base]) == base
    except ValueError:          # Windows : lecteurs différents
        return False


def _rel(path, folder):
    return os.path.relpath(os.path.realpath(path), os.path.realpath(folder)).replace(os.sep, "/")


def human_size(n):
    if n < 1024 * 1024:
        return f"{max(1, round(n / 1024))} Ko"
    return f"{n / 1048576:.1f} Mo".replace(".", ",")


def layer_file(layer):
    """Chemin du fichier local d'une couche, sinon None (mémoire, base de données, service en ligne)."""
    src, prov = layer.source(), layer.providerType()
    if prov in ("ogr", "gdal"):
        path = src.split("|")[0]
        return None if path.startswith("/vsi") or not os.path.isabs(path) else path
    if prov == "delimitedtext":
        return QUrl(src).toLocalFile() or None
    if prov == "wms" and "type=mbtiles" in src:
        return QUrl(QUrlQuery(src).queryItemValue("url")).toLocalFile() or None
    return None


def _companions(path):
    """Le fichier et ses fichiers associés (.shx, .dbf, .prj, .tfw, .aux.xml…)."""
    folder, name = os.path.split(path)
    stem, ext = os.path.splitext(name)
    out = [path]
    if ext.lower() in SQLITE_EXT or not os.path.isdir(folder):
        return out
    single = ext.lower() in (".csv", ".txt", ".mbtiles")
    for n in sorted(os.listdir(folder)):
        full = os.path.join(folder, n)
        low = n.lower()
        if n == name or not os.path.isfile(full):
            continue
        if low.startswith(name.lower() + ".") or (
                not single and os.path.splitext(n)[0].lower() == stem.lower()
                and os.path.splitext(low)[1] in (".shx", ".dbf", ".prj", ".cpg", ".qix", ".sbn", ".sbx", ".qpj",
                                                 ".tfw", ".jgw", ".pgw", ".wld", ".ovr")):
            out.append(full)
    return out


def _sort_layers():
    """(couches locales [(couche, fichier)], avertissements)."""
    local, warnings = [], []
    for lyr in QgsProject.instance().mapLayers().values():
        prov = lyr.providerType() if hasattr(lyr, "providerType") else ""
        if not prov or prov in _ONLINE and "type=mbtiles" not in lyr.source():
            continue
        if prov == "memory":
            warnings.append(f"« {lyr.name()} » est une couche temporaire : son contenu ne sera pas transféré "
                            "(rendez-la permanente).")
            continue
        path = layer_file(lyr)
        if path and os.path.isfile(path):
            local.append((lyr, path))
        elif path:
            warnings.append(f"« {lyr.name()} » : fichier introuvable ({os.path.basename(path)}).")
        else:
            warnings.append(f"« {lyr.name()} » ({prov}) ne peut pas être copiée dans le ZIP.")
    return local, warnings


# ------------------------------------------------------------------ nom du projet et contenu du dossier
def project_filename(name):
    name = name.strip()
    if not name:
        raise LayerError("Donnez un nom au projet QGIS.")
    if any(c in _FORBIDDEN for c in name):
        raise LayerError(f"Le nom du projet ne doit pas contenir : {' '.join(_FORBIDDEN)}")
    return name if name.lower().endswith(PROJECT_EXT) else name + ".qgz"


def current_project_in(folder):
    """Nom du projet ouvert s'il est déjà enregistré dans ce dossier, sinon ''."""
    cur = QgsProject.instance().fileName()
    return os.path.basename(cur) if cur and _same(os.path.dirname(cur), folder) else ""


def zip_path_for(folder, filename, when):
    """Nom daté : le téléphone garde les anciens imports (« …_1 », « …_2 »), on doit pouvoir les distinguer."""
    return os.path.join(folder, f"{os.path.splitext(filename)[0]}_QField_{when:%Y-%m-%d_%Hh%M}.zip")


def _is_junk(name):
    low = name.lower()
    return low.startswith(("~$", ".~", ".")) or low.endswith(_JUNK_EXT) or low in _JUNK_NAMES


def folder_files(folder):
    """Tous les fichiers du dossier et de ses sous-dossiers (chemins relatifs), sans temporaires ni ZIP QField."""
    out = []
    for base, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not _is_junk(d) and d != BACKUP_DIR)
        out += [_rel(os.path.join(base, n), folder) for n in sorted(names, key=str.casefold)
                if not _is_junk(n) and not _OUR_ZIP.search(n)]
    return out


def layers_size():
    """Taille des fichiers des couches du projet, avant compression."""
    return sum(os.path.getsize(f) for f in {f for _lyr, path in _sort_layers()[0] for f in _companions(path)})


def field_files(folder, filename):
    """Le strict nécessaire pour QField : projet (en premier), bouton de recherche, fichiers des couches."""
    rels = {_rel(f, folder) for _lyr, path in _sort_layers()[0] if _inside(path, folder) for f in _companions(path)}
    plugin = os.path.splitext(filename)[0] + ".qml"
    if os.path.isfile(os.path.join(folder, plugin)):
        rels.add(plugin)
    return [filename] + sorted(rels - {filename}, key=str.casefold)


# ------------------------------------------------------------------ copie
def _is_sqlite(path):
    if not path.lower().endswith(SQLITE_EXT):
        return False
    with open(path, "rb") as fh:
        return fh.read(16) == b"SQLite format 3\x00"


def _copy(src, dst):
    """Copie fidèle ; pour un GeoPackage ouvert, inclut les saisies encore dans le journal « -wal »."""
    if not _is_sqlite(src):
        shutil.copy2(src, dst)
        return
    with closing(sqlite3.connect(src, timeout=10)) as a:
        if hasattr(a, "backup"):                        # Python 3.7+
            with closing(sqlite3.connect(dst)) as b:
                a.backup(b, pages=2000, progress=pulse)
                b.execute("PRAGMA journal_mode=DELETE")  # un seul fichier, sans -wal ni -shm
            return
        busy = a.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
        if busy:
            raise LayerError(f"« {os.path.basename(src)} » est occupé : fermez sa table attributaire et réessayez.")
    shutil.copy2(src, dst)


def _free_target(path, folder):
    """Chemin libre dans le dossier : un fichier existant n'est jamais écrasé."""
    stem, ext = os.path.splitext(os.path.basename(path))
    target, i = os.path.join(folder, stem + ext), 2
    while os.path.exists(target):
        target = os.path.join(folder, f"{stem}_{i}{ext}")
        i += 1
    return target


def _new_source(layer, old, new):
    if layer.providerType() in ("ogr", "gdal"):
        return new + layer.source()[len(old):]
    if layer.providerType() == "delimitedtext":
        url, dst = QUrl(layer.source()), QUrl.fromLocalFile(new)
        dst.setQuery(url.query())
        return dst.toString()
    query = QUrlQuery(layer.source())
    query.removeQueryItem("url")
    query.addQueryItem("url", QUrl.fromLocalFile(new).toString())
    return query.toString()


def _bring_inside(folder):
    """Copie dans le dossier les fichiers de couches externes et y rattache les couches du projet."""
    copied, targets = [], {}
    for lyr, path in _sort_layers()[0]:
        if _inside(path, folder):
            continue
        key = _norm(path)
        if key not in targets:
            target = _free_target(path, folder)
            new_stem = os.path.splitext(target)[0]
            old_stem = os.path.splitext(path)[0]
            for f in _companions(path):
                _copy(f, target if f == path else new_stem + f[len(old_stem):])
            targets[key] = target
            copied.append(os.path.basename(target))
        old_source = lyr.source()
        opts = QgsDataProvider.ProviderOptions()
        opts.transformContext = QgsProject.instance().transformContext()
        lyr.setDataSource(_new_source(lyr, path, targets[key]), lyr.name(), lyr.providerType(), opts)
        if not lyr.isValid():
            lyr.setDataSource(old_source, lyr.name(), lyr.providerType(), opts)
            raise LayerError(f"La couche « {lyr.name()} » n'a pas pu être rattachée à sa copie dans le dossier.")
    return copied


# ------------------------------------------------------------------ enregistrement + ZIP
def _relative_paths(prj):
    try:                                                # QGIS >= 3.22
        from qgis.core import Qgis
        prj.setFilePathStorage(Qgis.FilePathType.Relative)
    except (ImportError, AttributeError):
        prj.writeEntryBool("Paths", "/Absolute", False)


def _check_edits():
    dirty = [lyr.name() for lyr in QgsProject.instance().mapLayers().values()
             if hasattr(lyr, "isModified") and lyr.isModified()]
    if dirty:
        raise LayerError("Modifications non enregistrées dans : " + ", ".join(dirty)
                         + ". Enregistrez-les (ou annulez-les) puis relancez.")


def _prepare_form():
    """Formulaires terrain : ordre de saisie des Parcelles (téléphone créé s'il manque) et bouton Apple Maps."""
    created = False
    prj = QgsProject.instance()
    details = prj.layerTreeRoot().findGroup(DETAILS_GROUP)
    points = [n.layer() for n in details.findLayers()] if details is not None else []
    points += [lyr for lyr in prj.mapLayersByName("Bornes") if lyr.providerType() == "delimitedtext"]
    for lyr in points:
        if lyr is not None and lyr.isValid() and hasattr(lyr, "editFormConfig"):
            setup_point_form(lyr)
            if lyr.providerType() == "ogr":
                persist_style(lyr)
    for lyr in prj.mapLayers().values():
        names = [f.name() for f in lyr.fields()] if hasattr(lyr, "fields") else []
        if F_TITREF not in names or F_STATUT not in names:
            continue
        no_phone = not any(is_phone_field(n) for n in names)
        if (no_phone or F_DATE not in names) and lyr.isEditable():
            raise LayerError(f"« {lyr.name()} » est en mode édition : fermez l'édition puis relancez.")
        ensure_date_field(lyr)
        if no_phone:
            _ensure_fields(lyr, [F_TEL])
            created = True
        setup_form(lyr)
        lyr.setDisplayExpression(f'"{F_TITREF}"')
        ensure_retour_rule(lyr)                         # projets créés avant la version 1.15
        persist_style(lyr)
    return created


def _setup_search(parcelles):
    """Recherche de QField : les Parcelles par leur numéro, sans résultats des autres couches du plugin.

    Retourne un avertissement si d'autres couches contiennent aussi des parcelles, sinon ''."""
    prj = QgsProject.instance()
    searchable = enum(QgsMapLayer, "LayerFlag", "Searchable")
    groups = [prj.layerTreeRoot().findGroup(g) for g in (DETAILS_GROUP, EXISTANT_GROUP)]
    others = [n.layer() for g in groups if g is not None for n in g.findLayers()]
    others += prj.mapLayersByName("Bornes") + prj.mapLayersByName(DXF_NAME)
    old = [lyr for lyr in find_parcelles(F_STATUT) if parcelles is not None and lyr.id() != parcelles.id()]
    others += old
    for lyr in others:
        flags = lyr.flags() if lyr is not None else None
        if flags is not None and flags & searchable:
            lyr.setFlags(type(flags)(int(flags ^ searchable)))      # QGIS 4 : l'opération renvoie un int
    if not old:
        return ""
    names = ", ".join(f"« {lyr.name()} »" for lyr in old)
    return (f"Autre couche de parcelles dans le projet : {names}. La recherche « N° » utilise seulement "
            f"« {parcelles.name()} » ({os.path.basename(layer_file(parcelles) or '')}).")


def _write_search_plugin(project_path, lyr, when):
    """Écrit le plugin QField (« N° » et « Bilan ») à côté du projet. Retourne un avertissement, ou ''."""
    if lyr is None:
        return ""
    path = os.path.splitext(project_path)[0] + ".qml"
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            if not fh.read(200).startswith(PLUGIN_MARK):    # style ou plugin de l'utilisateur : jamais écrasé
                return (f"« {os.path.basename(path)} » existe déjà : les boutons « N° » et « Bilan » n'ont "
                        "pas été ajoutés. Renommez ce fichier puis relancez.")
    labels = get_label_map(lyr)
    numbers = [str(v) for v in lyr.uniqueValues(lyr.fields().indexOf(F_TITREF)) if v]
    has_legible = lyr.fields().indexOf(F_LEGIBLE) >= 0
    config = {"layerId": lyr.id(), "layerName": lyr.name(), "field": F_TITREF,
              "ownerFields": [labels[k] for k in ("prenom", "nom") if labels.get(k)],
              "digits": bool(numbers) and all(n.isdigit() for n in numbers),
              "exported": f"{when:%d/%m/%Y à %Hh%M}",
              "project": os.path.splitext(os.path.basename(project_path))[0],
              "dateField": F_DATE, "statusField": F_STATUT, "noteField": F_OBS,
              "legibleField": F_LEGIBLE if has_legible else "", "defaultStatus": DEFAULT_STATUT,
              "statuses": [{"value": v, "label": label, "color": STATUT_COLORS.get(v, "")}
                           for label, v in STATUTS if v != DEFAULT_STATUT]}
    with open(PLUGIN_QML, encoding="utf-8") as fh:
        code = fh.read()
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(code.replace("@CONFIG@", json.dumps(config)))
    return ""


def _compact(path):
    """Retire l'espace vide laissé dans un GeoPackage par les suppressions et les mises à jour (copie du ZIP)."""
    try:
        with closing(sqlite3.connect(path)) as db:
            db.set_progress_handler(pulse, 20000)
            db.execute("VACUUM")
    except sqlite3.Error:               # sans gravité : la copie reste valable, seulement plus grosse
        log_ignored("(core/qfield.py)")


def _add(archive, path, rel):
    """Ajoute un fichier au ZIP par morceaux, pour garder la fenêtre réactive."""
    info = zipfile.ZipInfo.from_file(path, rel)
    info.compress_type = zipfile.ZIP_DEFLATED
    if sys.version_info >= (3, 7):
        info._compresslevel = archive.compresslevel     # ZipFile.open n'applique pas le niveau de l'archive
    with open(path, "rb") as src, archive.open(info, "w") as dst:
        for block in iter(lambda: src.read(1 << 20), b""):
            dst.write(block)
            pulse()


def _write_zip(folder, rels, zip_path):
    """Écrit l'archive à part, la contrôle, puis remplace l'ancienne : jamais de ZIP à moitié écrit."""
    part = zip_path + ".tmp"
    tmp = tempfile.mkdtemp(prefix="bornageflow_")
    best = {"compresslevel": 9} if sys.version_info >= (3, 7) else {}
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, **best) as z:
            for i, rel in enumerate(track(rels, "Création du ZIP", len(rels))):
                src = os.path.join(folder, rel)
                if _is_sqlite(src):
                    snap = os.path.join(tmp, f"{i}.gpkg")
                    _copy(src, snap)
                    _compact(snap)
                    _add(z, snap, rel)
                    os.remove(snap)
                else:
                    _add(z, src, rel)
        with zipfile.ZipFile(part) as z:
            bad = z.testzip()
        if bad:
            raise LayerError(f"Archive ZIP défectueuse (« {bad} »).")
        os.replace(part, zip_path)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                log_ignored("(core/qfield.py)")


def build(folder, name, parcelles=None):
    """Enregistre le projet dans `folder` puis crée le ZIP léger pour QField.

    parcelles : couche de travail, utilisée par la recherche « N° » ; déduite du projet si absente."""
    if not folder or not os.path.isdir(folder):
        raise LayerError("Choisissez d'abord un dossier valide.")
    if not os.access(folder, os.W_OK):
        raise LayerError(f"Le dossier n'est pas accessible en écriture :<br>{folder}")
    filename = project_filename(name)
    prj = QgsProject.instance()
    if not prj.mapLayers():
        raise LayerError("Le projet est vide : faites d'abord l'étape 1.")
    _check_edits()

    phase("Vérification des couches")
    copied = _bring_inside(folder)
    if parcelles is None or parcelles.fields().indexOf(F_STATUT) < 0:
        parcelles = next(iter(find_parcelles(F_STATUT)), None)
    several = _setup_search(parcelles)
    tel_created = _prepare_form()
    _relative_paths(prj)
    phase("Enregistrement du projet")
    path = os.path.join(folder, filename)
    if not prj.write(path):
        raise LayerError(f"Enregistrement du projet impossible : {prj.error()}")

    when = datetime.now()
    notice = _write_search_plugin(path, parcelles, when)
    rels = field_files(folder, filename)
    left_out = sorted(set(folder_files(folder)) - set(rels), key=str.casefold)
    zip_path = zip_path_for(folder, filename, when)
    _write_zip(folder, rels, zip_path)
    return PackageResult(path, zip_path, len(rels), os.path.getsize(zip_path), copied,
                         _sort_layers()[1] + [w for w in (several, notice) if w],
                         tel_created, not notice, left_out)
