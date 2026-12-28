// SPDX-License-Identifier: MIT
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Sets an unlock pattern (System > PIN > Pattern, omamobile-set-pin): the
// current PIN, password or pattern, then the new pattern drawn twice.
//
//   omarchy-shell shell summon omamobile.pattern '{}'
//
// A pattern is a PIN, its nine dots the digits 1 to 9, and the account's
// password as a PIN is: omamobile-set-pin --change-pattern hands it to
// passwd. The secrets go to that command's stdin only, and are dropped here
// as soon as it has them, or when the page closes.
Item {
  id: root

  // Injected by the host.
  property var shell: null
  property var manifest: null
  readonly property string pluginId: (manifest && manifest.id) || "omamobile.pattern"

  property bool opened: false
  // "current", "draw", "again", "saving", "done" or "failed" (whether it
  // changed is not known: no second try from here)
  property string page: "current"
  property string note: ""
  property string current: ""
  property string drawn: ""
  // What unlocks the phone now: pin, password or pattern.
  property string kind: "pin"
  property bool typing: true
  readonly property bool drawsCurrent: page === "current" && !typing
  readonly property color ink: Commons.Color.menu.text

  function open(payloadJson) {
    if (!opened) {
      reset()
      opened = true
      kindProc.running = false
      kindProc.running = true
    }
    // The page keeps its own lifecycle, as the fingerprint screen does.
    Qt.callLater(function() {
      if (root.shell && typeof root.shell.hide === "function") root.shell.hide(root.pluginId)
    })
  }
  function close() {}

  // `shell call omamobile.pattern state ''`: omamobile-set-pin waits on it.
  function state() { return opened ? "open" : "closed" }

  function reset() {
    page = "current"
    note = ""
    current = ""
    drawn = ""
    typing = true
    currentField.text = ""
    pad.clear()
  }
  function dismiss() {
    // passwd is not stopped half way.
    if (page === "saving") return
    opened = false
    reset()
  }
  // Back: one step at a time.
  function back() {
    if (!opened) return false
    if (page === "again") toDraw("")
    else dismiss()
    return true
  }

  function takeCurrent(secret) {
    current = secret
    currentField.text = ""
    toDraw("")
  }
  function toDraw(text) {
    note = text
    drawn = ""
    page = "draw"
    pad.clear()
  }
  function patternDrawn(digits) {
    if (page === "current") { pad.clear(); takeCurrent(digits); return }
    if (page === "draw") {
      drawn = digits
      note = ""
      page = "again"
      pad.clear()
    } else if (page === "again") {
      if (digits !== drawn) { toDraw("The two patterns are different. Start again."); return }
      note = ""
      page = "saving"
      saveProc.running = true
    }
  }
  function saved(exitCode) {
    current = ""
    drawn = ""
    pad.clear()
    if (exitCode === 0) page = "done"
    else if (exitCode === 75) {
      page = "failed"
      note = "The change didn't finish, so it may or may not have been made. Wait a minute, then try the new pattern first, and the old way if it is refused."
    } else {
      page = "current"
      note = "Nothing was changed. Check what unlocks the phone now, and choose a pattern that isn't already in use."
    }
  }

  Process {
    id: kindProc
    command: ["omamobile-set-pin", "--type"]
    stdout: StdioCollector { id: kindOut; waitForEnd: true }
    onExited: {
      var t = String(kindOut.text).trim()
      root.kind = t === "password" || t === "pattern" ? t : "pin"
      if (root.page === "current") {
        root.typing = root.kind !== "pattern"
        if (root.typing) currentField.forceActiveFocus()
      }
    }
  }

  Process {
    id: saveProc
    command: ["omamobile-set-pin", "--change-pattern"]
    stdinEnabled: true
    onStarted: {
      saveProc.write(root.current + "\n" + root.drawn + "\n" + root.drawn + "\n")
      root.current = ""
      root.drawn = ""
    }
    onExited: function(exitCode) { root.saved(exitCode) }
  }

  Loader {
    source: Qt.resolvedUrl("../omamobile.back/BackLinkClient.qml")
    onLoaded: {
      item.name = "pattern setup"
      item.handler = function() { return root.back() }
      item.active = Qt.binding(function() { return root.opened })
    }
  }

  PanelWindow {
    id: patternWindow

    visible: root.opened
    anchors { top: true; bottom: true; left: true; right: true }
    // Between the status bar and the on-screen keyboard.
    exclusionMode: ExclusionMode.Normal
    color: "transparent"
    WlrLayershell.namespace: "omamobile-pattern"
    WlrLayershell.layer: WlrLayer.Top
    // OnDemand, not Exclusive, or the on-screen keyboard gets no touches.
    WlrLayershell.keyboardFocus: root.opened && root.page === "current" && root.typing
      ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None

    Item {
      id: body
      objectName: "patternPage"
      anchors.fill: parent
      readonly property real side: Math.max(20, Style.space(24))

      MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; preventStealing: true }
      Rectangle { anchors.fill: parent; color: Commons.Color.menu.background }

      Column {
        id: words
        anchors { top: parent.top; left: parent.left; right: parent.right }
        anchors.margins: body.side
        spacing: Style.spacing.lg

        Text {
          objectName: "patternTitle"
          width: parent.width
          wrapMode: Text.WordWrap
          textFormat: Text.PlainText
          color: root.ink
          font.family: Style.font.family
          font.pixelSize: Style.font.displayLarge
          font.bold: true
          text: root.page === "current" ? (root.drawsCurrent ? "Draw your current pattern" : root.kind === "password" ? "Your current password" : "Your current PIN")
            : root.page === "draw" ? "Draw a new pattern"
            : root.page === "again" ? "Draw it again"
            : root.page === "saving" ? "Saving"
            : root.page === "done" ? "Pattern set"
            : "Not sure it was saved"
        }

        Text {
          objectName: "patternWords"
          width: parent.width
          wrapMode: Text.WordWrap
          textFormat: Text.PlainText
          color: root.ink
          opacity: 0.8
          font.family: Style.font.family
          font.pixelSize: Style.font.subtitle
          visible: text !== ""
          text: root.page === "current" ? (root.drawsCurrent ? "" : root.kind === "pattern" ? "Type your pattern's numbers." : "Leave it empty if you never set one.")
            : root.page === "draw" ? "Join at least 4 dots. Remember their numbers too: sudo and other prompts ask you to type them."
            : root.page === "done" ? "It unlocks the phone from now on. Where a prompt asks for your PIN or password, type its numbers."
            : ""
        }

        Text {
          objectName: "patternNote"
          width: parent.width
          wrapMode: Text.WordWrap
          textFormat: Text.PlainText
          visible: root.note !== ""
          color: Commons.Color.urgent
          font.family: Style.font.family
          font.pixelSize: Style.font.subtitle
          font.bold: true
          text: root.note
        }

        TextField {
          id: currentField
          objectName: "patternCurrent"
          width: parent.width
          height: Math.max(44, Style.space(48))
          visible: root.page === "current" && root.typing
          verticalAlignment: TextInput.AlignVCenter
          font.pixelSize: Style.font.title
          foreground: root.ink
          placeholderText: root.kind === "password" ? "Password" : "PIN"
          password: true
          inputMethodHints: root.kind === "password"
            ? (Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhPreferLowercase)
            : (Qt.ImhDigitsOnly | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText)
          onAccepted: root.takeCurrent(text)
        }

        PageButton {
          objectName: "patternNext"
          width: parent.width
          visible: root.page === "current" && root.typing
          label: "Next"
          primary: true
          foreground: root.ink
          onTapped: root.takeCurrent(currentField.text)
        }

        // A phone can hold a password while its record says PIN (one set
        // with passwd), so the other keyboard is always at hand.
        PageButton {
          objectName: "patternOther"
          width: parent.width
          visible: root.page === "current"
          label: root.drawsCurrent ? "Type it instead" : root.kind === "password" ? "Use the number keyboard" : "Use the full keyboard"
          foreground: root.ink
          onTapped: {
            if (root.drawsCurrent) root.typing = true
            else root.kind = root.kind === "password" ? "pin" : "password"
            Qt.callLater(function() { currentField.forceActiveFocus() })
          }
        }
      }

      PatternPad {
        id: pad
        objectName: "patternPad"
        visible: root.drawsCurrent || root.page === "draw" || root.page === "again"
        numbered: root.page === "draw"
        ink: root.ink
        wrong: Commons.Color.urgent
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(parent.width * 0.86, Style.space(420), buttons.y - words.y - words.height - body.side * 2)
        height: width
        y: buttons.y - body.side - height
        onStarted: root.note = ""
        onTooShort: root.note = "Join at least 4 dots."
        onFinished: function(digits) { root.patternDrawn(digits) }
      }

      PageButton {
        id: buttons
        objectName: "patternLeave"
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        anchors.margins: body.side
        enabled: root.page !== "saving"
        label: root.page === "done" ? "Done" : root.page === "failed" ? "Close" : "Cancel"
        primary: root.page === "done"
        foreground: root.ink
        onTapped: root.dismiss()
      }
    }
  }
}
