import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The window: a line for every source, what is happening, and the buttons.
PanelKeyCatcher {
  id: panel

  property var host: null
  readonly property var strings: host ? host.strings : null
  readonly property var sources: host ? host.sources : []
  readonly property bool busy: !!host && host.busy
  readonly property color ink: Commons.Color.popups.text

  property int cursor: -1
  property string expanded: ""
  property bool sure: false
  property int now: 0

  implicitHeight: column.implicitHeight

  function reset() {
    cursor = -1
    expanded = ""
    sure = false
    now = Math.floor(Date.now() / 1000)
  }
  Component.onCompleted: reset()
  Timer {
    interval: 20000
    repeat: true
    running: !!panel.host && panel.host.opened
    onTriggered: panel.now = Math.floor(Date.now() / 1000)
  }
  Connections {
    target: panel.host
    function onInfoChanged() { panel.now = Math.floor(Date.now() / 1000) }
    function onActivityChanged() { if (panel.host.activity === "updating") panel.expanded = "" }
  }

  function number(value) { return Commons.I18n.formatNumber(value) }
  function nameOf(source) { return strings.t("source." + source.id, source.id) }
  function toggle(source) { if (source) expanded = expanded === source.id || source.items.length === 0 ? "" : source.id }
  function statusOf(source) {
    var status = source.status || ""
    // One that is done but still lists something has updates again.
    if (status && !(status === "done" && source.items.length > 0)) return strings.t("status." + status)
    if (source.items.length > 0) return strings.tn("updates", source.items.length).arg(number(source.items.length))
    // What is only a notice cannot vouch for everything.
    return strings.t(source.notice ? "noneKnown" : "upToDate")
  }
  readonly property string underway: {
    var one = sources.filter(function(source) { return source.status === "updating" })[0]
    return one ? nameOf(one) : ""
  }
  readonly property string checkedText: {
    if (!host) return ""
    if (host.activity === "checking") return strings.t("checking")
    if (host.activity === "updating") return strings.t("updating")
    if (!host.info.checked) return strings.t("never")
    var minutes = Math.floor(Math.max(0, now - host.info.checked) / 60)
    if (minutes < 1) return strings.t("justNow")
    if (minutes < 60) return strings.tn("minutes", minutes).arg(number(minutes))
    var hours = Math.floor(minutes / 60)
    if (hours < 24) return strings.tn("hours", hours).arg(number(hours))
    return strings.tn("days", Math.floor(hours / 24)).arg(number(Math.floor(hours / 24)))
  }

  onMoveRequested: function(dx, dy) {
    if (sources.length > 0 && dy !== 0) cursor = Math.max(0, Math.min(sources.length - 1, cursor + dy))
  }
  onActivateRequested: toggle(sources[cursor])
  onCloseRequested: host.close()
  onTextKey: function(text) {
    if (text === "u") host.update([])
    else if (text === "c") host.check()
    else if (text === "l") host.showLog()
  }

  component Label: Text {
    textFormat: Text.PlainText
    elide: Text.ElideRight
    color: panel.ink
    font.family: Style.font.family
    font.pixelSize: Style.font.body
  }

  Column {
    id: column
    width: parent.width
    spacing: Style.space(10)

    Item {
      width: parent.width
      height: title.implicitHeight

      Label {
        id: title
        text: panel.strings ? panel.strings.t("title") : ""
        font.pixelSize: Style.font.subtitle
        font.bold: true
      }
      Label {
        anchors.right: parent.right
        anchors.baseline: title.baseline
        text: panel.checkedText
        opacity: 0.5
        font.pixelSize: Style.font.caption
      }
    }

    // ---- restart

    Rectangle {
      visible: !panel.busy && !!panel.host && panel.host.restart.length > 0
      width: parent.width
      height: Math.max(why.implicitHeight, restartButton.height) + Style.space(16)
      radius: Style.cornerRadius
      color: Util.alpha(Commons.Color.warning, 0.12)

      Column {
        id: why
        anchors.left: parent.left
        anchors.leftMargin: Style.space(10)
        anchors.right: restartButton.left
        anchors.rightMargin: Style.space(8)
        anchors.verticalCenter: parent.verticalCenter

        Label {
          width: parent.width
          text: panel.strings.t("restart.title")
          color: Commons.Color.warning
        }
        Label {
          width: parent.width
          text: panel.host.restart.map(function(reason) { return panel.strings.t("restart." + reason, reason) }).join(", ")
          opacity: 0.6
          font.pixelSize: Style.font.caption
        }
      }
      Button {
        id: restartButton
        anchors.right: parent.right
        anchors.rightMargin: Style.space(8)
        anchors.verticalCenter: parent.verticalCenter
        text: panel.strings.t(panel.sure ? "restart.sure" : "restart.now")
        foreground: panel.sure ? Commons.Color.warning : panel.ink
        background: Style.normalFill
        verticalPadding: Style.space(5)
        onClicked: {
          if (panel.sure) panel.host.restartNow()
          else panel.sure = true
        }
      }
      Timer {
        interval: 4000
        running: panel.sure
        onTriggered: panel.sure = false
      }
    }

    // ---- sources

    Column {
      width: parent.width
      spacing: Style.space(2)

      Repeater {
        model: panel.sources.length

        Column {
          id: row
          required property int index
          readonly property var source: panel.sources[index] || ({ id: "", status: "", items: [] })
          readonly property bool open: panel.expanded === source.id
          readonly property bool waits: source.items.length > 0
          width: parent.width

          Rectangle {
            width: parent.width
            height: Style.space(32)
            radius: Style.cornerRadius
            color: panel.cursor === row.index || area.containsMouse || one.hot ? Style.hoverFill : "transparent"

            MouseArea {
              id: area
              anchors.fill: parent
              hoverEnabled: true
              cursorShape: row.waits ? Qt.PointingHandCursor : Qt.ArrowCursor
              onClicked: {
                panel.cursor = row.index
                panel.toggle(row.source)
              }
            }
            Label {
              anchors.left: parent.left
              anchors.leftMargin: Style.space(8)
              anchors.right: status.left
              anchors.rightMargin: Style.space(8)
              anchors.verticalCenter: parent.verticalCenter
              text: panel.nameOf(row.source)
            }
            Label {
              id: status
              anchors.right: one.visible ? one.left : parent.right
              anchors.rightMargin: Style.space(8)
              anchors.verticalCenter: parent.verticalCenter
              text: panel.statusOf(row.source)
              color: row.source.status === "failed" || row.source.status === "unknown" ? Commons.Color.warning
                : row.waits || row.source.status === "updating" || row.source.status === "done" ? Commons.Color.accent : panel.ink
              opacity: color === panel.ink ? 0.45 : 1
            }
            Button {
              id: one
              visible: row.waits && !row.source.notice && !panel.busy && (area.containsMouse || hot || panel.cursor === row.index)
              anchors.right: parent.right
              anchors.rightMargin: Style.space(4)
              anchors.verticalCenter: parent.verticalCenter
              text: panel.strings.t("update")
              foreground: panel.ink
              background: Style.normalFill
              fontSize: Style.font.bodySmall
              verticalPadding: Style.space(3)
              onClicked: panel.host.update([row.source.id])
            }
          }

          Column {
            visible: row.open && row.waits
            width: parent.width
            topPadding: Style.space(2)
            bottomPadding: Style.space(6)

            Repeater {
              model: row.open ? Math.min(row.source.items.length, 12) : 0

              Item {
                id: line
                required property int index
                readonly property var item: row.source.items[index] || ({ name: "", from: "", to: "" })
                width: parent.width
                height: Style.space(19)

                Label {
                  id: itemName
                  x: Style.space(20)
                  width: Math.min(implicitWidth, parent.width * 0.5)
                  text: line.item.name
                  opacity: 0.8
                  font.pixelSize: Style.font.caption
                }
                Label {
                  anchors.left: itemName.right
                  anchors.leftMargin: Style.space(12)
                  anchors.right: parent.right
                  anchors.rightMargin: Style.space(8)
                  horizontalAlignment: Text.AlignRight
                  elide: Text.ElideMiddle
                  text: (line.item.from ? line.item.from + "  →  " : "") + line.item.to
                  opacity: 0.45
                  font.pixelSize: Style.font.caption
                }
              }
            }
            Label {
              visible: row.source.items.length > 12
              x: Style.space(20)
              text: panel.strings.tn("more", row.source.items.length - 12).arg(panel.number(row.source.items.length - 12))
              opacity: 0.45
              font.pixelSize: Style.font.caption
            }
            Label {
              visible: !!row.source.notice
              x: Style.space(20)
              width: parent.width - Style.space(28)
              topPadding: Style.space(4)
              text: panel.strings.t("notice." + row.source.id, "")
              wrapMode: Text.WordWrap
              opacity: 0.6
              font.pixelSize: Style.font.caption
            }
          }
        }
      }
    }

    // ---- progress

    Column {
      visible: !!panel.host && panel.host.activity === "updating"
      width: parent.width
      spacing: Style.space(6)

      Rectangle {
        id: track
        readonly property var progress: panel.host ? panel.host.info.progress : null
        readonly property bool known: typeof progress === "number"
        width: parent.width
        height: Style.space(3)
        radius: height / 2
        color: Util.alpha(panel.ink, 0.12)
        clip: true

        Rectangle {
          height: parent.height
          radius: parent.radius
          color: Commons.Color.accent
          width: track.known ? Math.max(height, track.width * track.progress) : track.width * 0.25
          x: track.known ? 0 : (track.width - width) * sweep.at
          Behavior on width { NumberAnimation { duration: Style.duration(180); easing.type: Easing.OutCubic } }
        }
        SequentialAnimation {
          id: sweep
          property real at: 0
          running: parent.visible && !track.known && Style.duration(100) > 0
          loops: Animation.Infinite
          NumberAnimation { target: sweep; property: "at"; to: 1; duration: 1100; easing.type: Easing.InOutSine }
          NumberAnimation { target: sweep; property: "at"; to: 0; duration: 1100; easing.type: Easing.InOutSine }
        }
      }
      Label {
        width: parent.width
        text: panel.host && panel.host.info.step || panel.underway || panel.strings.t("starting")
        font.pixelSize: Style.font.bodySmall
      }
      Label {
        width: parent.width
        // Kept when empty, so that the window does not jump.
        text: panel.host && panel.host.info.detail || " "
        opacity: 0.5
        font.pixelSize: Style.font.caption
      }
    }

    Item {
      visible: !panel.busy && !!panel.host && panel.host.info.result === "failed"
      width: parent.width
      height: failedLog.height

      Label {
        anchors.left: parent.left
        anchors.leftMargin: Style.space(8)
        anchors.verticalCenter: parent.verticalCenter
        text: panel.strings.t("note.failed")
        color: Commons.Color.warning
        font.pixelSize: Style.font.bodySmall
      }
      Button {
        id: failedLog
        anchors.right: parent.right
        text: panel.strings.t("log")
        foreground: panel.ink
        background: Style.normalFill
        fontSize: Style.font.bodySmall
        verticalPadding: Style.space(3)
        onClicked: panel.host.showLog()
      }
    }

    PanelSeparator { foreground: panel.ink }

    // ---- buttons

    Item {
      width: parent.width
      height: buttons.height

      Row {
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.space(8)

        ToggleSwitch {
          id: startup
          anchors.verticalCenter: parent.verticalCenter
          trackHeight: Style.space(16)
          checked: !!panel.host && panel.host.startup
          onToggled: panel.host.setStartup(!panel.host.startup)
        }
        Label {
          anchors.verticalCenter: parent.verticalCenter
          text: panel.strings.t("startup")
          opacity: 0.6
          font.pixelSize: Style.font.bodySmall
        }
      }

      Row {
        id: buttons
        anchors.right: parent.right
        spacing: Style.space(6)

        Button {
          visible: !!panel.host && panel.host.activity === "updating"
          text: panel.strings.t("log")
          foreground: panel.ink
          verticalPadding: Style.space(5)
          onClicked: panel.host.showLog()
        }
        Button {
          visible: !panel.busy
          text: panel.strings.t("check")
          foreground: panel.ink
          background: Style.normalFill
          verticalPadding: Style.space(5)
          onClicked: panel.host.check()
        }
        Button {
          visible: !panel.busy && !!panel.host && panel.host.installable > 0
          text: panel.strings.t("updateAll")
          foreground: panel.ink
          background: Style.selectedAccentFill
          verticalPadding: Style.space(5)
          onClicked: panel.host.update([])
        }
      }
    }
  }
}
