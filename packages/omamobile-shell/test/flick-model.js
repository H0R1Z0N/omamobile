// SPDX-License-Identifier: MIT
// plugins/omamobile.keyboard/FlickModel.js: the Japanese 12-key pad's
// flick, tap cycle (feature-phone "T9 style"), ゛゜小, katakana, and what
// Backspace, Enter and Space commit.
const assert = require("assert")
const M = require("../plugins/omamobile.keyboard/FlickModel.js")

let ok = 0
function test(name, fn) { fn(); ok++; console.log("ok - " + name) }

function run(steps) {
  let s = M.initial(), commits = ""
  for (const step of steps) {
    const r = step(s)
    s = r.state
    commits += r.commit
  }
  return { state: s, commits }
}

test("flick: centre and the four directions give the key's column", () => {
  const dirs = ["centre", "left", "up", "right", "down"]
  const r = run(dirs.map(d => s => M.flick(s, "ka", d)))
  assert.strictEqual(r.state.preedit, "かきくけこ")
  assert.strictEqual(r.commits, "")
})

test("flick: a direction with nothing, or an unknown key, changes nothing", () => {
  const s = M.initial()
  assert.strictEqual(M.flick(s, "wa", "down").state, s)
  assert.strictEqual(M.flick(s, "nope", "up").state, s)
  assert.strictEqual(M.flick(s, "a", "sideways").state, s)
})

test("tap: the same key within CYCLE_MS steps through its kana", () => {
  const r = run([s => M.tap(s, "a", 0), s => M.tap(s, "a", 300), s => M.tap(s, "a", 600)])
  assert.strictEqual(r.state.preedit, "う")
})

test("tap: the cycle wraps, small kana included", () => {
  let steps = []
  for (let i = 0; i < 11; i++) steps.push(s => M.tap(s, "a", i * 100))
  assert.strictEqual(run(steps).state.preedit, "あ")
  steps = []
  for (let i = 0; i < 4; i++) steps.push(s => M.tap(s, "ta", i * 100))
  assert.strictEqual(run(steps).state.preedit, "っ")
})

test("tap: a pause or another key settles the kana", () => {
  assert.strictEqual(run([s => M.tap(s, "a", 0), s => M.tap(s, "a", M.CYCLE_MS + 1)]).state.preedit, "ああ")
  assert.strictEqual(run([s => M.tap(s, "a", 0), s => M.tap(s, "ka", 100), s => M.tap(s, "a", 200)]).state.preedit, "あかあ")
})

test("tap after a flick starts a new kana", () => {
  assert.strictEqual(run([s => M.tap(s, "a", 0), s => M.flick(s, "a", "up"), s => M.tap(s, "a", 200)]).state.preedit, "あうあ")
})

test("゛゜小 rings: か→が→か, は→ば→ぱ→は, つ→っ→づ→つ, や→ゃ", () => {
  const mod = n => Array(n).fill(s => M.modify(s))
  assert.strictEqual(run([s => M.flick(s, "ka", "centre"), ...mod(1)]).state.preedit, "が")
  assert.strictEqual(run([s => M.flick(s, "ka", "centre"), ...mod(2)]).state.preedit, "か")
  assert.strictEqual(run([s => M.flick(s, "ha", "centre"), ...mod(2)]).state.preedit, "ぱ")
  assert.strictEqual(run([s => M.flick(s, "ha", "centre"), ...mod(3)]).state.preedit, "は")
  assert.strictEqual(run([s => M.flick(s, "ta", "up"), ...mod(1)]).state.preedit, "っ")
  assert.strictEqual(run([s => M.flick(s, "ta", "up"), ...mod(2)]).state.preedit, "づ")
  assert.strictEqual(run([s => M.flick(s, "ya", "centre"), ...mod(1)]).state.preedit, "ゃ")
})

test("゛゜小 on nothing, or on a kana with no ring, changes nothing", () => {
  const s = M.initial()
  assert.strictEqual(M.modify(s).state, s)
  assert.strictEqual(run([s => M.flick(s, "na", "centre"), s => M.modify(s)]).state.preedit, "な")
})

test("゛゜小 ends a tap cycle", () => {
  assert.strictEqual(run([s => M.tap(s, "ka", 0), s => M.modify(s), s => M.tap(s, "ka", 100)]).state.preedit, "がか")
})

test("katakana: new kana and the preedit switch; ゛゜小 keeps the script", () => {
  let r = run([s => M.flick(s, "ka", "centre"), s => M.toggleKatakana(s), s => M.flick(s, "na", "centre")])
  assert.strictEqual(r.state.preedit, "カナ")
  r = run([s => M.toggleKatakana(s), s => M.flick(s, "ha", "centre"), s => M.modify(s), s => M.modify(s)])
  assert.strictEqual(r.state.preedit, "パ")
  r = run([s => M.toggleKatakana(s), s => M.flick(s, "a", "centre"), s => M.toggleKatakana(s)])
  assert.strictEqual(r.state.preedit, "あ")
  assert.strictEqual(M.toKatakana("ー、。"), "ー、。")
})

test("backspace takes the last kana; with no preedit it goes to the app", () => {
  let r = run([s => M.flick(s, "a", "centre"), s => M.flick(s, "ka", "centre"), s => M.backspace(s)])
  assert.strictEqual(r.state.preedit, "あ")
  assert.strictEqual(M.backspace(M.initial()).key, "BackSpace")
})

test("enter commits the preedit; with none, Return goes to the app", () => {
  const r = run([s => M.flick(s, "ka", "centre"), s => M.flick(s, "na", "centre"), s => M.enter(s)])
  assert.strictEqual(r.commits, "かな")
  assert.strictEqual(r.state.preedit, "")
  assert.strictEqual(M.enter(M.initial()).key, "Return")
  assert.strictEqual(M.enter(M.initial()).commit, "")
})

test("space commits with a full-width space; a candidate replaces the preedit", () => {
  assert.strictEqual(run([s => M.flick(s, "a", "centre"), s => M.space(s)]).commits, "あ\u3000")
  assert.strictEqual(run([s => M.flick(s, "ka", "centre"), s => M.flick(s, "na", "centre"), s => M.choose(s, "仮名")]).commits, "仮名")
})

test("direction: deadzone, then the axis moved most along (y down)", () => {
  assert.strictEqual(M.direction(5, -5), "centre")
  assert.strictEqual(M.direction(-30, 4), "left")
  assert.strictEqual(M.direction(30, -10), "right")
  assert.strictEqual(M.direction(3, -40), "up")
  assert.strictEqual(M.direction(-10, 40), "down")
})

test("preview shows the kana that way, in the current script", () => {
  assert.strictEqual(M.preview(M.initial(), "sa", "right"), "せ")
  assert.strictEqual(M.preview(M.toggleKatakana(M.initial()).state, "sa", "right"), "セ")
  assert.strictEqual(M.preview(M.initial(), "wa", "down"), "")
})

test("every key on the pad but ゛゜小 has five flick slots and a cycle", () => {
  for (const row of M.ROWS) for (const key of row) {
    if (key === "mod") continue
    assert.strictEqual(M.KEYS[key].flick.length, 5, key)
    assert.ok(M.KEYS[key].cycle.length >= 5, key)
  }
})

test("a candidate for the first segment keeps the rest of the kana", () => {
  let s = M.initial()
  for (const c of "かんじにへんかん") s = Object.assign({}, s, { preedit: s.preedit + c })
  const r = M.choose(s, "漢字に", "かんじに")
  assert.strictEqual(r.commit, "漢字に")
  assert.strictEqual(r.state.preedit, "へんかん")
  // kana that isn't the preedit's start: the whole preedit goes
  assert.strictEqual(M.choose(s, "x", "へんかん").state.preedit, "")
})

test("candidates: whole best first, then the first segment's, no repeats", () => {
  const answer = { kana: "かんじにへんかん", segments: [
    { kana: "かんじに", candidates: ["漢字に", "感じに", "漢字に"] },
    { kana: "へんかん", candidates: ["変換", "返還"] }] }
  assert.deepStrictEqual(M.candidates(answer, "かんじにへんかん"),
    [["漢字に変換", "かんじにへんかん"], ["漢字に", "かんじに"], ["感じに", "かんじに"]])
  const one = { kana: "にほん", segments: [{ kana: "にほん", candidates: ["日本", "二本"] }] }
  assert.deepStrictEqual(M.candidates(one, "にほん"), [["日本", "にほん"], ["二本", "にほん"]])
  // a stale answer (the preedit moved on) or an error offers nothing
  assert.deepStrictEqual(M.candidates(one, "にほんご"), [])
  assert.deepStrictEqual(M.candidates({ error: "no anthy" }, "にほん"), [])
})

console.log("# flick-model: " + ok + " ok")
