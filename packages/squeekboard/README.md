<!-- SPDX-License-Identifier: MIT -->
# squeekboard (Omamobile build)

Arch Linux's squeekboard 1.43.1-6 recipe, built for aarch64 with one change:
a key can be held for its alternates. Hold `e` and `é è ê ë ē ė ę ě` come up
in a row above it; slide to one and lift the finger to type it, as on
Android. Stock squeekboard has no long press: a key types one thing.

| File | What it is |
| --- | --- |
| `PKGBUILD` | Arch Linux's `squeekboard` PKGBUILD at 1.43.1-6, changes in its header |
| `0001-data-Add-systemd-unit-file.patch`, `0002-Fix-build-with-Rust-1.98.0.patch` | Arch Linux's patches, unchanged |
| `0003-hold-a-key-for-its-alternates.patch` | The Omamobile change (below) |

## What 0003 does

A layout's button may list `alternates`, space-separated like a row:

```yaml
buttons:
    e:
        alternates: "é è ê ë"
```

- Each alternate is a button of its own: an entry in `buttons`, or a name
  that is its own text (`é`). It gets an action, keycodes and a place in the
  keymap like any button, so it types through the input method or, where
  there is none (a terminal), the virtual keyboard.
- A key with alternates types when it is released, not when it is touched.
  Held for 350 ms (`LONG_PRESS_MS` in `eek/eek-gtk-keyboard.c`), its
  alternates pop up over the row above it, each as wide as the key, centred
  on it and kept inside the keyboard; the first is picked. Sliding along the
  row picks another (with a buzz), and lifting the finger types the one
  picked. A key on the top row gets its row in its own place.
- Keys without alternates type on touch as before, and a layout without the
  field behaves exactly as with stock squeekboard.
- A shift view's alternates are its own (`E: { alternates: "É È Ê Ë" }`), and
  an alternate ends a latched shift like any letter.

The layouts `omamobile-shell` carries (`squeekboard/generate`, `HELD`) give
every Latin-script language its accented letters this way, the language's
own first: French `é è ê ë` under `e`, German `ä` under `a`. Stock
squeekboard refuses a layout with a field it doesn't know, so
`omamobile-shell` depends on `squeekboard>=1.43.1-6.1`.

`check()` runs squeekboard's tests (the new parser and placement tests
among them) and then every layout `omamobile-shell` carries through the
patched parser (`squeekboard-test-layout`).

## Dropping it

When upstream squeekboard has a long press, drop 0003 and this package, and
`squeekboard/generate` writes whatever field upstream reads.
