#!/bin/bash
# SPDX-License-Identifier: MIT
# omamobile-keyboard-languages against a fake gsettings: the list it gives
# the language sheet (each layout's own name, xkeyboard-config's for one it
# doesn't know, sorted; the shell language's layouts first among those to
# add), and that set moves a layout to the front
# as squeekboard's own popover does (src/popover.rs, set_layout), adds one
# that isn't there, add appends without switching, and remove never takes
# the last one.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
mkdir -p "$t/fakes" "$t/keyboards"
cat >"$t/fakes/gsettings" <<'SH'
#!/bin/bash
[[ $2 == org.gnome.desktop.input-sources && $3 == sources ]] || exit 1
case $1 in
  get) cat "$T/sources" ;;
  set) printf '%s\n' "$4" >"$T/sources" ;;
  *) exit 1 ;;
esac
SH
chmod +x "$t/fakes/gsettings"
cat >"$t/evdev.xml" <<'XML'
<?xml version="1.0" encoding="UTF-8"?>
<xkbConfigRegistry version="1.1">
  <layoutList>
    <layout><configItem><name>us</name><description>English (US)</description></configItem>
      <variantList><variant><configItem><name>colemak</name><description>English (Colemak)</description></configItem></variant></variantList>
    </layout>
    <layout><configItem><name>de</name><description>German</description></configItem></layout>
    <layout><configItem><name>fr</name><description>French</description></configItem></layout>
    <layout><configItem><name>zz</name><description>Testish</description></configItem></layout>
  </layoutList>
</xkbConfigRegistry>
XML
for f in us us_wide de de_wide fr fr_wide us+colemak us+colemak_wide zz zz_wide ca ca_wide; do : >"$t/keyboards/$f.yaml"; done
langs() { env T="$t" PATH="$t/fakes:$PATH" OMAMOBILE_XKB_RULES="$t/evdev.xml" OMAMOBILE_KEYBOARDS_DIR="$t/keyboards" \
  OMAMOBILE_LANGUAGE_FILE="$t/language" python3 -B bin/omamobile-keyboard-languages "$@"; }
sources() { cat "$t/sources"; }

echo "[('xkb', 'us'), ('xkb', 'de')]" >"$t/sources"
langs list | python3 -c '
import json, sys
d = json.load(sys.stdin)
assert d["current"] == "us", d
assert d["configured"] == 2, d
assert [(r["name"], r["label"]) for r in d["sources"]] == [("de", "Deutsch"), ("us", "English (US)")], d
assert [(r["name"], r["label"]) for r in d["available"]] == [
    ("us+colemak", "English (Colemak)"), ("fr", "Français"), ("ca", "Français (Canada)"), ("zz", "Testish")], d
assert not any(r["suggested"] for r in d["available"]), d
' || fail "list: own names (English for an unknown one), sorted, the current one, the layouts to add"
pass "the list names each language in its own language"

echo fr >"$t/language"
langs list | python3 -c '
import json, sys
d = json.load(sys.stdin)
assert [(r["name"], r["suggested"]) for r in d["available"]] == [
    ("fr", True), ("ca", True), ("us+colemak", False), ("zz", False)], d
' || fail "the shell in French: French layouts first, in SUGGEST order"
echo fr-CA >"$t/language"
langs list | python3 -c '
import json, sys
d = json.load(sys.stdin)
assert [r["name"] for r in d["available"]][:2] == ["fr", "ca"], d
' || fail "a regional code falls back to its base language"
echo ko >"$t/language"
langs list | python3 -c '
import json, sys
d = json.load(sys.stdin)
assert not any(r["suggested"] for r in d["available"]), d
' || fail "a language with no layout suggests nothing"
rm "$t/language"
pass "the layouts for the shell's language come first"

langs set de
[[ $(sources) == "[('xkb', 'de'), ('xkb', 'us')]" ]] || fail "set moves the layout to the front: $(sources)"
langs set fr
[[ $(sources) == "[('xkb', 'fr'), ('xkb', 'de'), ('xkb', 'us')]" ]] || fail "set adds a new layout at the front: $(sources)"
langs remove de
[[ $(sources) == "[('xkb', 'fr'), ('xkb', 'us')]" ]] || fail "remove keeps the order of the rest: $(sources)"
pass "set and remove change sources as squeekboard's popover does"

echo "[('xkb', 'fr')]" >"$t/sources"
langs remove fr 2>/dev/null && fail "remove refuses the last language"
[[ $(sources) == "[('xkb', 'fr')]" ]] || fail "the last language stays"
echo "@a(ss) []" >"$t/sources"
langs list | python3 -c '
import json, sys
d = json.load(sys.stdin)
assert d["current"] == "us" and d["configured"] == 0 and [r["name"] for r in d["sources"]] == ["us"], d
' || fail "no sources: squeekboard's fallback, English (US)"
langs set de
[[ $(sources) == "[('xkb', 'de'), ('xkb', 'us')]" ]] || fail "adding to no sources keeps the fallback: $(sources)"
pass "the last language stays, and no sources means English (US)"

echo "[('xkb', 'de'), ('xkb', 'us')]" >"$t/sources"
langs add fr
[[ $(sources) == "[('xkb', 'de'), ('xkb', 'us'), ('xkb', 'fr')]" ]] || fail "add appends and keeps the current one first: $(sources)"
echo "[('xkb', 'de'), ('xkb', 'us')]" >"$t/sources"; touch -d 2000-01-01 "$t/sources"
langs add us
[[ $(sources) == "[('xkb', 'de'), ('xkb', 'us')]" && $(stat -c %Y "$t/sources") == $(date -d 2000-01-01 +%s) ]] || fail "add of a listed layout writes nothing: $(sources)"
echo "@a(ss) []" >"$t/sources"
langs add de
[[ $(sources) == "[('xkb', 'us'), ('xkb', 'de')]" ]] || fail "add to no sources keeps the fallback first: $(sources)"
echo "@a(ss) []" >"$t/sources"
langs add us
[[ $(sources) == "@a(ss) []" ]] || fail "add of the fallback to no sources writes nothing: $(sources)"
langs add 2>/dev/null && fail "add needs a name"
langs add -x 2>/dev/null && fail "add refuses an option-like name"
langs bogus 2>/dev/null && fail "an unknown command is refused"
pass "add appends without switching, writes nothing when present"

# Every layout the keyboard carries has its own name, and every suggestion
# is a layout it carries (a new upstream layout, or a typo, shows here)
python3 -B - <<'PY' || fail "ENDONYMS and SUGGEST match squeekboard/keyboards/"
import glob, importlib.machinery, importlib.util, os
loader = importlib.machinery.SourceFileLoader("kl", "bin/omamobile-keyboard-languages")
spec = importlib.util.spec_from_loader("kl", loader); m = importlib.util.module_from_spec(spec); loader.exec_module(m)
have = {os.path.basename(p)[:-5] for p in glob.glob("squeekboard/keyboards/*.yaml") if not p.endswith("_wide.yaml")}
missing = sorted(have - set(m.ENDONYMS))
assert not missing, "no own name for %s" % missing
stray = sorted({n for v in m.SUGGEST.values() for n in v} - have)
assert not stray, "suggested but not carried: %s" % stray
PY
pass "each carried layout has its own name; suggestions are carried layouts"
