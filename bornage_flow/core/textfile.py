# -*- coding: utf-8 -*-
"""Lecture d'un fichier texte dont l'encodage est inconnu (DAT, CSV)."""


def read_text(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")        # accepte tous les octets
