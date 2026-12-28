// SPDX-License-Identifier: MIT
// The same pad as the lock screen's (omamobile-omarchy patch 0054); test/all
// compares the two.
import QtQuick
import qs.Commons
import qs.Commons as Commons

// Nine dots to draw an unlock pattern on. A pattern is a PIN: the dots are
// the digits 1 to 9 as on a number pad, 1 at the top left, and finished()
// carries them in the order drawn. Each dot counts once, and a line over a
// dot not used yet takes it in, as on Android.
Item {
  id: root

  property color ink: Commons.Color.lock.text
  property color wrong: Commons.Color.lock.textError
  // The last drawing was refused: it shows in the error colour.
  property bool failed: false
  // The digits beside the dots, for the page that sets a pattern.
  property bool numbered: false
  // At least this many dots; fewer is tooShort().
  property int least: 4

  property string dots: ""
  property bool drawing: false
  property real tipX: 0
  property real tipY: 0

  readonly property real cell: Math.min(width, height) / 3
  readonly property color line: failed ? wrong : ink

  signal started()
  signal finished(string digits)
  signal tooShort()

  function clear() { drawing = false; dots = ""; failed = false }
  function centre(digit) {
    var i = Number(digit) - 1
    return Qt.point((i % 3 + 0.5) * cell, (Math.floor(i / 3) + 0.5) * cell)
  }
  // The dot at a point, "" between dots: only well inside its cell, so a
  // slanted line can pass between two others.
  function dotAt(x, y) {
    var col = Math.floor(x / cell), row = Math.floor(y / cell)
    if (col < 0 || col > 2 || row < 0 || row > 2) return ""
    var dx = x - (col + 0.5) * cell, dy = y - (row + 0.5) * cell
    return dx * dx + dy * dy <= cell * cell * 0.09 ? String(row * 3 + col + 1) : ""
  }
  function withDot(drawn, digit) {
    if (digit === "" || drawn.indexOf(digit) >= 0) return drawn
    if (drawn !== "") {
      var a = Number(drawn.slice(-1)) - 1, b = Number(digit) - 1
      var cols = a % 3 + b % 3, rows = Math.floor(a / 3) + Math.floor(b / 3)
      if (cols % 2 === 0 && rows % 2 === 0) {
        var middle = String(rows / 2 * 3 + cols / 2 + 1)
        if (drawn.indexOf(middle) < 0) drawn += middle
      }
    }
    return drawn + digit
  }
  // A fast finger skips far between two events: look along the way.
  function follow(x, y) {
    var dx = x - tipX, dy = y - tipY
    var steps = Math.max(1, Math.ceil(Math.sqrt(dx * dx + dy * dy) / (cell * 0.1)))
    var drawn = dots
    for (var i = 1; i <= steps; i++) drawn = withDot(drawn, dotAt(tipX + dx * i / steps, tipY + dy * i / steps))
    tipX = x
    tipY = y
    dots = drawn
  }

  opacity: enabled ? 1 : 0.5
  // Never left on a screen that went dark or behind the glance.
  onVisibleChanged: if (!visible) clear()

  component Line: Rectangle {
    property point from
    property point to
    readonly property real dx: to.x - from.x
    readonly property real dy: to.y - from.y
    width: Math.sqrt(dx * dx + dy * dy)
    height: Math.max(3, root.cell * 0.05)
    radius: height / 2
    x: (from.x + to.x - width) / 2
    y: (from.y + to.y - height) / 2
    rotation: Math.atan2(dy, dx) * 180 / Math.PI
    color: root.line
    opacity: 0.6
    antialiasing: true
  }

  Repeater {
    model: Math.max(0, root.dots.length - 1)
    delegate: Line {
      required property int index
      from: root.centre(root.dots.charAt(index) || "1")
      to: root.centre(root.dots.charAt(index + 1) || "1")
    }
  }

  Line {
    visible: root.drawing && root.dots.length > 0
    from: root.centre(root.dots.slice(-1) || "1")
    to: Qt.point(root.tipX, root.tipY)
  }

  Repeater {
    model: 9
    delegate: Item {
      id: dot
      required property int index
      readonly property string digit: String(index + 1)
      readonly property bool used: root.dots.indexOf(digit) >= 0
      x: index % 3 * root.cell
      y: Math.floor(index / 3) * root.cell
      width: root.cell
      height: root.cell

      Rectangle {
        anchors.centerIn: parent
        width: Math.round(root.cell * 0.5)
        height: width
        radius: width / 2
        visible: dot.used
        color: "transparent"
        border.width: 2
        border.color: root.line
      }

      Rectangle {
        anchors.centerIn: parent
        width: Math.round(root.cell * (dot.used ? 0.24 : 0.18))
        height: width
        radius: width / 2
        color: dot.used ? root.line : root.ink
      }

      Text {
        visible: root.numbered
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: root.cell * 0.1
        textFormat: Text.PlainText
        text: dot.digit
        color: root.ink
        opacity: 0.6
        font.family: Style.font.family
        font.pixelSize: Math.round(root.cell * 0.16)
      }
    }
  }

  MouseArea {
    objectName: "patternTouch"
    anchors.fill: parent
    enabled: root.enabled
    preventStealing: true
    onPressed: function(mouse) {
      root.clear()
      root.started()
      root.tipX = mouse.x
      root.tipY = mouse.y
      root.drawing = true
      root.dots = root.withDot("", root.dotAt(mouse.x, mouse.y))
    }
    onPositionChanged: function(mouse) { if (root.drawing) root.follow(mouse.x, mouse.y) }
    onReleased: function(mouse) {
      if (!root.drawing) return
      root.follow(mouse.x, mouse.y)
      root.drawing = false
      var drawn = root.dots
      if (drawn.length >= root.least) root.finished(drawn)
      else {
        root.dots = ""
        // A touch that met no dot is no attempt.
        if (drawn.length > 0) root.tooShort()
      }
    }
    onCanceled: root.clear()
  }
}
