<!-- SPDX-License-Identifier: MIT -->
# WIRELESS-CHARGING-PLAN (cheetah, Pixel 7 Pro)

**Status (2026-12-18):** offline survey + dependency analysis done; no code written, no
hardware touched. Kernel branch `cheetah-integration`, tree
`~/cheetah-port/mainline/linux-omamobile` (tip `bee0cff06`). Downstream GPL reference on disk:
`/media/SteamHDDB/cheetah/cheetah-port/kernel/private/google-modules/bms/` and
`.../private/devices/google/pantah/dts/`.

Goal: charge the phone on a Qi pad. The battery, charger (MAX77759) and fuel gauge already
work over USB; wireless is the one unsupported input. This is a from-scratch mainline port —
mainline has no Qi receiver driver at all.

## 1. Hardware topology (from stock GPL DT, authoritative)

Receiver IC: **`idt,p9412`** (IDT/Renesas P9412), I²C **`hsi2c_15` @ `0x3c`**. (Earlier notes said
"P9222" — wrong; corrected.) Next to it on the same bus: an `at,24c08` EEPROM @ `0x50` that may
hold identifiers — **do not dump it.**

Source: `private/devices/google/pantah/dts/gs201-cheetah-wcharger.dtsi` (FOD/alignment tuning)
`#include`s `gs201-pantah-wcharger.dtsi` (the node). Wiring:

| Function | Pin / provider | DT prop | Notes |
|---|---|---|---|
| IRQ | SoC `gpa9-5` (QI_INT_R), EINT, pull-up | `idt,irq_gpio`, pinctrl `wc_irq` | mainline SoC pinctrl — OK |
| Enable (QI_EN_L) | SoC `gpp0-0`, active-low | `idt,gpio_wlc_en`/`idt,gpio_qien`, pinctrl `wc_en` | mainline SoC pinctrl — OK |
| **RX→charger DC switch (WLC_RX_SW_EN)** | **`s2mpg12_gpio 0`** | `idt,gpio_dc_switch` | **main-PMIC GPIO — no mainline driver yet** |
| WCIN input-limit enable | `max77759_gpio 0` | `google,wcin_inlim_en` | mainline `gpio-max77759.c` exists — OK |
| EXT_BST_EN (Granville boost) | `max777x9_gpio 4` | `idt,gpio_ben` | **TX/reverse only** — skip for RX |
| WLC_TX_SW_EN | `s2mpg12_gpio 3` | `idt,gpio_boost` | **TX/reverse only** — skip for RX |
| AP2QI_EXTBST_EN | `s2mpg12_gpio 2` | `idt,gpio_extben` | **TX/reverse only** — skip for RX |
| fuel gauge | `&google_battery` | `idt,fuel-gauge` | downstream battery driver — stub/skip |

Other: `idt,max_vout_mv = 19500`, `idt,has_wlc_dc = 1` (high-power WLC-DC 19.5 V path),
`idt,apbst_en`, `idt,tx_id_phone_type = 3`. FOD/q_value/alignment are device-class calibration
in the GPL DT (public, citable) — not per-unit.

**Input path:** the MAX77759 has a dedicated **WCIN** input for wireless (separate from CHGIN =
USB). Qi power rectified by the p9412 is routed to WCIN through the external DC switch
(`WLC_RX_SW_EN`, `s2mpg12_gpio 0`) and gated by the WCIN input-limit (`max77759_gpio 0`). So
wireless does NOT share the USB CHGIN path.

## 2. Why not drop in Google's driver

`google-modules/bms/p9221_charger.c` (8.5k lines) + `p9221_chip.c` (2.7k) matches `idt,p9412`,
but it is bound to Google's downstream BMS framework: **gvotable (116 calls)**, **logbuffer
(71)**, `google_bms`/`google_psy`/`google_dc_pps` headers, `idt,fuel-gauge = <&google_battery>`.
That whole stack interlocks with Google's charger/battery drivers, which this port does **not**
use — it uses a **mainline-native** MAX77759 charger (`CONFIG_CHARGER_MAX77759`) and the mainline
fuel gauge. Pulling gvotable+BMS in would mean porting half of Google's charging stack.

**Strategy: a small mainline-native P9412 receiver driver**, using `p9221_chip.c` only as the
register-map / bring-up-sequence reference. Target **RX (receive) first**; reverse/TX charging is
out of scope (and needs the max20339 Granville driver mainline lacks).

## 3. What exists vs what to build

Exists in mainline (good news): `gpio-max77759.c` (wcin_inlim_en), `gpio-s2mpg13.c`
(sibling pattern for the s2mpg12 driver), mainline MAX77759 charger with WCIN register knowledge,
SoC pinctrl for gpa9/gpp0.

To build:
1. **`drivers/power/supply/p9412_charger.c`** — new, mainline-native. I²C client on hsi2c_15@0x3c;
   threaded IRQ on gpa9-5; `wc_en` (gpp0-0) out of reset; read chip ID / status / Vout / Iout;
   expose `POWER_SUPPLY_TYPE_WIRELESS` psy (`online`, `voltage_now`, `current_now`); on a valid RX
   handshake, close the DC switch and enable WCIN. Register map from `p9221_chip.c` (p9412 variant).
2. **`drivers/gpio/gpio-s2mpg12.c`** — new, mirrors `gpio-s2mpg13.c` (output level + output enable;
   register base from Google's s2mpg12 header). Needed for `WLC_RX_SW_EN` (dc_switch). + DT
   `samsung,s2mpg12-gpio` node under the s2mpg12 pmic in `gs201-cheetah.dts`.
3. **`max77759_charger.c` change** — stop forcing `WCINSEL=0` ("Disable wireless charging input",
   ~line 886); allow WCIN as an input, read WCIN presence/current, and surface it as a charging
   source. Smallest viable change first; keep USB/CHGIN behaviour unchanged.
4. **DT overlay** `device/cheetah/overlays/*-wireless-charging.dtso` — p9412@3c node (reg, irq,
   enable, dc_switch, wcin_inlim_en, pinctrl), `status = "disabled"` in base + enabled by overlay
   per the one-change-per-boot rule. Config fragment: `CONFIG_CHARGER_P9412=m` (+ gpio-s2mpg12).

## 4. Open questions (resolve before/within bring-up)

- Does `WCINSEL` select WCIN-vs-CHGIN, or just mask WCIN? Need the MAX77759 CNFG_12 bit semantics
  (downstream header) to know exactly what to flip.
- Does the p9412 auto-handshake the pad and output ~5 V once enabled, so a near-minimal "enable +
  close DC switch + allow WCIN" path charges — or is an explicit RX/APBST sequence required first?
  (`p9221_chip.c` p9412 bring-up answers this.)
- Is `WLC_RX_SW_EN` really on S2MPG12 for the production 7 Pro (vs a proto wiring)? Cross-check
  `gs201-cheetah-wcharger.dtsi` vs `-proto`, and the stock `live.dts` capture.
- Confirm `max77759_gpio 0` (wcin_inlim_en) polarity/meaning in the mainline gpio-max77759.

## 5. Gated runbook (read-only first; phone is the daily driver — attended, with the user's go)

Each hardware step needs the user's explicit go; flashes re-confirmed. Log to the laptop first.

- **R1 (read-only, I²C):** with a DT node present (or a manual i2c probe), read the p9412 chip ID
  register at 0x3c on hsi2c_15 and its status. Expect: a known P9412 ID. Stop if the bus NAKs or
  the ID is unknown. No GPIO writes. *(hsi2c_15 also hosts the EEPROM @0x50 — address 0x3c only.)*
- **R2:** on a Qi pad, read p9412 RX status / Vout with the receiver enabled (wc_en asserted) but
  the DC switch still open — confirm the IC sees the pad and rectifies, with no power to the system
  yet. Rollback: de-assert wc_en.
- **S1 (first power):** close the DC switch (`WLC_RX_SW_EN`) + enable WCIN; watch for MAX77759
  WCIN current and a `wireless` psy going `online=1`, battery current going positive. Dead-man:
  arm a timer to re-open the switch. Stop on any charger fault / UFS error / thermal spike.
- **S2:** sustained-charge soak on the pad; FOD/alignment behaviour; thermals.

Rollback at every step: de-assert wc_en + open the DC switch → back to USB-only, the current
known-good state. Never write any protected/modem/PMU path. Only s2idle rules unaffected.

## 6. Risks

- The p9412 drives a 19.5 V WLC-DC path; mis-sequencing the boost/switch GPIOs could over-volt the
  input. RX-only + conservative Vout, and keep the TX/boost GPIOs (ben/boost/extben) **unasserted**.
- WCIN enablement must not regress USB/CHGIN charging (the daily-driver lifeline). Gate the change
  so CHGIN stays primary; WCIN only when USB is absent and a valid RX is present.
- max20339 (Granville) has no mainline driver; RX-only avoids needing it. Do not attempt reverse
  (TX) charging in this effort.

## 7. Upstreaming

Scope mirrors USB-OTG (#410 kernel / #1381 package): a kernel PR (new `p9412_charger`,
`gpio-s2mpg12`, max77759 WCIN change, DT) + a device-package/overlay PR. Keep RX and TX separate;
land RX only.
