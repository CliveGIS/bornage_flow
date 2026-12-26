# -*- coding: utf-8 -*-
"""Étape 9 : met à jour le borneur et la date de bornage des parcelles positives et négatives, depuis un Excel.

Seuls Parcelle_Affectee et Date_PV sont écrits. Aucune parcelle n'est ajoutée ni supprimée.
Date_Bornage (sortie terrain, saisie sur le téléphone) n'est jamais modifiée ici.
"""
import re
import unicodedata
from collections import Counter, OrderedDict, defaultdict
from datetime import date, timedelta

from . import monthly
from .constants import DEFAULT_STATUT, F_AFFECTEE, F_PV, F_STATUT, F_TITREF, S_NEGATIF, S_POSITIF
from .joiner import _check, _ensure_fields, _write
from .layers import LayerError, getter, persist_style, setup_form
from .progress import track
from .qfield import layer_file
from .tables import norm_id, unique_values

DATE_FMT = "%d/%m/%Y"
CONCERNED = (S_POSITIF, S_NEGATIF)      # les autres statuts ne sont jamais modifiés ici
_YEAR_FIRST = re.compile(r"(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})(?:[ T].*)?")      # cellule date lue par GDAL
_DAY_FIRST = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?: .*)?")    # texte jj/mm/aaaa
_SERIAL = re.compile(r"\d{5}")                                                     # date Excel au format « Standard »


class Result(object):
    def __init__(self):
        self.updated = 0            # parcelles modifiées
        self.same = 0               # déjà à jour
        self.replaced = 0           # modifiées en remplaçant un borneur ou une date déjà présents
        self.shares = []            # [(borneur, {statut: nombre de parcelles concernées})]
        self.by_statut = Counter()  # parcelles concernées, par statut
        self.skipped = {}           # {statut: numéros} ni positifs ni négatifs : non modifiés
        self.missing = []           # numéros de l'Excel absents de Parcelles
        self.conflicts = []         # numéros avec deux borneurs ou deux dates différents
        self.bad_dates = []         # [(numéro, texte illisible)]
        self.empty = []             # numéros sans borneur ni date
        self.backup = ""


# ------------------------------------------------------------------ lecture de l'Excel
def parse_day(text):
    """Date d'une cellule : vraie date Excel, jj/mm/aaaa ou aaaa-mm-jj. ValueError si elle est illisible."""
    text = text.strip()
    m = _YEAR_FIRST.fullmatch(text)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = _DAY_FIRST.fullmatch(text)
        if m:
            d, mo, y = map(int, m.groups())
            y += 2000 if y < 100 else 0
        elif _SERIAL.fullmatch(text):
            day = date(1899, 12, 30) + timedelta(int(text))
            y, mo, d = day.year, day.month, day.day
        else:
            raise ValueError(text)
    if not 1950 <= y <= 2100:
        raise ValueError(text)
    return date(y, mo, d)


def _plain(name):
    s = unicodedata.normalize("NFKD", name)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def guess_borneur(fields):
    """Position de la colonne du borneur, ou -1."""
    names = [_plain(f) for f in fields]
    return next((i for word in ("borneur", "affecte") for i, n in enumerate(names)
                 if word in n and "date" not in n), -1)


def guess_date(fields):
    """Position de la colonne de la date de bornage, ou -1. Une date de naissance ou de sortie ne convient pas."""
    names = [_plain(f) for f in fields]
    dates = [i for i, n in enumerate(names) if "date" in n and "naiss" not in n and "sortie" not in n]
    return next((i for i in dates if "born" in names[i]), dates[0] if dates else -1)


def _read(table, id_idx, borneur_idx, date_idx, res):
    """{numéro: (borneur, date)} des lignes sûres ; les autres sont notées dans `res`."""
    groups, out = OrderedDict(), {}
    for row in table.rows:
        key = norm_id(row[id_idx])
        if key:
            groups.setdefault(key, []).append(row)
    for key, rows in groups.items():
        names, _n = unique_values(r[borneur_idx] for r in rows)
        texts, _n = unique_values(r[date_idx] for r in rows)
        days, bad = set(), None
        for text in texts:
            try:
                days.add(parse_day(text))
            except (ValueError, OverflowError):
                bad = text
        if bad is not None:
            res.bad_dates.append((key, bad))
        elif len(names) > 1 or len(days) > 1:
            res.conflicts.append(key)
        elif not names and not days:
            res.empty.append(key)
        else:
            out[key] = (names[0] if names else "", days.pop().strftime(DATE_FMT) if days else "")
    if not groups:
        raise LayerError("Aucun numéro de parcelle dans la colonne titref choisie.")
    return groups, out


# ------------------------------------------------------------------ mise à jour
def update(layer, table, id_idx, borneur_idx, date_idx):
    """Écrit borneur et date dans les parcelles positives et négatives de même titref.

    L'Excel fait foi, mais une case vide n'efface rien. Une ligne douteuse (date illisible, valeurs
    contradictoires) ne modifie pas la parcelle."""
    _check(layer)
    if min(borneur_idx, date_idx) < 0:
        raise LayerError("Choisissez la colonne du borneur et celle de la date de bornage.")
    if len({id_idx, borneur_idx, date_idx}) < 3:
        raise LayerError("Choisissez trois colonnes différentes : titref, borneur et date de bornage.")
    res = Result()
    groups, wanted = _read(table, id_idx, borneur_idx, date_idx, res)

    titref, statut, borneur, day = (getter(layer, n) for n in (F_TITREF, F_STATUT, F_AFFECTEE, F_PV))
    seen, changes, shares = set(), {}, defaultdict(Counter)
    for f in track(layer.getFeatures(), "Recherche des parcelles", layer.featureCount()):
        key = norm_id(titref(f))
        seen.add(key)
        state = statut(f) or DEFAULT_STATUT
        if key in groups and state not in CONCERNED:
            res.skipped.setdefault(state, []).append(key)
            continue
        if key not in wanted:
            continue
        res.by_statut[state] += 1
        old = (borneur(f), day(f))
        new = tuple(n or o for n, o in zip(wanted[key], old))
        shares[new[0] or "Sans borneur"][state] += 1
        if new == old:
            res.same += 1
            continue
        changes[f.id()] = new
        res.replaced += any(o and o != n for o, n in zip(old, new))
    if not seen & set(groups):
        raise LayerError("Aucun numéro de l'Excel n'existe dans Parcelles. Vérifiez la colonne titref.")

    res.missing = [key for key in groups if key not in seen]
    # Une parcelle non concernée n'est annoncée qu'une fois, même si sa ligne est douteuse.
    skipped = {key for keys in res.skipped.values() for key in keys}
    res.bad_dates = [(key, text) for key, text in res.bad_dates if key not in skipped]
    res.conflicts = [key for key in res.conflicts if key not in skipped]
    res.empty = [key for key in res.empty if key not in skipped]
    res.shares = sorted(shares.items())
    res.updated = len(changes)
    if changes:
        path = layer_file(layer)
        if res.replaced and path:
            res.backup = monthly.backup(path)
        idx = _ensure_fields(layer, [F_AFFECTEE, F_PV])
        _write(layer, {fid: {i: v for i, v in zip(idx, row) if v} for fid, row in changes.items()})
        setup_form(layer)
        persist_style(layer)
    return res
