# -*- coding: utf-8 -*-
"""Jointures attributaires sur la couche Parcelles (clé : titref)."""
import re
from collections import defaultdict

from qgis.core import QgsField

from .compat import NULL, STRING
from .constants import (
    F_AFFECTEE, F_DATE, F_DXF, F_LEGIBLE, F_OBS, F_PV, F_STATUT, F_TITREF, F_TRANCHE,
)
from .layers import is_phone_field
from .progress import chunks, track
from .tables import norm_id, unique_values

SEP = " | "
RESERVED = {F_TITREF, F_STATUT, F_OBS, F_LEGIBLE, F_DXF, F_TRANCHE, F_DATE, F_AFFECTEE, F_PV}


class JoinError(Exception):
    pass


class Recap(object):
    def __init__(self, added_fields=None):
        self.merged = 0
        self.only_layer = 0
        self.kept = 0      # déjà légibles (livraisons précédentes), conservées
        self.only_table = 0
        self.only_table_ids = []
        self.multi = 0
        self.deduped = 0   # parcelles où au moins un doublon de valeur a été supprimé
        self.phones = 0    # parcelles dont le téléphone saisi sur le terrain a été conservé
        self.added_fields = list(added_fields or [])


def _check(layer):
    if layer is None or not layer.isValid():
        raise JoinError("Sélectionnez d'abord une couche Parcelles valide.")
    if layer.isEditable():
        raise JoinError("La couche est en mode édition : enregistrez et fermez l'édition avant la jointure.")
    if layer.fields().indexOf(F_TITREF) < 0:
        raise JoinError(f"Le champ « {F_TITREF} » est introuvable dans cette couche.")


def _ensure_fields(layer, names):
    missing = [n for n in names if layer.fields().indexOf(n) < 0]
    if missing:
        if not layer.dataProvider().addAttributes([QgsField(n, STRING) for n in missing]):
            raise JoinError("Impossible d'ajouter les champs à la couche.")
        layer.updateFields()
    return [layer.fields().indexOf(n) for n in names]


def _write(layer, changes):
    for part in chunks(changes.items(), "Écriture des valeurs"):
        if not layer.dataProvider().changeAttributeValues(dict(part)):
            raise JoinError("Écriture des valeurs impossible (couche en lecture seule ?).")
    layer.triggerRepaint()


def _table_ids(table, id_idx):
    return {norm_id(r[id_idx]) for r in table.rows if norm_id(r[id_idx])}


def join_legible(layer, table, id_idx, keep=False, tranche=""):
    """Bornage_Legible = OUI si le titref est dans l'Excel.

    keep : les parcelles déjà légibles le restent (l'Excel ne contient que la nouvelle livraison).
    tranche : nom de la livraison, écrit une seule fois par parcelle (la première livraison fait foi)."""
    _check(layer)
    tranche = tranche.strip()
    (fidx,) = _ensure_fields(layer, [F_LEGIBLE])
    if tranche:
        _ensure_fields(layer, [F_TRANCHE])
    tidx = layer.fields().indexOf(F_TRANCHE)
    ids = _table_ids(table, id_idx)
    seen_layer, changes, rec = set(), {}, Recap()
    for feat in track(layer.getFeatures(), "Recherche des parcelles légibles", layer.featureCount()):
        key = norm_id(feat[F_TITREF])
        seen_layer.add(key)
        ok = key in ids
        old = keep and feat[fidx] == "OUI"
        vals = {fidx: "OUI" if ok or old else NULL}
        if tidx >= 0:
            if not ok and not old:
                vals[tidx] = NULL
            elif ok and tranche and not (keep and feat[tidx] not in (None, NULL, "")):
                vals[tidx] = tranche
        changes[feat.id()] = vals
        rec.kept += old and not ok
        rec.merged += ok
        rec.only_layer += (not ok)
    _write(layer, changes)
    missing = sorted(ids - seen_layer)
    rec.only_table, rec.only_table_ids = len(missing), missing[:15]
    return rec


def _phone_key(text):
    """Même numéro malgré l'écriture : « 0612345678 », « 612345678 » (zéro perdu par Excel), « +212 6 12… »."""
    digits = re.sub(r"\D", "", text)
    return re.sub(r"^(00212|212)?0*", "", digits) or text.strip().lower()


def merge_phones(old, new):
    """Numéros du terrain d'abord, puis ceux de l'Excel qui n'y sont pas déjà.

    Une valeur peut contenir plusieurs numéros (« 06… | 07… ») : ils sont comparés un par un."""
    out = {}
    for value in list(old) + list(new):
        for text in str(value).split("|"):
            if text.strip():
                out.setdefault(_phone_key(text), text.strip())
    return list(out.values())


def join_etat_juridique(layer, table, id_idx, col_idx_list):
    """Joint l'Excel (cumulé ou non) sans perdre ce qui existe déjà :

    parcelle absente de l'Excel ou case vide -> valeur conservée ; téléphone -> ajouté à celui saisi sur le terrain ;
    autres champs -> la valeur de l'Excel fait foi."""
    _check(layer)
    if not col_idx_list:
        raise JoinError("Sélectionnez au moins un champ à joindre.")
    names = []
    for i in col_idx_list:
        n = table.fields[i].strip()
        names.append(n + "_ej" if n in RESERVED else n)
    fidx = _ensure_fields(layer, names)

    phones = {li for n, li in zip(names, fidx) if is_phone_field(n)}

    groups = defaultdict(list)
    for r in table.rows:
        k = norm_id(r[id_idx])
        if k:
            groups[k].append(r)

    seen_layer, changes, rec = set(), {}, Recap(names)
    for feat in track(layer.getFeatures(), "Jointure de l'état juridique", layer.featureCount()):
        key = norm_id(feat[F_TITREF])
        seen_layer.add(key)
        rows = groups.get(key)
        if not rows:
            rec.only_layer += 1
            continue
        vals, had_dup, kept_phone = {}, False, False
        for ci, li in zip(col_idx_list, fidx):
            uniq, dropped = unique_values(r[ci] for r in rows)
            had_dup = had_dup or dropped > 0
            current = feat[li]
            old = [] if current in (None, NULL) else [v.strip() for v in str(current).split("|") if v.strip()]
            if not uniq:
                if old and li in phones:
                    kept_phone = True
                continue
            if li in phones and old:
                merged = merge_phones(old, uniq)
                kept_phone = kept_phone or len(merged) > len(merge_phones([], uniq))
                uniq = merged
            vals[li] = SEP.join(uniq)
        rec.phones += kept_phone
        if vals:
            changes[feat.id()] = vals
        rec.merged += 1
        rec.multi += len(rows) > 1
        rec.deduped += had_dup
    _write(layer, changes)
    missing = sorted(set(groups) - seen_layer)
    rec.only_table, rec.only_table_ids = len(missing), missing[:15]
    return rec
