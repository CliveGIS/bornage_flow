# -*- coding: utf-8 -*-
"""Menu « Aide » : guide d'utilisation hors ligne et dossier d'exemple (données fictives)."""
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUIDE = os.path.join(ROOT, "aide", "guide.html")
EXAMPLE = os.path.join(ROOT, "exemple")


def copy_example(folder):
    """Copie l'exemple dans un nouveau sous-dossier (jamais d'écrasement). Retourne le DAT du premier mois."""
    target, i = os.path.join(folder, "BornageFlow_exemple"), 2
    while os.path.exists(target):
        target, i = os.path.join(folder, f"BornageFlow_exemple_{i}"), i + 1
    shutil.copytree(EXAMPLE, target)
    return os.path.join(target, "mois_1", "SZ1.dat")
