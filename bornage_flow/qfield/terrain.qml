// BornageFlow : recherche d'une parcelle et rapport du jour dans QField (fichier généré à l'étape 8, ne pas modifier)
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
  property date day: new Date()
  property var report: ({ "groups": [], "total": 0, "hours": "", "todo": -1 })

  Component.onCompleted: {
    iface.addItemToPluginsToolbar(searchButton);
    iface.addItemToPluginsToolbar(reportButton);
  }

  // ---------------------------------------------------------------- éléments communs
  component ToolButton: Rectangle {
    id: tool
    property alias text: toolText.text
    property alias fontSize: toolText.font.pixelSize
    signal clicked
    width: Theme.toolButtonSize
    height: Theme.toolButtonSize
    radius: width / 2
    color: toolArea.pressed ? Theme.mainColor : Theme.toolButtonBackgroundColor

    Text {
      id: toolText
      anchors.centerIn: parent
      color: Theme.toolButtonColor
      font.pixelSize: 18
      font.bold: true
    }
    MouseArea {
      id: toolArea
      anchors.fill: parent
      onClicked: tool.clicked()
    }
  }

  component GreenButton: Rectangle {
    id: green
    property alias text: greenText.text
    signal clicked
    height: 40
    radius: 6
    color: Theme.mainColor
    opacity: greenArea.pressed ? 0.7 : 1

    Text {
      id: greenText
      anchors.centerIn: parent
      color: plugin.onMainColor
      font.pixelSize: 15
      font.bold: true
    }
    MouseArea {
      id: greenArea
      anchors.fill: parent
      onClicked: green.clicked()
    }
  }

  component PlainText: Text {
    color: Theme.mainTextColor
    font.pixelSize: 16
    horizontalAlignment: Text.AlignLeft
    textFormat: Text.PlainText
  }

  component Sheet: Popup {
    parent: plugin.win.contentItem
    x: (parent.width - width) / 2
    y: 72 + (plugin.win.sceneTopMargin || 0)
    width: Math.min(parent.width - 24, 420)
    padding: 12
    modal: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle {
      color: Theme.mainBackgroundColor
      border.color: Theme.controlBorderColor
      border.width: 1
      radius: 10
    }
  }

  // ---------------------------------------------------------------- données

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

  // Appelle action(entité) pour chaque parcelle qui répond à l'expression, `limit` au plus
  function forEachFeature(layer, expression, limit, action) {
    const iterator = LayerUtils.createFeatureIteratorFromExpression(layer, expression);
    for (let n = 0; n < limit && iterator.hasNext(); n++) {
      action(iterator.next());
    }
    iterator.close();
  }

  // 45 avant 203, 203 avant 2032
  function compareNumbers(a, b) {
    return a.number.length - b.number.length || (a.number < b.number ? -1 : a.number > b.number ? 1 : 0);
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
    const found = [];
    forEachFeature(layer, "\"" + config.field + "\" ILIKE '" + safe + "%'", 500, feature => found.push({
          "feature": feature,
          "number": textOf(feature.attribute(config.field)),
          "owner": config.ownerFields.map(name => textOf(feature.attribute(name))).filter(text => text !== "").join(" ")
        }));
    found.sort(compareNumbers);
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

  // Statuts saisis ce jour-là, lus dans l'historique « 2026-12-25 10:15:02 Positif | 2026-11-30 16:40:55 Retour »
  function buildReport() {
    const layer = parcelles();
    const key = Qt.formatDate(day, "yyyy-MM-dd");
    const groups = config.statuses.map(status => ({ "value": status.value, "label": status.label, "color": status.color, "items": [] }));
    const times = [];
    let todo = 0;
    if (layer) {
      forEachFeature(layer, "\"" + config.dateField + "\" LIKE '%" + key + "%'", Infinity, feature => {
          // Le plus récent est en premier : un seul résultat par parcelle, le dernier de la journée
          const entry = textOf(feature.attribute(config.dateField)).split("|").map(text => text.trim()).find(text => text.startsWith(key));
          const status = entry ? entry.substring(20) : config.defaultStatus;
          if (status === config.defaultStatus) {
            return;
          }
          let group = groups.find(candidate => candidate.value === status);
          if (!group) {
            group = { "value": status, "label": status, "color": "", "items": [] };
            groups.push(group);
          }
          times.push(entry.substring(11, 16));
          group.items.push({ "number": textOf(feature.attribute(config.field)), "note": textOf(feature.attribute(config.noteField)) });
        });
      if (config.legibleField !== "") {
        const status = "coalesce(\"" + config.statusField + "\", '" + config.defaultStatus + "')";
        forEachFeature(layer, "\"" + config.legibleField + "\" = 'OUI' AND " + status + " = '" + config.defaultStatus + "'", Infinity, () => todo++);
      }
    }
    groups.forEach(group => group.items.sort(compareNumbers));
    times.sort();
    report = {
      "groups": groups,
      "total": times.length,
      "hours": times.length > 0 ? times[0] + " → " + times[times.length - 1] : "",
      "todo": config.legibleField !== "" ? todo : -1
    };
  }

  function reportText() {
    const lines = ["Rapport du " + Qt.formatDate(day, "dd/MM/yyyy") + " : " + config.project, "",
      report.total + " affaire(s) traitée(s)" + (report.hours !== "" ? " (" + report.hours + ")" : "")];
    report.groups.forEach(group => lines.push(group.label + " : " + group.items.length));
    if (report.todo >= 0) {
      lines.push("Reste à faire : " + report.todo);
    }
    report.groups.filter(group => group.items.length > 0).forEach(group => {
        lines.push("", group.label + " :");
        const noted = group.items.filter(item => item.note !== "");
        const plain = group.items.filter(item => item.note === "").map(item => item.number);
        if (plain.length > 0) {
          lines.push(plain.join(", "));
        }
        noted.forEach(item => lines.push(item.number + " : " + item.note));
      });
    return lines.join("\n");
  }

  function moveDay(offset) {
    const moved = new Date(day);
    moved.setDate(moved.getDate() + offset);
    if (moved <= new Date()) {
      day = moved;
      buildReport();
    }
  }

  // ---------------------------------------------------------------- recherche « N° »
  Timer {
    id: typing
    interval: 150
    onTriggered: plugin.search()
  }

  ToolButton {
    id: searchButton
    objectName: "bornageFlowSearchButton"
    text: "N°"
    onClicked: popup.open()
  }

  Sheet {
    id: popup
    objectName: "bornageFlowSearchPopup"

    onOpened: {
      searchField.selectAll();
      searchField.forceActiveFocus();
      Qt.inputMethod.show();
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

            PlainText {
              width: parent.width
              text: row.modelData.number
              font.pixelSize: 18
              font.bold: true
              elide: Text.ElideRight
            }
            PlainText {
              width: parent.width
              visible: text !== ""
              text: row.modelData.owner
              opacity: 0.7
              font.pixelSize: 14
              elide: Text.ElideRight
            }
          }

          MouseArea {
            id: rowArea
            anchors.fill: parent
            onClicked: plugin.show(row.modelData, false)
          }

          GreenButton {
            id: formButton
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: 64
            text: "Fiche"
            onClicked: plugin.show(row.modelData, true)
          }
        }
      }

      PlainText {
        width: parent.width
        visible: text !== ""
        text: plugin.message
        opacity: 0.7
        font.pixelSize: 14
        leftPadding: 14
        wrapMode: Text.WordWrap
      }
    }
  }

  // ---------------------------------------------------------------- rapport du jour
  ToolButton {
    id: reportButton
    objectName: "bornageFlowReportButton"
    text: "Jour"
    fontSize: 14
    onClicked: {
      plugin.day = new Date();
      plugin.buildReport();
      reportSheet.open();
    }
  }

  component DayArrow: PlainText {
    id: arrow
    signal clicked
    width: 44
    height: 44
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
    font.pixelSize: 26
    opacity: enabled ? 1 : 0.25
    MouseArea {
      anchors.fill: parent
      onClicked: arrow.clicked()
    }
  }

  Sheet {
    id: reportSheet
    objectName: "bornageFlowReportSheet"
    readonly property bool isToday: Qt.formatDate(plugin.day, "yyyyMMdd") === Qt.formatDate(new Date(), "yyyyMMdd")

    contentItem: Column {
      spacing: 6

      Row {
        width: parent.width
        DayArrow {
          objectName: "bornageFlowPreviousDay"
          text: "‹"
          onClicked: plugin.moveDay(-1)
        }
        PlainText {
          width: parent.width - 88
          height: 44
          text: (reportSheet.isToday ? "Aujourd'hui, " : "") + Qt.formatDate(plugin.day, "dd/MM/yyyy")
          horizontalAlignment: Text.AlignHCenter
          verticalAlignment: Text.AlignVCenter
          font.bold: true
        }
        DayArrow {
          objectName: "bornageFlowNextDay"
          text: "›"
          enabled: !reportSheet.isToday
          onClicked: plugin.moveDay(1)
        }
      }

      PlainText {
        objectName: "bornageFlowReportTotal"
        width: parent.width
        text: plugin.report.total === 0 ? "Aucune affaire ce jour" : plugin.report.total + (plugin.report.total > 1 ? " affaires" : " affaire")
        horizontalAlignment: Text.AlignHCenter
        font.pixelSize: plugin.report.total === 0 ? 18 : 28
        font.bold: true
      }
      PlainText {
        width: parent.width
        visible: text !== ""
        text: plugin.report.hours
        horizontalAlignment: Text.AlignHCenter
        opacity: 0.7
        font.pixelSize: 14
      }

      Repeater {
        model: plugin.report.total > 0 ? plugin.report.groups : []

        Item {
          id: statusRow
          required property var modelData
          width: parent ? parent.width : 0
          height: 38

          Rectangle {
            id: dot
            anchors.left: parent.left
            anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            width: 14
            height: 14
            radius: 7
            color: statusRow.modelData.color || Theme.secondaryTextColor
          }
          PlainText {
            anchors.left: dot.right
            anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            text: statusRow.modelData.label
          }
          PlainText {
            anchors.right: parent.right
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            text: statusRow.modelData.items.length
            font.pixelSize: 18
            font.bold: true
          }
        }
      }

      PlainText {
        width: parent.width
        visible: plugin.report.todo >= 0
        text: "Reste à faire : " + plugin.report.todo
        leftPadding: 14
        opacity: 0.7
        height: 34
        verticalAlignment: Text.AlignVCenter
      }

      GreenButton {
        objectName: "bornageFlowCopyReport"
        width: parent.width
        height: 44
        visible: plugin.report.total > 0
        text: "Copier le rapport"
        onClicked: {
          platformUtilities.copyTextToClipboard(plugin.reportText());
          reportSheet.close();
          plugin.win.displayToast("Rapport copié : collez-le dans votre message");
        }
      }
    }
  }
}
