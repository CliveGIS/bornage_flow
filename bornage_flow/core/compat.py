# -*- coding: utf-8 -*-
"""Utilitaires de compatibilité QGIS 3.10 -> 4.x (Qt5 / Qt6, Python 3.6+)."""
from qgis.core import NULL, QgsEditFormConfig  # noqa: F401  (NULL est réexporté)
from qgis.PyQt.QtCore import QVariant

try:                                    # QGIS 3.x (PyQt5)
    STRING = QVariant.String
except AttributeError:                  # QGIS 4 (PyQt6)
    from qgis.PyQt.QtCore import QMetaType
    STRING = QMetaType.Type.QString


def enum(cls, scope, name):
    """Valeur d'énumération : style PyQt5 (Qt.Checked) ou PyQt6 (Qt.CheckState.Checked)."""
    try:
        return getattr(cls, name)
    except AttributeError:
        return getattr(getattr(cls, scope), name)


def tab_layout():
    """Formulaire « glisser-déposer » : ordre des champs libre, respecté par QGIS et QField."""
    return enum(QgsEditFormConfig, "EditorLayout", "TabLayout")
