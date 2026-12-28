#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The page that sets an unlock pattern (omamobile.pattern), in Qt.

The real Pattern.qml, PatternPad.qml and PageButton.qml under qmltestrunner
(offscreen), with its layer-shell window a plain Item and Process a stand-in
that records what is written to it: no passwd, no shell. Exit 77 without
qmltestrunner. OMAMOBILE_PATTERN_SHOTS=DIR saves a picture of each page;
OMAMOBILE_QML_IMPORTS adds import directories in front of the stubs.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
plugin = here.parent / "plugins/omamobile.pattern"
runner = next((r for r in map(shutil.which, ("qmltestrunner6", "/usr/lib/qt6/bin/qmltestrunner",
                                             "/usr/lib64/qt6/bin/qmltestrunner", "qmltestrunner")) if r), None)
if not runner:
    print("pattern-page: no qmltestrunner", file=sys.stderr)
    sys.exit(77)

text = (plugin / "Pattern.qml").read_text()
text = re.sub(r"^import Quickshell(\.Io|\.Wayland)?$\n", "", text, flags=re.M)
text, n = re.subn(r"^  PanelWindow \{$", "  Item { anchors.fill: parent", text, flags=re.M)
assert n == 1, "one window to stand in for"
text = re.sub(r"^    WlrLayershell\.keyboardFocus:.*\n.*\n", "", text, flags=re.M)
text = re.sub(r"^    (anchors \{ top: true|exclusionMode:|WlrLayershell\.|color: \"transparent\").*\n", "", text, flags=re.M)
text = text.replace("Item {\n  id: root\n", """Item {
  id: root
  property var log: []
  property alias kinds: kindProc
  property alias saver: saveProc
  property alias kindText: kindOut.text
  component StdioCollector: QtObject { property bool waitForEnd; property string text: "" }
  component Process: QtObject {
    property bool running: false
    property var command
    property bool stdinEnabled
    property QtObject stdout
    signal started
    signal exited(int exitCode)
    function write(t) { root.log = root.log.concat([t]) }
    onRunningChanged: if (running) started()
    function end(code) { running = false; exited(code) }
  }
""", 1)

TEST = r'''import QtQuick
import QtTest
import "omamobile.pattern"

Item {
  id: harness
  width: 480
  height: 1000
  property var page: null
  Component { id: make; Pattern { anchors.fill: parent } }

  TestCase {
    id: test
    name: "PatternPage"
    when: windowShown

    function find(name) { var i = findChild(harness.page, name); verify(i, "found " + name); return i }
    function shot(name) { if (SHOTS) { waitForRendering(harness.page); wait(100); grabImage(harness.page).save(SHOTS + "/" + name + ".png") } }
    function trace(digits, keep) {
      var pad = find("patternPad"), p = pad.centre(digits.charAt(0))
      mousePress(pad, p.x, p.y)
      for (var i = 1; i < digits.length; i++) { p = pad.centre(digits.charAt(i)); mouseMove(pad, p.x, p.y, -1, Qt.LeftButton) }
      if (!keep) mouseRelease(pad, p.x, p.y)
    }
    function start(kind) {
      harness.page.open("")
      harness.page.kindText = kind + "\n"
      harness.page.kinds.end(0)
      wait(60)   // the column places its parts
    }
    function init() {
      harness.page = createTemporaryObject(make, harness)
      compare(harness.page.state(), "closed")
    }

    function test_pin_then_a_pattern_twice() {
      start("pin")
      compare(harness.page.state(), "open")
      shot("1-current")
      verify(find("patternCurrent").visible && !find("patternPad").visible)
      find("patternCurrent").text = "2580"
      mouseClick(find("patternNext"))
      compare(harness.page.page, "draw")
      compare(find("patternCurrent").text, "", "the PIN leaves the field")
      verify(find("patternPad").y >= find("patternWords").mapToItem(harness.page, 0, find("patternWords").height).y, "the dots are under the words")
      trace("14789", true)
      shot("2-draw")
      mouseRelease(find("patternPad"), 1, 1)
    }
    function test_saves_what_was_drawn() {
      start("pin")
      harness.page.takeCurrent("2580")
      trace("14789")
      compare(harness.page.page, "again")
      shot("3-again")
      compare(harness.page.log, [], "nothing runs before the second drawing")
      trace("14789")
      compare(harness.page.page, "saving")
      compare(harness.page.saver.command, ["omamobile-set-pin", "--change-pattern"])
      compare(harness.page.log, ["2580\n14789\n14789\n"], "on stdin, never an argument")
      compare(harness.page.current + harness.page.drawn, "", "and dropped at once")
      harness.page.dismiss()
      compare(harness.page.state(), "open", "not left half way")
      harness.page.saver.end(0)
      compare(harness.page.page, "done")
      shot("4-done")
      mouseClick(find("patternLeave"))
      compare(harness.page.state(), "closed")
    }
    function test_two_different_patterns_start_again() {
      start("pin")
      harness.page.takeCurrent("2580")
      trace("14789")
      trace("1478")
      compare(harness.page.page, "draw")
      verify(harness.page.note !== "")
      compare(harness.page.log, [])
      shot("5-different")
    }
    function test_too_short() {
      start("pin")
      harness.page.takeCurrent("2580")
      trace("123")
      compare(harness.page.page, "draw")
      compare(harness.page.note, "Join at least 4 dots.")
    }
    function test_current_pattern_is_drawn() {
      start("pattern")
      verify(find("patternPad").visible && !find("patternCurrent").visible)
      trace("3698")
      compare(harness.page.page, "draw")
      compare(harness.page.current, "3698")
      compare(harness.page.back(), true)
      compare(harness.page.state(), "closed")
      compare(harness.page.current, "", "closing forgets it")
    }
    function test_current_pattern_can_be_typed() {
      start("pattern")
      mouseClick(find("patternOther"))
      verify(find("patternCurrent").visible && !find("patternPad").visible)
    }
    function test_password_keyboard() {
      start("password")
      verify((find("patternCurrent").inputMethodHints & Qt.ImhDigitsOnly) === 0)
      mouseClick(find("patternOther"))
      verify((find("patternCurrent").inputMethodHints & Qt.ImhDigitsOnly) !== 0)
    }
    function test_refused_goes_back_to_the_current_pin() {
      start("pin")
      harness.page.takeCurrent("0000")
      trace("14789"); trace("14789")
      harness.page.saver.end(1)
      compare(harness.page.page, "current")
      verify(harness.page.note.indexOf("Nothing was changed") === 0)
      shot("6-refused")
    }
    function test_not_sure_offers_no_second_try() {
      start("pin")
      harness.page.takeCurrent("0000")
      trace("14789"); trace("14789")
      harness.page.saver.end(75)
      compare(harness.page.page, "failed")
      verify(!find("patternPad").visible && !find("patternNext").visible)
    }
    function test_landscape_keeps_the_dots_usable() {
      harness.width = 1000; harness.height = 436
      start("pin")
      harness.page.takeCurrent("2580")
      wait(50)
      var pad = find("patternPad")
      shot("7-landscape")
      verify(pad.width >= 150, "dots " + pad.width)
      harness.width = 480; harness.height = 1000
    }
  }
}
'''
with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    shutil.copytree(plugin, t / "omamobile.pattern")
    (t / "omamobile.pattern/Pattern.qml").write_text(text)
    shutil.copytree(plugin.parent / "omamobile.back", t / "omamobile.back")
    shots = os.environ.get("OMAMOBILE_PATTERN_SHOTS", "")
    if shots:
        Path(shots).mkdir(parents=True, exist_ok=True)
    (t / "tst_pattern.qml").write_text(TEST.replace("SHOTS", '"%s"' % shots))
    imports = [d for d in os.environ.get("OMAMOBILE_QML_IMPORTS", "").split(":") if d] + [str(here / "qml-stubs")]
    cmd = [runner] + [a for d in reversed(imports) for a in ("-import", d)] + ["-input", str(t / "tst_pattern.qml")]
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QML_DISABLE_DISK_CACHE="1", LC_ALL="C")
    r = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
    if r.returncode or re.search(r"(TypeError|ReferenceError|is not a type)", r.stdout):
        print(r.stdout, file=sys.stderr)
        sys.exit(1)
print("ok - pattern page: PIN, two drawings, and what reaches omamobile-set-pin")
