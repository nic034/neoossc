# Temporary Neo Geo AES acquisition readout

Current firmware: [NeoOSSC 1.22-n4hdr3](../firmware/README.md). The December 2026 measurement below is preserved as historical evidence, not a measurement of n4hdr3.

When a supported AV1 or AV3 RGBS source locks, the English status OSD appears
for the configured status timeout (5 seconds with the current default). It
shows the input, 240p line count, horizontal and vertical rates, then one
line per RGB channel and a sync line:

| OSD label | Meaning |
| --- | --- |
| `R : ~698 mVpp` | Example estimated **observed** red peak-to-peak swing at the TVP7002 analog input. `G` and `B` use their own lines. The `~` marks an estimate. |
| `ADC 255!` | The adjacent 8-bit output-code swing for that channel over active pixels of one frame. A trailing `!` means that channel reached ADC code 0 or 255; it is not proof of analog clipping. |
| `S : 4.63 us` / `S : NO SYNC` | Example measured HSYNC pulse width or no lock. `LOCK 125 clk` alongside gives the digital lock state and raw 27 MHz clock count. `S` is a time measurement, not a voltage reading. |

The existing FPGA meter accumulates each channel's minimum and maximum over
active pixels and transfers the completed frame to the CPU. The firmware now
uses the configured TVP7002 coarse and fine gains to estimate voltage:

`mVpp ≈ (max-min)/255 × 1000 / ((0.5 + coarse/10) × (1 + fine/256))`

This follows the nominal 1 Vpp ADC full scale and gain definitions in the
[TVP7002 data sheet](https://www.ti.com/lit/ds/symlink/tvp7002.pdf),
“Electrical Characteristics” and “Programmable Gain Control.” With the OSSC's
default gains, a full 255-code swing displays
about 698 mVpp. Offset is not part of this swing calculation. The conversion
uses integer arithmetic and updates if a gain changes.

**How to interpret it:** use a Neo Geo test screen containing black and bright
R/G/B areas. Ordinary game frames may not contain the extremes, so a low
observed value alone does not mean a poor cable or console. The TVP7002 full
scale has tolerance, and the Bitfunx analog input path is not yet calibrated;
these numbers are not voltage measurements at the AES connector. The `!` flag
calls for checking gain, clamp and source content before drawing conclusions.

The sync separator exposes digital lock and timing data, but no direct
measurement of incoming CSYNC voltage. The sync threshold value shown in
settings is a **configured comparator threshold**, not a measured level.
The `S` value converts the measured HSYNC pulse count from the fixed 27 MHz
clock to microseconds, rounded to 0.01 us. This timing value does not measure
sync amplitude or waveform quality.
The status OSD and its meter stop when the menu opens or sync is lost; meter
updates do not extend the status timeout. No hardware, profile layout or menu
language change is required. Analog accuracy and display on the Bitfunx board
remain to be checked before release.

## Development verification, 20 December 2026

The earlier local `1.22n3aes` build passed Quartus 24.1 fitting and TimeQuest
for `EP4CE15E22C8` (setup +0.162 ns, hold +0.101 ns), RISC-V compilation,
container checks for the declared stock 1.12 updater, and functional emulator
boot. The FPGA RBF remained byte-identical to the previous lab build; the
readout changes are in the controller. The complete candidate's SHA-256 is
`d0045b3b06cb0b2881f9ef1e6e28f065283a2eccf064820fbe8bd06be3df4154`.

The seven C/RTL stages and RGB capture/mailbox RTL simulation passed at the
preceding meter checkpoint. The historical [AES smoke report](../validation/n3aes-stock112-protect-2026-12-20/smoke-report.json)
uses injected **digital** samples `255/128/64` and verifies the displayed
separate `R : ~698 mVpp`, `G : ~351 mVpp`, `B : ~175 mVpp` estimates and
per-channel ADC codes, `S : 4.63 us` with `LOCK 125 clk`, `S : NO SYNC`
on loss of lock, automatic status timeout, English
menu navigation, AES wide sync and LCD BGR. Inspect the modeled
[locked status](../validation/n3aes-stock112-protect-2026-12-20/rgb-sync-status.png),
[no-sync status](../validation/n3aes-stock112-protect-2026-12-20/no-sync-status.png) and
[English menu preview](../validation/n3aes-stock112-protect-2026-12-20/menu_preview.png).
The [full build report](../validation/n3aes-stock112-protect-2026-12-20/build.json) has
its phase logs alongside it. The prior
[seven-stage report](../validation/n3aes-meter-2026-12-20/bug-bench.json) and
[RGB meter RTL log](../validation/n3aes-meter-2026-12-20/rgb-meter-rtl.log)
cover the unchanged rendering and capture logic.
The [stock 1.12 SD and profile preflight](STOCK112_SD_COMPATIBILITY_MODEL.md)
records separate modeled copy and legacy-sector guard checks on this same BIN.
The candidate is kept out of the repository; `flash_release_allowed` remains
false until physical qualification and recovery from 1.12-aud are established.
