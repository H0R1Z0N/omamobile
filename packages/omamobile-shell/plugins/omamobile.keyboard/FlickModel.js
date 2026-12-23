// SPDX-License-Identifier: MIT
// The Japanese 12-key pad's rules (flick and multi-tap, "T9 style"), shared
// by the pad's QML and test/flick-model.js (through module.exports at the
// end). Pure: every function takes a state and gives a new one, with the
// text to type (commit) when there is some.
//
// The pad is the one Japanese phones use: あかさ / たなは / まやら /
// ゛゜小 わ 、。. Two ways to reach a kana, both always on:
//   flick  touch a key and slide: centre あ, left い, up う, right え,
//          down お (the key's column of the gojūon table);
//   tap    the feature-phone way: tapping the same key again within
//          CYCLE_MS steps through its kana (あ い う え お ぁ ぃ ぅ ぇ ぉ),
//          and a pause or another key settles it.
// ゛゜小 changes the last kana: か→が→か, は→ば→ぱ→は, つ→っ→づ→つ,
// あ→ぁ→あ, や→ゃ→や. The kana typed so far stay in the preedit (shown on
// the pad, not yet in the app) until Enter, a space or a candidate commits
// them; kanji conversion works on the preedit (bin/omamobile-kana-kanji,
// anthy). Katakana mode types the same kana as katakana.

var CYCLE_MS = 900

// Each key: its flick kana [centre, left, up, right, down] and its tap
// cycle. null: nothing that way.
var KEYS = {
  a:  { flick: ["あ", "い", "う", "え", "お"], cycle: ["あ", "い", "う", "え", "お", "ぁ", "ぃ", "ぅ", "ぇ", "ぉ"] },
  ka: { flick: ["か", "き", "く", "け", "こ"], cycle: ["か", "き", "く", "け", "こ"] },
  sa: { flick: ["さ", "し", "す", "せ", "そ"], cycle: ["さ", "し", "す", "せ", "そ"] },
  ta: { flick: ["た", "ち", "つ", "て", "と"], cycle: ["た", "ち", "つ", "っ", "て", "と"] },
  na: { flick: ["な", "に", "ぬ", "ね", "の"], cycle: ["な", "に", "ぬ", "ね", "の"] },
  ha: { flick: ["は", "ひ", "ふ", "へ", "ほ"], cycle: ["は", "ひ", "ふ", "へ", "ほ"] },
  ma: { flick: ["ま", "み", "む", "め", "も"], cycle: ["ま", "み", "む", "め", "も"] },
  ya: { flick: ["や", "（", "ゆ", "）", "よ"], cycle: ["や", "ゆ", "よ", "ゃ", "ゅ", "ょ"] },
  ra: { flick: ["ら", "り", "る", "れ", "ろ"], cycle: ["ら", "り", "る", "れ", "ろ"] },
  wa: { flick: ["わ", "を", "ん", "ー", null], cycle: ["わ", "を", "ん", "ゎ", "ー"] },
  punct: { flick: ["、", "。", "？", "！", "…"], cycle: ["、", "。", "？", "！", "…", "・", "〜"] }
}

// The pad's layout, row by row (the QML draws it; "mod" is ゛゜小,
// "back" and "enter" the side keys it puts beside).
var ROWS = [["a", "ka", "sa"], ["ta", "na", "ha"], ["ma", "ya", "ra"], ["mod", "wa", "punct"]]
var DIRECTIONS = ["centre", "left", "up", "right", "down"]

// ゛゜小: each kana to the next in its ring.
var MOD_RINGS = [
  "かが", "きぎ", "くぐ", "けげ", "こご", "さざ", "しじ", "すず", "せぜ", "そぞ",
  "ただ", "ちぢ", "つっづ", "てで", "とど", "はばぱ", "ひびぴ", "ふぶぷ", "へべぺ", "ほぼぽ",
  "あぁ", "いぃ", "うぅゔ", "えぇ", "おぉ", "やゃ", "ゆゅ", "よょ", "わゎ"
]
var MOD_NEXT = (function() {
  var next = {}
  MOD_RINGS.forEach(function(ring) {
    var chars = Array.from(ring)
    chars.forEach(function(c, i) { next[c] = chars[(i + 1) % chars.length] })
  })
  return next
})()

function initial() {
  return { preedit: "", katakana: false, cycleKey: "", cycleIndex: 0, cycleAt: -1 }
}

function copy(state, changes) {
  var out = {}
  for (var k in state) out[k] = state[k]
  for (var c in changes) out[c] = changes[c]
  return out
}

// Hiragana to katakana: the same kana 0x60 code points on (ぁ..ゖ);
// everything else (punctuation, ー) is left as it is.
function toKatakana(text) {
  return Array.from(String(text)).map(function(c) {
    var code = c.codePointAt(0)
    return code >= 0x3041 && code <= 0x3096 ? String.fromCodePoint(code + 0x60) : c
  }).join("")
}

function toHiragana(text) {
  return Array.from(String(text)).map(function(c) {
    var code = c.codePointAt(0)
    return code >= 0x30a1 && code <= 0x30f6 ? String.fromCodePoint(code - 0x60) : c
  }).join("")
}

function shown(state, kana) {
  return state.katakana ? toKatakana(kana) : kana
}

function withoutLast(text) {
  var chars = Array.from(text)
  chars.pop()
  return chars.join("")
}

function lastChar(text) {
  var chars = Array.from(text)
  return chars.length ? chars[chars.length - 1] : ""
}

// A flick (or a plain touch, direction "centre") on KEY: adds that kana and
// ends any tap cycle. An unknown key or a direction with nothing changes
// nothing.
function flick(state, key, direction) {
  var k = KEYS[key]
  var i = DIRECTIONS.indexOf(direction)
  if (!k || i < 0 || !k.flick[i]) return { state: state, commit: "" }
  return { state: copy(state, { preedit: state.preedit + shown(state, k.flick[i]), cycleKey: "", cycleAt: -1, cycleIndex: 0 }),
           commit: "" }
}

// A tap on KEY at NOWMS: within CYCLE_MS of the last tap on the same key,
// the last kana steps to the next in the key's cycle; otherwise the key's
// first kana is added and a new cycle starts.
function tap(state, key, nowMs) {
  var k = KEYS[key]
  if (!k) return { state: state, commit: "" }
  var now = Number(nowMs)
  var cycling = state.cycleKey === key && state.cycleAt >= 0 && now - state.cycleAt < CYCLE_MS && state.preedit !== ""
  if (cycling) {
    var index = (state.cycleIndex + 1) % k.cycle.length
    return { state: copy(state, { preedit: withoutLast(state.preedit) + shown(state, k.cycle[index]),
                                  cycleIndex: index, cycleAt: now }), commit: "" }
  }
  return { state: copy(state, { preedit: state.preedit + shown(state, k.cycle[0]), cycleKey: key, cycleIndex: 0, cycleAt: now }),
           commit: "" }
}

// ゛゜小: the last kana of the preedit to the next in its ring (in either
// script). Nothing to change: nothing happens. Ends a tap cycle, so the next
// tap on the same key starts a new kana.
function modify(state) {
  var last = lastChar(state.preedit)
  if (last === "") return { state: state, commit: "" }
  var hira = toHiragana(last)
  var next = MOD_NEXT[hira]
  if (!next) return { state: copy(state, { cycleKey: "", cycleAt: -1 }), commit: "" }
  var wasKatakana = hira !== last
  return { state: copy(state, { preedit: withoutLast(state.preedit) + (wasKatakana ? toKatakana(next) : next),
                                cycleKey: "", cycleAt: -1 }), commit: "" }
}

// Backspace: the preedit's last kana; with no preedit, BackSpace goes to
// the app (key: the QML sends the key press).
function backspace(state) {
  if (state.preedit === "") return { state: state, commit: "", key: "BackSpace" }
  return { state: copy(state, { preedit: withoutLast(state.preedit), cycleKey: "", cycleAt: -1 }), commit: "" }
}

// Enter: commits the preedit as it is; with none, Return goes to the app.
function enter(state) {
  if (state.preedit === "") return { state: state, commit: "", key: "Return" }
  return { state: copy(state, { preedit: "", cycleKey: "", cycleAt: -1 }), commit: state.preedit }
}

// Space: commits the preedit and a full-width space (a Japanese space)
// after it.
function space(state) {
  return { state: copy(state, { preedit: "", cycleKey: "", cycleAt: -1 }), commit: state.preedit + "\u3000" }
}

// A candidate replaces the kana it converts and commits. KANA, when given,
// is the start of the preedit it converts (bin/omamobile-kana-kanji's first
// segment): the rest stays in the preedit for the next conversion. Without
// it (or when it isn't the preedit's start), the whole preedit.
function choose(state, candidate, kana) {
  var k = kana === undefined ? state.preedit : String(kana)
  var rest = k !== "" && state.preedit.indexOf(k) === 0 ? state.preedit.slice(k.length) : ""
  return { state: copy(state, { preedit: rest, cycleKey: "", cycleAt: -1 }), commit: String(candidate) }
}

// The conversion the pad offers for the helper's answer to `convert`: the
// whole preedit at its best (the first candidate of every segment) and then
// the first segment's candidates, each [text, kana it converts], with no
// text twice. The kana itself is always there (the pad shows it first).
function candidates(answer, preedit) {
  var out = []
  var seen = {}
  function add(text, kana) {
    if (!text || seen[text]) return
    seen[text] = true
    out.push([text, kana])
  }
  if (!answer || !answer.segments || !answer.segments.length || answer.kana !== preedit) return out
  var segments = answer.segments
  if (segments.length > 1)
    add(segments.map(function(s) { return s.candidates && s.candidates.length ? s.candidates[0] : s.kana }).join(""), preedit)
  ;(segments[0].candidates || []).forEach(function(text) { add(text, segments[0].kana) })
  return out
}

// かな / カナ: the mode for what comes next; the preedit already typed
// changes with it, so a word started in the wrong script needn't be retyped.
function toggleKatakana(state) {
  var katakana = !state.katakana
  return { state: copy(state, { katakana: katakana, preedit: katakana ? toKatakana(state.preedit) : toHiragana(state.preedit),
                                cycleKey: "", cycleAt: -1 }), commit: "" }
}

// The direction of a slide from where the finger went down: "centre" under
// DEADZONE px, else the axis it moved most along. Screen y grows downward.
var DEADZONE = 18

function direction(dx, dy, deadzone) {
  var dz = deadzone === undefined ? DEADZONE : deadzone
  var x = Number(dx) || 0, y = Number(dy) || 0
  if (Math.sqrt(x * x + y * y) < dz) return "centre"
  if (Math.abs(x) >= Math.abs(y)) return x < 0 ? "left" : "right"
  return y < 0 ? "up" : "down"
}

// What the key shows while a finger slides on it: the kana that way (the
// guide around the key), for the pad to draw.
function preview(state, key, dir) {
  var k = KEYS[key]
  var i = DIRECTIONS.indexOf(dir)
  if (!k || i < 0 || !k.flick[i]) return ""
  return shown(state, k.flick[i])
}

if (typeof module !== "undefined") {
  module.exports = { CYCLE_MS: CYCLE_MS, KEYS: KEYS, ROWS: ROWS, DIRECTIONS: DIRECTIONS, DEADZONE: DEADZONE,
                     initial: initial, flick: flick, tap: tap, modify: modify, backspace: backspace, enter: enter,
                     space: space, choose: choose, candidates: candidates, toggleKatakana: toggleKatakana, toKatakana: toKatakana,
                     toHiragana: toHiragana, direction: direction, preview: preview }
}
