# NeoOSSC 1.22-n4hdr3 LAB — features and development history

Current firmware: [1.22-n4hdr3](../firmware/README.md). [Exact build and regression results](../firmware/n4hdr3-evidence/README.md). The earlier dated measurements below remain historical; they are not results for the latest BIN.

Engineering build for the OSSC Classic PCB 1.8 with EP4CE15E22C8. Based on
[upstream v1.22](https://github.com/marqs85/ossc/tree/v1.22).
Cold boot, input acquisition, analog audio, HDMI and return to 1.22-aud on
a physical board are **unqualified**. See [the qualification plan](OSSC18_FW122_QUALIFICATION.md).
The bench never programs a user's flash.

## Menu and startup

* Open the full main menu to see the Delta Island emblem and name below
  the first column. Both disappear during diagnostics. The lower help
  box now displays the top half of its first line on both sides.
* Fresh settings select AV1 SCART and adaptive AES Wide Sync for 264p.
  Select AES PAL wide explicitly for 312p. Saved choices take precedence.
* **Advanced → OSD and remote → Info bubble time** defaults to **5s**.
* **Advanced → OSD and remote → Delta saver 60s** defaults to **On**.
  With no detected signal, or while the test pattern is idle, an enlarged
  Delta Island logo bounces around the output after 60 seconds. A signal
  returning, opening the menu, or any button/remote event hides it at once
  and restarts the delay. The saver never changes the video timing.
  The compact alert revision keeps the technical status in the upper
  panel and displays a separate blue warning for three seconds at most
  once per boot. Press **0** for Neo Auto Tune. Pause the source on a
  detailed scene before starting the manual scan. **Off** disables both.
* The passive check holds sampling fixed for up to seven frames. The
  meter observes center, early, late, center, late, early, center.
  Each half of the image has four counters. Reject a repeat with over
  1% summed absolute variation in either half, including any pair of
  center frames. A loss of Wide Sync lock or recovery flag during
  capture invalidates an otherwise actionable result.
* **Line2x** describes output scaling. The firmware uses the actual ADC
  clocks per source pixel (H_SKIP + 1). The simulated 264p Neo Geo preset
  uses four. At two, early and late land at the same alternative phase
  on adjacent pixels. A stronger center is at most **Limited (2x)**.
  At higher factors **Local peak** requires both neighbors to be
  weaker and balanced on both halves in both passes. Neither verdict
  confirms a calibration. Ambiguous results show **Inconclusive**.
* A recommendation requires the same alternative to beat the strongest
  center by more than 6.25% on both halves in both passes. At two samples
  per pixel both alternatives must agree within 6.25% of the weakest
  center as well. Signal Check marks local or limited evidence with a dash.
  Only a successful, accepted manual scan on the current stable RGBS
  acquisition earns **Scan passed** and a heart. A profile alone cannot.
* Only **Phase offset?** can trigger the new warning. It requires the
  unconfirmed default phase, stable measurements and a locked source.
  With Wide Sync enabled the lock must be active without a recovery flag.
  Loss of signal or opening a menu dismisses it. Reacquisition can still
  refresh the small status without repeating the warning. No flash write
  is made by the passive check. See [Neo Auto Tune](NEO_AUTO_TUNE.md).
* Manual phase changes and accepted tune results, including phase 16,
  are marked per video mode with the input and phase. A profile stores
  one such mark per mode when saved. Legacy profiles with a non-default
  phase are treated as adjusted. Changing a cable cannot be detected.
* **Profiles → Boot last save** defaults to **On**. OK toggles and writes
  the preference. After a successful save, startup prefers that internal
  slot or SD profile. Off uses the global profile. Merely loading a slot
  does not replace the last-save pointer. Missing or rejected profiles
  fall back to the global slot and then defaults.
* The controller compares internal saves against readback and skips the
  erase when the record is already identical. Flash and SD profile readers
  validate the item layout before changing live settings. SD loads also
  require a successful close. SD saves check writes and close. Existing
  profiles keep their original record format and version.
  The new init items are 14 and 15. Profile items 75 and 76 hold phase
  marks and the meter switch. Reserved fields keep the earlier layout.
  Existing stock 1.12 sectors recognized by the guard remain protected.
* **Picture → Screen size → 480p screen fit** positions a full 448-line
  Line2x picture within a 480-line output. Center, up 8 and up 16 use
  top/bottom black margins of 16/16, 8/24 and 0/32. The option survives a
  profile save. It shows a live preview and asks for five-second confirmation
  when leaving **Screen size**. It keeps the original pixel scale. Profile
  item 77 stores it.
* **Frame adjust** adds a transient colored alignment grid and stores six
  position/edge controls in profile items 78–83. Red marks the transmitted
  raster, yellow the picture window and cyan the quarter grid. Edges crop
  independently without pixel scaling. Vertical movement keeps the memory
  reads aligned to the source even when the HDMI raster has black margins.
  Moving a window beyond the raster clips that part of the picture. The
  color grid can help distinguish a raster edge from a display's overscan.
  Leaving **Frame adjust** with **Back**, or closing the menu with **Menu**,
  displays **Keep framing?**. **OK** keeps the live preview. **Back** or a
  five-second timeout restores the previous size and position. Save the
  profile to keep confirmed settings across restarts.

## Stereo overlay on AV1

**Advanced → Audio → L/R meter → AV1 OUT > AV3**. Default **Off**.
Save the profile to retain the selection. This is a relative input
activity display with a falling peak marker. It is not a calibrated VU
or true-peak meter and cannot detect clipping reliably.

On the [reference 1.8 schematic, sheets 2 and 4](https://github.com/marqs85/ossc_pcb/blob/v1.8/doc/ossc_board.pdf),
the I²S lines run from U8 to U3 without the FPGA. The
[PCM1862 data sheet, table 36](https://www.ti.com/lit/ds/symlink/pcm1862.pdf)
forbids selecting a primary ADC input on the secondary ADC. For a board
with the same wiring, mute audio before connecting a 3.5 mm stereo TRS
patch cable from the switchable jack set to **AV1 OUT** to the dedicated
**AV3 IN** jack. The two jacks must be available. Never join two outputs.
Check the labels on clones. Leave the feature off unless the routing is confirmed.

The controller checks for AV1 audio on channels 4L/R and alternates the
secondary ADC between 2L/R. It reads latched signed high-pass samples
through registers 0x58–0x5A (tables 97–99). The meter sees whatever is
plugged into AV3, before HDMI volume, mono or swap settings. There is no
cable detection. Sparse sampling can miss transients, alias tones and
show noise on an open jack. Verification of gain, settling and cross-talk
requires real audio on the target board. The samples in the regression
test are injected into the bus model, never generated by the firmware.

The display uses 15 segments per channel, above the picture at the right,
with a 12-pixel right margin at 320 columns. The menu, status bubble and
diagnostic tiles take priority. Off leaves the secondary ADC idle.
Changing inputs releases that ADC before routing AV3 to the primary ADC.
The overlay hides after a missing data-ready response.

## Other changes relative to stock

**Advanced → HDMI output → Gen Lock Line2x** defaults to **Off**. It is saved
with the profile and applies to progressive 240p and 288p RGBS in Line2x.
Use it if the input stays locked but small recurring phase shifts cause HDMI
resynchronizations. The scanconverter waits for two consecutive references
with the same direction of error, then trims the last blank line by eight
pixel clocks. The input detector, HDMI pixel clock and active raster keep
their existing timings. The adjustment uses the existing two line buffers.
An error outside the original capture window triggers the normal resync.

The RGBS test with `--genlock` exercises both trim directions, missing and
duplicate references, a large phase jump and the 240p and 288p rasters.

The progressive build restores YPbPr on AV1/2/3 and RGsB on AV2.
Use **Video input** or remote 7, 2, 9 for component, 5 for AV2 RGsB,
1 for AV1 RGBS and 6 for AV3 RGBS. The RGBS tuning path does not run
on component. The N2 code records the connector, not the color encoding.

**Advanced → HDMI output → HDMI HDR flag** (n4hdr1) offers Off (SDR),
HLG (HDR compat), or PQ compat (HDR). HLG is requested by default, using CTA-861
EOTF 3 like stock 1.22 with its HDR flag enabled; PQ requests EOTF 2.
The IT6613 sends metadata only. RGB samples remain SDR, 8-bit, and are not
converted to HLG, ST 2084, or BT.2020. A display may switch picture modes,
change its brightness or briefly blank on a selection change. Disable the
flag if it causes incompatibility. DVI never requests an HDR packet.
The flag stays selected across acquisition changes and is reapplied only
when it changes or when the transmitter is actually initialized. Profile
item 86 preserves the new setting; retired stock items are not reused.

**Advanced → HDMI output → Full TX setup** and **Advanced → Sync filters →
Allow TVP HPLL2x** are independently selectable compatibility settings (Off by
default for fresh profiles; saved settings are respected). Full TX setup
forces complete HDMI TX setup on a video mode change; TVP HPLL2x allows
internal ADC horizontal PLL doubling below 50 MHz. The on-screen suffix
`(compat mode)` is shortened to fit the 16-character columns. Neither
option guarantees that a given display will sustain lock. Neo Auto Tune never tests, changes or recommends HPLL2x.

**Picture → Screen size → Line multiply → Line3x sampling** (n4hdr2)
selects AES optimized (default) or the stock Generic 4:3 Line3x timing
only for detected AES-family RGBS. The new profile field is item 87; absent
or invalid values select AES optimized. In Line3x the same five-second confirmation
mechanism rolls back on source loss, timeout or Back. No change is made to other
line multipliers or the normal arcade route. Generic sampling does not supply the
320/384-column data required by Neo Auto Tune phase scanning. This is a timing
compatibility choice, not a guarantee of HDMI lock.

The idle Delta logo (n4hdr3) triples both dimensions, using the existing
alert-coordinate constant multiplier in the FPGA. The 60 s trigger and
approximate physical movement speed are retained. The position is bounded
for each output size, and an active saver remains active across timer rebase.
The main-menu Delta badge is unaffected.

Interlaced modes, Lumacode, reverse LPF, BFI, latency testing, alternating
scanlines and Panasonic Hack are outside this build. Retired controls are
removed or reserved in profile storage. The existing VGA/HD timing tables
remain. The compact CPU build already omits the Avalon debug master and
debug UART. The Ibex debug slave remains mapped for halt and exception
entry. Its aggregate resource count is not a prediction of obtainable
LE savings. Removing it requires a separate reset and exception test.

## Timing caveat

The same Quartus warning 332056 also appeared before adding the overlay.
The pclk_5x timing model uses a 30.303 ns reference while the static
PLL setting specifies 37.037 ns. The SDC models a 33 MHz input for
the 5x output, while the initial PLL runs from 27 MHz. The reported
slack applies to those constraints. Line5x and HDMI lock after a real
mode change still require hardware testing. No constraint was relaxed.

## Reproduce the checks

Use the repository firmware builder with Quartus Lite 24.1 and the compact
CPU configuration. Point FW at the candidate and OUT at an empty working
directory. The Python guest needs Unicorn, Pillow and the dependencies in
the bench documentation. Pixel checks use Verilator and a C++ compiler.

```sh
python3 tests/neo_tune/menu.py "$FW" "$OUT/menu"
python3 tests/ossc122/check_help.py "$OUT/menu" "$OUT/rtl"
python3 tests/neo_tune/stereo.py "$FW" "$OUT/audio"
python3 tests/neo_tune/run.py
python3 tests/neo_tune/status.py "$FW" "$OUT/status"
python3 tests/neo_tune/confidence.py "$FW" "$OUT/confidence"
python3 tests/neo_tune/startup.py "$FW" "$OUT/startup"
python3 tests/neo_tune/saved_phase.py "$FW" "$OUT/saved"
python3 tests/neo_tune/component.py "$FW" "$OUT/inputs"
python3 tests/neo_tune/signal_check.py "$FW" "$OUT/signal" 5 30 60
python3 tests/ossc122/run_diagnostic_qr.py "$FW" "$OUT/qr"
```

For archived n4syncu builds predating the confidence change, append
`--legacy` to the status.py command. The confidence test requires this
revision.

The game background is a MAME frame. Timing, lock state and level samples
come from test fixtures. The result screen is generated by the guest and
the OSD circuit. No game ROM or backup is included in the repository.

## Compact alert revision (local engineering build)

The card is centered in the active picture. The register at word 0xF5
sets the split and origin in scaled font pixels. Rows 16–20 of font RAM
are shared with the menu. At 640×448 the card measures 408×144 pixels.
On short outputs, the status moves up during the warning to keep the
text clear. Simulated centers were within one output pixel per axis
at 12 sizes from 320×224 through 1920×1080.
Build both the CPU and FPGA. The EP4CE15E22C8 build with seed 17 uses
14,837 of 15,408 logic elements. Worst setup and hold slack are
+0.080 ns and +0.101 ns. The existing Line5x warning still applies.
This local revision has not been qualified on hardware.

## Audit LAB

The audit corrects vertical framing in the two-line buffer, applies live
framing edits without reprogramming the ADC, and validates profile reads
before applying settings. It also shortens the critical paths in Wide
Sync, scan conversion, and the Auto Tune measurement path.

Quartus Lite 24.1 on EP4CE15E22C8 with seed 17 fitted 14,957 of 15,408
logic elements and 53 of 56 M9Ks, with setup slack of +0.006 ns and hold
slack of +0.101 ns. The complete LAB image booted in the RISC-V emulator.
The video bench checked six 480p windows pixel for pixel and matched the
official v1.22 PAL 288p result. The image passed the OSSC JTAG rc6 reader
and offline write simulation. The official v1.22 SD reader accepted the
image at 8 KiB allocation units on FAT32 and exFAT in the host bench.

The SHA-256 of the tested 418,316-byte image is
`ee86edb76ba3aadf07c9bf52db883b4971816746d706d763382ecb9994f1ee30`.
The setup margin is narrow and physical qualification remains pending.

## Delta saver and HDMI/EDID LAB candidate (2026-12-26)

The historical 422,848-byte `.bin` (422,336-byte payload) is the
[2026-12-26 LAB candidate](https://github.com/nic034/neoossc/blob/5f0be06af479d5e778d791e61e0a58c962c9dba2/firmware/neoossc-v1.22/candidates/1.22n4syncu/20261226-182133Z/README.md), SHA-256
`3e31bed9d3a8b3b4e7b2a19d761eeea6bdfaf681ca2d809b46825bce0f8d4884`.
It includes the Delta Island idle saver, HDMI/EDID page, Arcade beam preset,
and a guard against invalid SCART field timing before LPF/mode divisions.
The FPGA fits 14,906 / 15,408 logic elements and 53 / 56 M9Ks, with
TimeQuest setup slack +0.068 ns and hold slack +0.101 ns. The image passed
the linked RISC-V boot/menu bench, container preflight, OSD alert/logo
tests, and the pixel-level video RTL bench. Physical cold boot, HDMI,
analog acquisition and recovery remain unqualified for this candidate.
The newer HDMI colorimetry patch selects BT.601 in 480p and BT.709 for
outputs with at least 720 active lines when HDMI YCbCr444 is selected.
**Advanced → HDMI output → YCbCr matrix** offers Auto (default), BT.601
and BT.709. The IT6613 RGB-to-YCbCr matrix and its AVI InfoFrame now use
the same value; changing the option reinitializes the HDMI transmitter.
RGB and DVI output remain independent. This is a color correction, not a
standard-timing 720p conversion or a fix for intermittent HDMI drops.
The unmodified 2026-12-27 LAB image still uses BT.601 for HD; do not
attribute the source patch to that binary. CPS2 requires the Arcade RGBS
mode to avoid AES presets.

## Infos menu (local LAB work)

Open **Diagnostics → Infos** from the home menu. Left and right move between
five pages, OK refreshes the selected page, and Back returns to Diagnostics.
The first two pages refresh from a short rolling window of front-end sync readings.
The HDMI page reads the display EDID on entry or OK only.

- **AV1 / SCART:** selected input, front-end route, lock, measured field
  height/rate, and configured sampling phase, sample count and video LPF.
- **Sync / quality:** measured field and line rates, sync pulse width,
  Wide Sync lock, observed drops and an advisory Auto Tune hint. A short
  window without enough valid samples reports `Collecting`.
- **HDMI output / EDID:** configured transmitter mode and audio request,
  current output raster/rate and advertised display capabilities. EDID is
  sink data, not a measurement of actual received picture or sound.
- **System / audio:** firmware and selected profile, detected audio ADC,
  configured HDMI audio rate, input, and free logic elements as a count and
  a percentage of FPGA capacity. The logic counts come from the Quartus fit
  used to package that image.
- **Credits:** original OSSC author and source, NeoOSSC author and fork,
  [Nic034 on X](https://x.com/nic0344), Delta Island forum, and the
  project's license.

The Quick looks menu places **Arcade lines** next to **Arcade beam**. These
are distinct existing presets: the latter selects the beam scanline curve.
This changes navigation only; it does not change the preset algorithms.
The audit also keeps border color/level in **Picture → Screen size → Visible
area**, mask strength in **Picture → CRT masks**, and HDMI/EDID in **Infos**.
The duplicate entries in **Advanced → Custom masks** and **Advanced** are
removed. All affected profile fields and their saved values are unchanged.

## Original n4syncu candidate identification

Quartus Lite 24.1, seed 13, EP4CE15E22C8. The build uses 14,694 of
15,408 logic elements and 53 of 56 M9Ks. Worst reported setup slack
is +0.167 ns and hold slack is +0.101 ns.
The remaining debug module accounts for 92 combinational functions
and 11 dedicated registers in the fitter hierarchy.

The update targets the primary slot. SHA-256 of the entire 414,428-byte file is
`46782b56ad9a1213be6f1c0ed8a539561b5fd9ccfc379f905bab211b578cb429`. See the [fit, timing and simulation evidence](https://github.com/nic034/neoossc/tree/5f0be06af479d5e778d791e61e0a58c962c9dba2/firmware/neoossc-v1.22/candidates/1.22n4syncu).
