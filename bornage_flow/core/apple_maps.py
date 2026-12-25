# -*- coding: utf-8 -*-
"""Bouton « Voir dans Apple Maps » des formulaires (QGIS et QField).

Il ouvre un lien public documenté par Apple (https://developer.apple.com/documentation/mapkit/unified-map-urls) :
aucune image n'est copiée ni stockée. Les coordonnées sont converties en WGS 84.
La page /search pose une épingle sur les coordonnées et garde le zoom demandé ; /place ignore tout réglage de zoom
et /frame n'a pas d'épingle.

Contraintes du code QML :
  * QField jusqu'à 4.1 remplace le texte expression.evaluate("…") par son résultat, les versions suivantes et QGIS
    exécutent vraiment l'appel. Une expression littérale, sans guillemet double ni antislash, convient aux deux ;
  * seul QtQuick est importé, pour fonctionner en Qt5 et Qt6.
"""
from qgis.core import QgsAttributeEditorQmlElement, QgsWkbTypes

BUTTON_NAME = "Apple Maps"
SPAN = "0.0008"     # étendue en degrés : zoom maximal d'Apple

_QML = """import QtQuick 2.12

Rectangle {
  id: appleMapsButton
  width: parent && parent.width > 0 ? Math.min(parent.width, 420) : 320
  height: 46
  radius: 6
  color: appleMapsArea.pressed ? "#0D9488" : "#0F766E"

  Text {
    anchors.centerIn: parent
    text: "Voir dans Apple Maps"
    color: "#FFFFFF"
    font.pixelSize: 16
    font.bold: true
  }

  MouseArea {
    id: appleMapsArea
    anchors.fill: parent
    onClicked: {
      var url = expression.evaluate("@EXPR@");
      if (url) {
        Qt.openUrlExternally(url);
      }
    }
  }
}
"""


def url_expression(authid, is_line=False):
    """Expression QGIS -> lien Apple Maps (latitude,longitude WGS 84), NULL si l'objet n'a pas de géométrie."""
    # surface : point toujours à l'intérieur ; ligne : son milieu
    point = "line_interpolate_point($geometry, length($geometry) / 2)" if is_line else "point_on_surface($geometry)"
    return (f"with_variable('p', transform({point}, '{authid}', 'EPSG:4326'), "
            "with_variable('c', to_string(round(y(@p), 7)) || ',' || to_string(round(x(@p), 7)), "
            f"'https://maps.apple.com/search?query=' || @c || '&center=' || @c || '&span={SPAN},{SPAN}&map=hybrid'))")


def button_element(layer, parent):
    """Élément de formulaire, ou None si le système de coordonnées de la couche est inconnu."""
    authid = layer.crs().authid()
    if not authid:
        return None
    is_line = "Line" in QgsWkbTypes.displayString(layer.wkbType())
    el = QgsAttributeEditorQmlElement(BUTTON_NAME, parent)
    el.setQmlCode(_QML.replace("@EXPR@", url_expression(authid, is_line)))
    el.setShowLabel(False)
    return el
