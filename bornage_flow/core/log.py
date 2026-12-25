# -*- coding: utf-8 -*-
"""Journalisation des erreurs volontairement non bloquantes (esthétique, style, métadonnées)."""
import logging

_log = logging.getLogger("BornageFlow")


def log_ignored(context=""):
    """À appeler dans un `except` dont l'échec ne doit pas interrompre le workflow."""
    _log.debug("Erreur non bloquante ignorée %s", context, exc_info=True)
