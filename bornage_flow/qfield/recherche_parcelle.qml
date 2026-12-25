// BornageFlow : recherche directe d'une parcelle dans QField (fichier généré à l'étape 8, ne pas modifier)
import QtQuick
import QtQuick.Controls

import org.qfield
import Theme

Item {
  id: plugin

  readonly property var config: (@CONFIG@)
  readonly property var win: iface.mainWindow()
  readonly property int maxRows: 6
  readonly property color onMainColor: "#1A1A1A"      // lisible sur le vert de QField, en clair comme en sombre
  property var matches: []
  property string message: ""

  Component.onCompleted: iface.addItemToPluginsToolbar(searchButton)

  function parcelles() {
    const byId = qgisProject.mapLayer(config.layerId);
    if (byId) {
      return byId;
    }
    const byName = qgisProject.mapLayersByName(config.layerName);
    return byName.length > 0 ? byName[0] : null;
  }

  function textOf(value) {
    return value === undefined || value === null ? "" : String(value).trim();
  }

  // Parcelles dont le numéro commence par le texte saisi ; le numéro exact est toujours en premier
  function search() {
    const typed = searchField.text.trim();
    const layer = parcelles();
    matches = [];
    message = "";
    if (!layer) {
      message = "Couche « " + config.layerName + " » introuvable.";
      return;
    }
    if (typed === "") {
      return;
    }
    const safe = typed.replace(/[%_\\]/g, "").replace(/'/g, "''");
    const iterator = LayerUtils.createFeatureIteratorFromExpression(layer, "\"" + config.field + "\" ILIKE '" + safe + "%'");
    const found = [];
    while (iterator.hasNext() && found.length < 500) {
      const feature = iterator.next();
      found.push({
          "feature": feature,
          "number": textOf(feature.attribute(config.field)),
          "owner": config.ownerFields.map(name => textOf(feature.attribute(name))).filter(text => text !== "").join(" ")
        });
    }
    iterator.close();
    found.sort((a, b) => a.number.length - b.number.length || (a.number < b.number ? -1 : a.number > b.number ? 1 : 0));
    matches = found.slice(0, maxRows);
    message = found.length === 0 ? "Aucune parcelle « " + typed + " »." : found.length > maxRows ? "Continuez à taper pour préciser." : "";
  }

  function show(match, openForm) {
    const layer = parcelles();
    if (!layer || !match) {
      return;
    }
    searchField.focus = false;
    popup.close();

    const mapSettings = iface.mapCanvas().mapSettings;
    mapSettings.setExtent(FeatureUtils.extent(mapSettings, layer, match.feature), true);

    const highlighter = iface.findItemByObjectName("geometryHighlighter");
    if (highlighter) {
      highlighter.geometryWrapper.qgsGeometry = match.feature.geometry;
      highlighter.geometryWrapper.crs = layer.crs;
    }

    const form = iface.findItemByObjectName("featureForm");
    if (openForm && form) {
      form.model.setFeatures(layer, "\"" + config.field + "\" = '" + match.number.replace(/'/g, "''") + "'");
      form.selection.focusedItem = 0;
      form.state = "FeatureForm";
    }
  }

  // Touche OK du clavier : ouvre directement s'il n'y a aucun doute sur la parcelle
  function accept() {
    typing.stop();
    search();
    if (matches.length > 0 && (matches.length === 1 || matches[0].number === searchField.text.trim())) {
      show(matches[0], false);
    }
  }

  Timer {
    id: typing
    interval: 150
    onTriggered: plugin.search()
  }

  Rectangle {
    id: searchButton
    objectName: "bornageFlowSearchButton"
    width: Theme.toolButtonSize
    height: Theme.toolButtonSize
    radius: width / 2
    color: buttonArea.pressed ? Theme.mainColor : Theme.toolButtonBackgroundColor

    Text {
      anchors.centerIn: parent
      text: "N°"
      color: Theme.toolButtonColor
      font.pixelSize: 18
      font.bold: true
    }

    MouseArea {
      id: buttonArea
      anchors.fill: parent
      onClicked: popup.open()
    }
  }

  Popup {
    id: popup
    objectName: "bornageFlowSearchPopup"
    parent: plugin.win.contentItem
    x: (parent.width - width) / 2
    y: 72 + (plugin.win.sceneTopMargin || 0)
    width: Math.min(parent.width - 24, 420)
    padding: 12
    modal: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    onOpened: {
      searchField.selectAll();
      searchField.forceActiveFocus();
      Qt.inputMethod.show();
    }

    background: Rectangle {
      color: Theme.mainBackgroundColor
      border.color: Theme.controlBorderColor
      border.width: 1
      radius: 10
    }

    contentItem: Column {
      spacing: 8

      TextField {
        id: searchField
        objectName: "bornageFlowSearchField"
        width: parent.width
        height: 52
        leftPadding: 14
        rightPadding: 14
        color: Theme.mainTextColor
        selectionColor: Theme.mainColor
        selectedTextColor: plugin.onMainColor
        font.pixelSize: 20
        verticalAlignment: TextInput.AlignVCenter
        inputMethodHints: plugin.config.digits ? Qt.ImhDigitsOnly : Qt.ImhNoPredictiveText
        background: Rectangle {
          color: Theme.controlBackgroundColor
          radius: 6
          border.width: searchField.activeFocus ? 2 : 1
          border.color: searchField.activeFocus ? Theme.mainColor : Theme.controlBorderColor
        }
        onTextEdited: typing.restart()
        onAccepted: plugin.accept()

        // Remplace placeholderText : le style Material de QField le fait remonter sur la bordure pendant la saisie
        Text {
          objectName: "bornageFlowSearchHint"
          anchors.left: parent.left
          anchors.leftMargin: searchField.leftPadding
          anchors.verticalCenter: parent.verticalCenter
          visible: searchField.text === "" && searchField.preeditText === ""
          text: "Numéro de parcelle"
          color: Theme.secondaryTextColor
          font.pixelSize: 18
        }
      }

      Repeater {
        model: plugin.matches

        Item {
          id: row
          required property var modelData
          required property int index
          objectName: "bornageFlowRow" + index
          width: parent ? parent.width : 0
          height: 52

          Rectangle {
            anchors.fill: parent
            radius: 6
            color: rowArea.pressed ? Theme.controlBorderColor : "transparent"
          }

          Column {
            anchors.left: parent.left
            anchors.leftMargin: 14
            anchors.right: formButton.left
            anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter

            Text {
              width: parent.width
              text: row.modelData.number
              color: Theme.mainTextColor
              font.pixelSize: 18
              font.bold: true
              elide: Text.ElideRight
              horizontalAlignment: Text.AlignLeft
              textFormat: Text.PlainText
            }
            Text {
              width: parent.width
              visible: text !== ""
              text: row.modelData.owner
              color: Theme.mainTextColor
              opacity: 0.7
              font.pixelSize: 14
              elide: Text.ElideRight
              horizontalAlignment: Text.AlignLeft
              textFormat: Text.PlainText
            }
          }

          MouseArea {
            id: rowArea
            anchors.fill: parent
            onClicked: plugin.show(row.modelData, false)
          }

          Rectangle {
            id: formButton
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: 64
            height: 40
            radius: 6
            color: Theme.mainColor
            opacity: formArea.pressed ? 0.7 : 1

            Text {
              anchors.centerIn: parent
              text: "Fiche"
              color: plugin.onMainColor
              font.pixelSize: 15
              font.bold: true
            }

            MouseArea {
              id: formArea
              anchors.fill: parent
              onClicked: plugin.show(row.modelData, true)
            }
          }
        }
      }

      Text {
        width: parent.width
        visible: text !== ""
        text: plugin.message
        color: Theme.mainTextColor
        opacity: 0.7
        font.pixelSize: 14
        leftPadding: 14
        wrapMode: Text.WordWrap
        textFormat: Text.PlainText
      }
    }
  }
}
