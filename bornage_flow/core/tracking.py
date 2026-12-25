# -*- coding: utf-8 -*-
"""Traçabilité : date et heure de chaque changement de Statut_Bornage, écrites par QGIS et QField à la saisie.

Le champ contient l'historique, du plus récent au plus ancien :
    2026-12-24 10:15:02 Positif | 2026-11-30 16:40:55 Retour

La dernière entrée porte le statut daté : comparer ce statut au statut actuel suffit pour savoir s'il a changé.
Modifier un autre champ (observation, téléphone…) ne touche donc pas la date.
"""
from .compat import NULL
from .constants import DEFAULT_STATUT, F_DATE, F_STATUT
from .joiner import _ensure_fields, _write

UNKNOWN = "date inconnue :"
CORRECTION = "5 minutes"        # une erreur de saisie corrigée dans ce délai ne laisse pas de trace


def date_expression():
    """Expression « appliquer à la mise à jour » ; elle n'utilise que des champs de l'objet (QGIS et QField)."""
    fmt = "'yyyy-MM-dd HH:mm:ss'"

    def statut(entry):
        return f"regexp_replace({entry}, '^.*[0-9:] ', '')"

    def first(history):
        return f"trim(regexp_substr({history}, '^([^|]*)'))"

    return (
        f"with_variable('s', coalesce(\"{F_STATUT}\", '{DEFAULT_STATUT}'), "
        f"with_variable('h', coalesce(\"{F_DATE}\", ''), "
        f"with_variable('top', {first('@h')}, "
        # b : historique sans la dernière entrée si elle vient d'être saisie (correction immédiate)
        f"with_variable('b', if(left(@top, 1) = '2' AND left(@top, 19) > "
        f"format_date(now() - to_interval('{CORRECTION}'), {fmt}), "
        "trim(regexp_replace(@h, '^[^|]*[|]?', '')), @h), "
        f"CASE WHEN @h <> '' AND @s = {statut('@top')} THEN @h "
        f"WHEN @b <> '' AND @s = {statut(first('@b'))} THEN @b "
        f"WHEN @b = '' AND @s = '{DEFAULT_STATUT}' THEN NULL "
        f"ELSE format_date(now(), {fmt}) || ' ' || @s || if(@b = '', '', ' | ' || @b) END))))"
    )


def ensure_date_field(layer):
    """Crée le champ s'il manque. Les résultats déjà saisis reçoivent « date inconnue », jamais une fausse date."""
    if layer.fields().indexOf(F_STATUT) < 0 or layer.fields().indexOf(F_DATE) >= 0:
        return False
    (idx,) = _ensure_fields(layer, [F_DATE])
    changes = {}
    for f in layer.getFeatures():
        s = f[F_STATUT]
        if s not in (None, NULL, "", DEFAULT_STATUT):
            changes[f.id()] = {idx: f"{UNKNOWN} {s}"}
    _write(layer, changes)
    return True
