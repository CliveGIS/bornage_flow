// BornageFlow : recherche d'une parcelle, bilan du jour et du mois dans QField (fichier généré à l'étape 8, ne pas modifier)
import QtQuick
import QtQuick.Controls

import org.qfield
import Theme

Item {
  id: plugin

  readonly property var config: (@CONFIG@)
  readonly property var win: iface.mainWindow()
  readonly property int maxRows: 6
  readonly property string exportName: config.project + ", export du " + config.exported
  readonly property color onMainColor: "#1A1A1A"      // lisible sur le vert de QField, en clair comme en sombre
  property var matches: []
  property string message: ""
  readonly property var monthNames: ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre"]
  property date day: new Date()       // jour affiché, ou un jour du mois affiché
  property bool monthly: false        // bilan du mois au lieu du jour
  property var report: ({ "groups": [], "total": 0, "detail": "", "todo": -1, "days": [], "most": 0 })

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

  // Touche du pavé numérique : un chiffre, "C" (tout effacer) ou "←" (effacer un chiffre)
  function typeKey(key) {
    const old = searchField.selectedText !== "" ? "" : searchField.text;       // sélectionné : la saisie remplace
    searchField.text = key === "C" ? "" : key === "←" ? old.slice(0, -1) : old + key;
    typing.restart();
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

  function newGroups() {
    return config.statuses.map(status => ({ "value": status.value, "label": status.label, "color": status.color, "items": [] }));
  }

  function addTo(groups, status, item) {
    let group = groups.find(candidate => candidate.value === status);
    if (!group) {
      group = { "value": status, "label": status, "color": "", "items": [] };
      groups.push(group);
    }
    group.items.push(item);
  }

  function countAll(groups) {
    return groups.reduce((sum, group) => sum + group.items.length, 0);
  }

  // Statuts saisis dans la période, lus dans l'historique « 2026-12-25 10:15:02 Positif | 2026-11-30 16:40:55 Retour »
  function buildReport() {
    const layer = parcelles();
    const key = Qt.formatDate(day, monthly ? "yyyy-MM" : "yyyy-MM-dd");
    const groups = newGroups();
    const days = [];
    const times = [];
    let todo = 0;
    if (monthly) {
      const length = new Date(day.getFullYear(), day.getMonth() + 1, 0).getDate();
      for (let n = 1; n <= length; n++) {
        days.push({ "number": n, "groups": newGroups(), "total": 0 });
      }
    }
    if (layer) {
      forEachFeature(layer, "\"" + config.dateField + "\" LIKE '%" + key + "%'", Infinity, feature => {
          // Le plus récent est en premier : un seul résultat par parcelle, le dernier de la période
          const entries = textOf(feature.attribute(config.dateField)).split("|").map(text => text.trim()).filter(text => text.startsWith(key));
          const item = { "number": textOf(feature.attribute(config.field)), "note": textOf(feature.attribute(config.noteField)) };
          const seen = {};
          entries.forEach((entry, position) => {
              const status = entry.substring(20);
              const date = entry.substring(0, 10);
              if (status !== config.defaultStatus) {
                if (position === 0) {
                  times.push(entry.substring(11, 16));
                  addTo(groups, status, item);
                }
                if (monthly && !seen[date]) {
                  addTo(days[Number(date.substring(8)) - 1].groups, status, item);
                }
              }
              seen[date] = true;
            });
        });
      if (config.legibleField !== "") {
        const status = "coalesce(\"" + config.statusField + "\", '" + config.defaultStatus + "')";
        forEachFeature(layer, "\"" + config.legibleField + "\" = 'OUI' AND " + status + " = '" + config.defaultStatus + "'", Infinity, () => todo++);
      }
    }
    groups.forEach(group => group.items.sort(compareNumbers));
    days.forEach(item => item.total = countAll(item.groups));
    times.sort();
    const total = times.length;
    const worked = days.filter(item => item.total > 0).length;
    report = {
      "groups": groups,
      "total": total,
      "detail": total === 0 ? "" : monthly ? worked + (worked > 1 ? " jours" : " jour") + " de terrain, " + Math.round(total / worked) + " par jour en moyenne" : times[0] + " → " + times[total - 1],
      "todo": config.legibleField !== "" ? todo : -1,
      "days": days,
      "most": Math.max(0, ...days.map(item => item.total))
    };
  }

  function periodName() {
    return monthly ? monthNames[day.getMonth()] + " " + day.getFullYear() : Qt.formatDate(day, "dd/MM/yyyy");
  }

  function reportText() {
    const lines = [(monthly ? "Bilan du mois, " : "Rapport du ") + periodName() + " : " + config.project, "",
      report.total + " affaire(s) traitée(s)" + (report.detail !== "" ? " (" + report.detail + ")" : "")];
    report.groups.forEach(group => lines.push(group.label + " : " + group.items.length));
    if (report.todo >= 0) {
      lines.push("Reste à faire : " + report.todo);
    }
    if (monthly) {
      lines.push("", "Par jour :");
      report.days.filter(item => item.total > 0).forEach(item => {
          const parts = item.groups.filter(group => group.items.length > 0).map(group => group.label + " " + group.items.length);
          lines.push(String(item.number).padStart(2, "0") + Qt.formatDate(day, "/MM") + " : " + item.total + " (" + parts.join(", ") + ")");
        });
      return lines.join("\n");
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

  function showReport(date, month) {
    const now = new Date();
    day = date > now ? now : date;
    monthly = month;
    buildReport();
  }

  // Un mois s'ouvre sur son dernier jour : revenir à « Jour » reste dans le même mois
  function move(offset) {
    showReport(monthly ? new Date(day.getFullYear(), day.getMonth() + offset + 1, 0) : new Date(day.getFullYear(), day.getMonth(), day.getDate() + offset), monthly);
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

  component Key: Rectangle {
    id: key
    property alias text: keyText.text
    property bool down: false
    radius: 8
    color: down ? Theme.mainColor : Theme.controlBackgroundColor
    border.color: Theme.controlBorderColor
    border.width: 1

    PlainText {
      id: keyText
      anchors.centerIn: parent
      color: key.down ? plugin.onMainColor : Theme.mainTextColor
      font.pixelSize: 24
    }
    // Réagit dès l'appui, même si le doigt précédent n'est pas encore levé
    MultiPointTouchArea {
      anchors.fill: parent
      maximumTouchPoints: 1
      onPressed: {
        key.down = true;
        plugin.typeKey(key.text);
      }
      onReleased: key.down = false
      onCanceled: key.down = false
    }
  }

  // Occupe l'écran : la recherche en haut, le pavé numérique en bas (à droite si le téléphone est couché).
  // Le pavé est dessiné ici : le clavier du téléphone n'affiche pas toujours les chiffres seuls.
  Sheet {
    id: popup
    objectName: "bornageFlowSearchPopup"
    property bool digits: true          // pavé numérique ; false : clavier du téléphone, pour un titref avec une lettre
    readonly property bool sideBySide: digits && parent.width > parent.height
    width: Math.min(parent.width - 24, sideBySide ? 760 : 420)
    height: parent.height - y - 12 - (plugin.win.sceneBottomMargin ?? 24)
    padding: 0
    focus: true
    background: Item {}

    onOpened: startTyping(true)

    function startTyping(withDigits) {
      digits = withDigits;
      searchField.selectAll();
      if (digits) {
        Qt.inputMethod.hide();
        searchArea.forceActiveFocus();
      } else {
        searchField.forceActiveFocus();
        Qt.inputMethod.show();
      }
    }

    contentItem: Item {
      id: searchArea

      // Clavier physique (tablette, ordinateur)
      Keys.enabled: popup.digits
      Keys.onPressed: event => {
        if (/^[0-9]$/.test(event.text)) {
          plugin.typeKey(event.text);
        } else if (event.key === Qt.Key_Backspace) {
          plugin.typeKey("←");
        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
          plugin.accept();
        } else {
          return;
        }
        event.accepted = true;
      }

      MouseArea {
        anchors.fill: parent
        onClicked: popup.close()
      }

      Rectangle {
        id: keypad
        objectName: "bornageFlowKeypad"
        readonly property int keyHeight: Math.min(54, (parent.height - 42) / 4)
        visible: popup.digits
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        width: popup.sideBySide ? Math.min(300, parent.width / 2 - 6) : parent.width
        height: 4 * keyHeight + 42
        radius: 10
        color: Theme.mainBackgroundColor
        border.color: Theme.controlBorderColor
        border.width: 1

        MouseArea {
          anchors.fill: parent
        }
        Grid {
          id: keys
          anchors.fill: parent
          anchors.margins: 12
          columns: 3
          spacing: 6
          Repeater {
            model: ["1", "2", "3", "4", "5", "6", "7", "8", "9", "C", "0", "←"]

            Key {
              required property string modelData
              objectName: "bornageFlowKey" + modelData
              text: modelData
              width: (keys.width - 12) / 3
              height: keypad.keyHeight
            }
          }
        }
      }

      Rectangle {
        width: popup.sideBySide ? parent.width - keypad.width - 12 : parent.width
        height: Math.min(searchColumn.implicitHeight + 24, parent.height - (popup.digits && !popup.sideBySide ? keypad.height + 12 : 0))
        radius: 10
        color: Theme.mainBackgroundColor
        border.color: Theme.controlBorderColor
        border.width: 1

        MouseArea {
          anchors.fill: parent
        }
        Flickable {
          anchors.fill: parent
          anchors.margins: 12
          contentHeight: searchColumn.implicitHeight
          interactive: contentHeight > height
          clip: true

          Column {
            id: searchColumn
            width: parent.width
            spacing: 8

            TextField {
              id: searchField
              objectName: "bornageFlowSearchField"
              readonly property bool active: activeFocus || popup.digits
              width: parent.width
              height: 52
              leftPadding: 14
              rightPadding: 14
              color: Theme.mainTextColor
              selectionColor: Theme.mainColor
              selectedTextColor: plugin.onMainColor
              font.pixelSize: 20
              verticalAlignment: TextInput.AlignVCenter
              inputMethodHints: Qt.ImhNoPredictiveText
              enabled: !popup.digits            // pavé intégré : le clavier du téléphone ne s'ouvre jamais
              persistentSelection: true
              background: Rectangle {
                color: Theme.controlBackgroundColor
                radius: 6
                border.width: searchField.active ? 2 : 1
                border.color: searchField.active ? Theme.mainColor : Theme.controlBorderColor
              }
              onTextEdited: typing.restart()
              onAccepted: plugin.accept()

              Rectangle {
                visible: popup.digits && searchField.selectedText === ""
                x: searchField.leftPadding + searchField.contentWidth + 1
                anchors.verticalCenter: parent.verticalCenter
                width: 2
                height: 26
                color: Theme.mainColor
              }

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

            PlainText {
              objectName: "bornageFlowKeyboard"
              visible: !plugin.config.digits
              width: parent.width
              height: 32
              leftPadding: 14
              verticalAlignment: Text.AlignVCenter
              text: popup.digits ? "Numéro avec une lettre ? Ouvrir le clavier" : "Revenir au pavé numérique"
              font.pixelSize: 14
              font.underline: true

              MouseArea {
                anchors.fill: parent
                onClicked: popup.startTyping(!popup.digits)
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
              text: searchField.text === "" ? plugin.exportName : plugin.message
              opacity: 0.7
              font.pixelSize: 14
              leftPadding: 14
              wrapMode: Text.WordWrap
            }
          }
        }
      }
    }
  }

  // ---------------------------------------------------------------- bilan du jour et du mois
  ToolButton {
    id: reportButton
    objectName: "bornageFlowReportButton"
    text: "Bilan"
    fontSize: 13
    onClicked: {
      plugin.showReport(new Date(), false);
      reportSheet.open();
    }
  }

  component Choice: Rectangle {
    id: choice
    property alias text: choiceText.text
    property bool selected: false
    signal clicked
    height: 36
    radius: 6
    color: selected ? Theme.mainColor : "transparent"

    PlainText {
      id: choiceText
      anchors.centerIn: parent
      color: choice.selected ? plugin.onMainColor : Theme.mainTextColor
      font.pixelSize: 15
      font.bold: choice.selected
    }
    MouseArea {
      anchors.fill: parent
      onClicked: choice.clicked()
    }
  }

  component PeriodArrow: PlainText {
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
    readonly property string format: plugin.monthly ? "yyyyMM" : "yyyyMMdd"
    readonly property bool isCurrent: Qt.formatDate(plugin.day, format) === Qt.formatDate(new Date(), format)

    height: Math.min(implicitHeight, parent.height - y - 12)       // téléphone couché : le contenu défile

    contentItem: Flickable {
      implicitHeight: reportColumn.implicitHeight
      contentHeight: reportColumn.implicitHeight
      interactive: contentHeight > height
      clip: true

      Column {
        id: reportColumn
        width: parent.width
        spacing: 6

        Rectangle {
          width: parent.width
          height: 42
          radius: 8
          color: Theme.controlBackgroundColor
          border.color: Theme.controlBorderColor
          border.width: 1

          Row {
            anchors.fill: parent
            anchors.margins: 3
            Choice {
              objectName: "bornageFlowDay"
              width: parent.width / 2
              text: "Jour"
              selected: !plugin.monthly
              onClicked: plugin.showReport(plugin.day, false)
            }
            Choice {
              objectName: "bornageFlowMonth"
              width: parent.width / 2
              text: "Mois"
              selected: plugin.monthly
              onClicked: plugin.showReport(plugin.day, true)
            }
          }
        }

        Row {
          width: parent.width
          PeriodArrow {
            objectName: "bornageFlowPrevious"
            text: "‹"
            onClicked: plugin.move(-1)
          }
          PlainText {
            width: parent.width - 88
            height: 44
            objectName: "bornageFlowPeriod"
            text: (reportSheet.isCurrent && !plugin.monthly ? "Aujourd'hui, " : "") + plugin.periodName()
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            font.bold: true
          }
          PeriodArrow {
            objectName: "bornageFlowNext"
            text: "›"
            enabled: !reportSheet.isCurrent
            onClicked: plugin.move(1)
          }
        }

        PlainText {
          objectName: "bornageFlowReportTotal"
          width: parent.width
          text: plugin.report.total === 0 ? (plugin.monthly ? "Aucune affaire ce mois" : "Aucune affaire ce jour") : plugin.report.total + (plugin.report.total > 1 ? " affaires" : " affaire")
          horizontalAlignment: Text.AlignHCenter
          font.pixelSize: plugin.report.total === 0 ? 18 : 28
          font.bold: true
        }
        PlainText {
          width: parent.width
          visible: text !== ""
          text: plugin.report.detail
          horizontalAlignment: Text.AlignHCenter
          opacity: 0.7
          font.pixelSize: 14
        }

        // Une barre par jour du mois ; toucher une barre ouvre ce jour
        Item {
          id: chart
          objectName: "bornageFlowChart"
          readonly property real step: (width - 28) / Math.max(1, plugin.report.days.length)
          readonly property int barsHeight: 84
          visible: plugin.monthly && plugin.report.total > 0
          width: parent.width
          height: barsHeight + 44

          PlainText {
            x: 14
            text: "Affaires par jour, " + plugin.report.most + " au maximum"
            opacity: 0.7
            font.pixelSize: 12
          }
          Repeater {
            model: chart.visible ? plugin.report.days : []

            Item {
              id: bar
              required property var modelData
              x: 14 + (modelData.number - 1) * chart.step
              y: 20
              width: chart.step
              height: chart.barsHeight + 24

              Column {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: baseline.top
                Repeater {
                  model: bar.modelData.groups

                  Rectangle {
                    required property var modelData
                    width: Math.max(3, chart.step - 3)
                    height: modelData.items.length * chart.barsHeight / plugin.report.most
                    color: modelData.color || Theme.secondaryTextColor
                  }
                }
              }
              Rectangle {
                id: baseline
                y: chart.barsHeight
                width: parent.width
                height: 1
                color: Theme.controlBorderColor
              }
              PlainText {
                anchors.top: baseline.bottom
                anchors.topMargin: 3
                anchors.horizontalCenter: parent.horizontalCenter
                visible: bar.modelData.number === 1 || bar.modelData.number % 5 === 0
                text: bar.modelData.number
                opacity: 0.7
                font.pixelSize: 12
              }
            }
          }
          MouseArea {
            anchors.fill: parent
            onClicked: mouse => {
              const touched = (mouse.x - 14) / chart.step + 0.5;
              const near = plugin.report.days.filter(item => item.total > 0).sort((a, b) => Math.abs(a.number - touched) - Math.abs(b.number - touched))[0];
              if (near && Math.abs(near.number - touched) <= 2) {
                plugin.showReport(new Date(plugin.day.getFullYear(), plugin.day.getMonth(), near.number), false);
              }
            }
          }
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
          text: plugin.monthly ? "Copier le bilan du mois" : "Copier le rapport"
          onClicked: {
            platformUtilities.copyTextToClipboard(plugin.reportText());
            reportSheet.close();
            plugin.win.displayToast((plugin.monthly ? "Bilan copié" : "Rapport copié") + " : collez-le dans votre message");
          }
        }

        PlainText {
          width: parent.width
          horizontalAlignment: Text.AlignHCenter
          text: plugin.exportName
          opacity: 0.6
          font.pixelSize: 12
          wrapMode: Text.WordWrap
        }
      }
    }
  }
}
