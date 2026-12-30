import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The icon and its window. updates.py does the work and keeps what is known in
// a file, so every bar shows the same, also after the shell restarts.
BarWidget {
  id: root
  moduleName: "mg.update-center"

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }
  readonly property alias strings: strings

  readonly property string script: decodeURIComponent(String(Qt.resolvedUrl("updates.py")).replace(/^file:\/\//, ""))
  readonly property string home: Quickshell.env("HOME")
  readonly property string folder: (Quickshell.env("XDG_STATE_HOME") || home + "/.local/state") + "/mg-update-center"

  property var info: ({ checked: 0, activity: "", sources: [], step: "", detail: "", progress: null, result: "", restart: [] })
  property bool startup: true
  // Whether the password dialog is up, which the askpass says.
  property bool asking: false
  // Between the click and the first word from the script.
  property string asked: ""

  readonly property var sources: Array.isArray(info.sources) ? info.sources : []
  readonly property var restart: Array.isArray(info.restart) ? info.restart : []
  readonly property string activity: info.activity || asked
  readonly property bool busy: activity !== ""
  readonly property int count: waiting(sources)
  // Without what is only a notice.
  readonly property int installable: waiting(sources.filter(function(source) { return !source.notice }))
  function waiting(some) { return some.reduce(function(sum, source) { return sum + (source.items || []).length }, 0) }

  FileView {
    id: stateFile
    path: root.folder + "/state.json"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      var data = null
      try { data = JSON.parse(text()) } catch (error) { return }
      if (!data || typeof data !== "object") return
      root.info = data
      if (data.activity) root.asked = ""
    }
  }
  FileView {
    path: root.folder + "/asking"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: root.asking = text() !== ""
  }
  FileView {
    path: (Quickshell.env("XDG_CONFIG_HOME") || root.home + "/.config") + "/omarchy/update-center.json"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: { try { root.startup = JSON.parse(text()).startup !== false } catch (error) {} }
  }
  Timer {
    interval: 8000
    running: root.asked !== ""
    onTriggered: root.asked = ""
  }

  // Should what is running be cut off, the script finds out and says so.
  Timer {
    interval: 30000
    repeat: true
    running: !!root.info.activity
    onTriggered: root.call(["refresh"])
  }

  function call(words) { Quickshell.execDetached(["python3", "-B", script].concat(words)) }
  Component.onCompleted: call(["startup"])

  function check() {
    if (busy) return
    asked = "checking"
    call(["check"])
  }
  // Nothing named is everything there is an update for.
  function update(names) {
    if (busy || installable === 0) return
    asked = "updating"
    call(["update",
      "--title=" + strings.t("title"), "--text=" + strings.t("password"),
      "--done=" + strings.t("note.done"), "--restart-body=" + strings.t("note.restart"),
      "--failed=" + strings.t("note.failed"), "--failed-body=" + strings.t("note.failedBody")
    ].concat(names || []))
  }
  function setStartup(on) {
    startup = on
    call(["set", "startup", on ? "on" : "off"])
  }
  function showLog() {
    if (bar) bar.run("omarchy-launch-editor " + Util.shellQuote(folder + "/update.log"))
    close()
  }
  function restartNow() {
    if (bar) bar.run("omarchy-system reboot")
    close()
  }

  // ---- window, opened by the shell through open, close and opened

  readonly property bool opened: panel.open
  property bool popoutSwitchClosing: false

  function open() {
    call(["refresh"])
    panel.ensureContent()
    if (panel.loadedContent) panel.loadedContent.reset()
    panel.open = true
  }
  function close() { panel.open = false }
  function closeForPopoutSwitch() {
    popoutSwitchClosing = true
    close()
    Qt.callLater(function() { root.popoutSwitchClosing = false })
  }

  KeyboardPanel {
    id: panel
    anchorItem: root
    bar: root.bar
    owner: root
    focusTarget: loadedContent
    // An open panel holds on to the keyboard, also when a window opens.
    yielding: root.asking && root.activity === "updating"
    contentWidth: fittedContentWidth(Style.space(400))
    contentHeight: fittedContentHeight(loadedContentHeight)
    content: Component { Center { host: root } }
  }

  ShellIpc {
    target: "mg.update-center"
    function check(): void { root.check() }
  }

  // ---- the bar

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    // Restart, an arrow down into a tray, or a circle with arrows.
    text: !root.busy && root.restart.length > 0 ? "\u{F0709}" : root.activity === "updating" ? "\u{F0120}" : "\u{F06B0}"
    active: !root.busy && root.restart.length > 0
    labelText: !root.busy && root.restart.length === 0 && root.count > 0 ? Commons.I18n.formatNumber(root.count) : ""
    tooltipText: root.activity === "checking" ? strings.t("checking")
      : root.activity === "updating" ? strings.t("updating")
      : root.restart.length > 0 ? strings.t("restart.title")
      : root.count > 0 ? strings.tn("updates", root.count).arg(Commons.I18n.formatNumber(root.count))
      : strings.t("title")
    onPressed: root.opened ? root.close() : root.open()

    opacity: root.busy ? pulse.value : 1
    QtObject {
      id: pulse
      property real value: 1
      property SequentialAnimation beat: SequentialAnimation {
        running: root.busy && Style.duration(100) > 0
        loops: Animation.Infinite
        onStopped: pulse.value = 1
        NumberAnimation { target: pulse; property: "value"; to: 0.4; duration: 700; easing.type: Easing.InOutSine }
        NumberAnimation { target: pulse; property: "value"; to: 1; duration: 700; easing.type: Easing.InOutSine }
      }
    }
  }
}
