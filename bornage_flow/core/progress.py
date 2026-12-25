# -*- coding: utf-8 -*-
"""Avancement des traitements longs. Le métier annonce où il en est, la fenêtre l'affiche et garde QGIS réactif.

    for f in track(layer.getFeatures(), "Lecture des parcelles", layer.featureCount()):
    phase("Écriture du fichier")

Sans fenêtre à l'écoute (tests, script), ces fonctions ne font rien.
"""
import time
from contextlib import contextmanager

from qgis.core import QgsFeedback

INTERVAL = 0.05         # secondes entre deux annonces : assez pour être fluide, assez peu pour ne rien ralentir


class _State(object):
    listener = None
    label = ""
    last = 0.0


@contextmanager
def listening(listener):
    """`listener(texte, pourcentage ou None)` est appelé pendant le bloc `with`."""
    previous, _State.listener = _State.listener, listener
    _State.last = time.monotonic()
    try:
        yield
    finally:
        _State.listener = previous


def _tell(percent=None, force=False):
    now = time.monotonic()
    if _State.listener is not None and (force or now - _State.last >= INTERVAL):
        _State.listener(_State.label, percent)
        _State.last = time.monotonic()


def phase(label):
    """Nouvelle partie du traitement, de durée inconnue."""
    _State.label = label
    _tell(force=True)


def pulse(*_args):
    """Signe de vie pendant une opération sans pourcentage. Retourne 0 : utilisable comme rappel SQLite."""
    _tell()
    return 0


def track(items, label, total=0):
    """Parcourt `items` en annonçant le pourcentage."""
    phase(label)
    for i, item in enumerate(items):
        if _State.listener is not None and time.monotonic() - _State.last >= INTERVAL:
            _tell(min(100, int(100 * i / total)) if total > 0 else None)
        yield item


def chunks(items, label, size=1000):
    """Listes de `size` éléments : un gros envoi à QGIS bloquerait la fenêtre jusqu'à sa fin."""
    items = list(items)
    parts = [items[i:i + size] for i in range(0, len(items), size)]
    return track(parts, label, len(parts))


def feedback():
    """QgsFeedback branché sur l'avancement, pour les écritures faites par QGIS."""
    fb = QgsFeedback()
    fb.progressChanged.connect(lambda percent: _tell(int(percent)))
    return fb
