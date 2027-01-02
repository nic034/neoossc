# NeoOSSC 1.22-n4hdr3 • Neo Geo / Arcade

The latest firmware is [n4hdr3](../firmware/README.md). Its [build evidence](../firmware/n4hdr3-evidence/README.md) is separate from the historical footprint below. **Picture → Screen size → Line multiply → Line3x sampling** offers AES optimized (default) or Generic 4:3 for AES Line3x; the Arcade RGBS route is unaffected.

Local laboratory build for the OSSC Classic 1.8.x, EP4CE15E22C8. Based on
[OSSC v1.22 by marqs and contributors](https://github.com/marqs85/ossc/tree/v1.22).
NeoOSSC LCD signature by Nic034 / Delta Island. Physical qualification is pending.

## Current home menu

- **Video input** selects AV1 SCART, AV3 RGBS, progressive component routes and AV2 RGsB.
- **AES Wide Sync** selects the sync preset and strategy described below.
- **Neo Auto Tune** shows help when highlighted. Press **0** from the game to jump to Phase only.
- **Picture** groups quick looks, screen size, color, masks and scanlines. Manual AES timing is under Screen size → Line multiply.
- **Profiles** groups flash and SD load/save, input linking and reset. Saving or resetting requires a second OK. BACK cancels the pending confirmation.
- **Advanced** groups analog video, sync filters, custom masks, HDMI, audio, OSD and firmware maintenance.
- **Diagnostics → Signal Check** runs for 5, 30 or 60 seconds. The summary opens automatically. OK shows the QR. Right repeats the test. [Signal Check](SYNC_DIAGNOSTICS.md)

## What to select under AES Wide Sync

- **AES wide sync** for 264p. New settings enable Adaptive. A profile missing
  field 74 uses Fixed to retain the previous tolerance behavior.
- **AES PAL wide** explicitly selects the 312-line reference. PAL keeps the
  standard 288p geometry. A 264-line detector is not used to reconstruct PAL.
- **Arcade RGBS** selects the standard TVP preset and mode selector. It
  bypasses both the AES wide detector and forced 320-column sampling. This is
  important when a 262-line arcade signal overlaps the AES recognition range.
  Re-select the AES preset for Neo Geo. This is not board identification.
- **Wide strategy** selects Fixed, Adaptive or Slow + adaptive. The FPGA
  requires two measured vertical periods in normal mode or five in slow mode.
  The controller checks a nominal 96 tolerance with pre/post coast 3. On a
  qualifying progressive source it raises register 0x3D to 104 then 112 for
  recurring recovery or lost lock. Eight consecutive unlocked observations
  also trigger a step. Polls are at least 20 ms apart. Quiet lock reduces
  it by one step every two seconds. Manual tolerance and coast values take
  priority. The applied tolerance is included in the diagnostic capture.
- 525i, 625i and HD interlaced inputs are unsupported. The frontend keeps
  reporting field type. After the transition guard, the controller returns
  to the generator and reports **Progressive only**. Existing profile slots
  and legacy serialized timing entries are retained.

## Historical measured footprint (seed 7)

Quartus Prime Lite 24.1, seed 7, Cyclone IV E. Fitter totals include packing.

| Build | Logic elements | Free | Memory bits | RISC-V image bytes |
|---|---:|---:|---:|---:|
| [Published n3aesw diagnostic build](https://github.com/nic034/neoossc/blob/5f0be06af479d5e778d791e61e0a58c962c9dba2/firmware/neoossc-v1.22/candidates/1.22n3aesw/README.md) | 15,237 | 171 | 407,966 | 69,948 |
| n4sync with Avalon debug master removed | 14,488 | 920 | 399,710 | 70,700 |
| Progressive-only, Arcade and GCC -Oz | 14,528 | 880 | 399,710 | 70,524 |
| Static LCD player with debug UART removed and bounded CRT mask reader | 14,120 | 1,288 | 399,198 | 67,704 |
| Continuous idle LCD signature | 14,120 | 1,288 | 399,198 | 68,244 |

The idle signature adds 540 bytes of RISC-V code and data relative to the
static build. Both use the same FPGA image. The original 500 ms startup
hold is unchanged. For five seconds after a status change or menu exit
the ST7032 displays input timing or NO SYNC. Row two then scrolls
**Nic034 / Delta Island** and three spaces at a nominal 180 ms per
character. The main loop updates one window at most per iteration.
Row one keeps the input and line count. During loss of signal NO SYNC
moves beside the input name. Menu, diagnostics and the progressive-only
warning preempt the idle display. The SH1107 path does not scroll.
The [layout simulator](../tools/lcd-layout/README.txt) reproduces the
idle windows and supports editable text and menu interruption.

The default build removes the internal JTAG Avalon master and command UART.
Use --avalon-debug when building for System Console, rv-reprogram or UART
commands. The separate USB-Blaster JTAG programmer loads its own SRAM
bridge. Its physical operation with this release remains untested.

Worst constrained setup +0.153 ns and hold +0.101 ns. Quartus still reports
a 30.303 vs 37.037 ns master-period discrepancy for pclk_5x, HDMI clock
routing warnings and unused JTAG constraints. The measurements do not
establish full timing coverage or physical video quality.

## Verification and limits

Host C tests cover profiles, timing changes, tolerance, menu callbacks,
16x16 mask record validation and the QR report. Verilator covers 264p and
312p, missing H/V, extra V, loss, clock variants and recovery. Stock PAL
288p raster records match the official v1.22 source. The separate CPU
bench exercises the actual remote path and a synthetic CPS2 cadence
(8 MHz, 512 x 262, 59.6374 Hz), with generic 720x480 output. The reference
TMDS model checks digital transport. It does not measure the analog input,
TVP PLL or a real HDMI receiver. Source references include
[MAME cps2.cpp](https://github.com/mamedev/mame/blob/master/src/mame/capcom/cps2.cpp),
[cps1.h](https://github.com/mamedev/mame/blob/master/src/mame/capcom/cps1.h)
and [MiSTer Neo Geo video timing](https://github.com/MiSTer-devel/NeoGeo_MiSTer/blob/ffaab14cd6cc8683bcf88b710cb7d52934f0ec68/rtl/video/videosync.v#L131-L139).

The JTAG simulation compares 1,792 virtual pages. The CPU model checks
startup, mode selection, diagnostic QR, primary update and byte-identical
restoration to 1.22-aud with a preserved profile area. The RISC-V test tests/ossc122/run_lcd_idle.py compares a full loop
against the simulator, holds the menu open for over four seconds, checks
loss, interlace rejection and reacquisition, and optionally compares the
first complete timing display against a static build via --baseline.
Both reported the first full input timing at frame 67 in the 60 Hz
synthetic model. No physical flash, power failure, cold boot, lock, HDMI audio,
video or rollback test was performed. Keep the known working firmware.

## Neo Auto Tune

Select **Menu > Neo Auto Tune** with a detailed, stationary image.
The player now samples a full active frame into eight spatial bins. The
RISC-V searches phase on demand and validates the result before changing
the in-memory preset. Back or Menu cancels. See [Neo Auto Tune](NEO_AUTO_TUNE.md)
for the measurement, safeguards, reproducible tests and remaining limits.

The older host-only experiment in tests/neogeo_crt/auto_tune_bench.c also
tried synthetic changes in rate and framing. Those are outside the firmware
phase search.
