# AES wide sync on OSSC Classic 1.8

Fresh profiles enable **AES wide sync** automatically on AV1 SCART or AV3
RGBS. The FPGA measures the source cadence and engages the digital recovery
only for a qualified 264-line signal. **AES default** returns to the ordinary
detector with the earlier AES analog settings; explicit saved choices remain
in force. Legacy profiles without the wide field are upgraded only when their
analog settings match the old AES defaults (65/3/3). Manually tuned profiles
keep their settings.

## RetroTINK reference

RetroTINK-4K introduced **Wide Tolerance** as an opt-in Video ADC setting
for difficult sources such as Neo Geo and Atari 2600/7800. Version 1.9.9.6
also changed field detection in that mode. The official 1.99.30 archive
matched the published SHA-256. Its `rt4kup.bin` has the RT4K Pro update
header and the other members are FPGA configuration files. No identifiable
Wide Tolerance function was recovered. A read-only comparison across the
public 1.0.6, 1.0.8, 1.0.9, 1.9.9.5, 1.9.9.6 and 1.99.30 archives likewise
found no recoverable sync code. NeoOSSC's implementation is derived from the
published behavior and the OSSC video path.
[RetroTINK release notes](https://retrotink-llc.github.io/firmware/4k-experimental.html)
· [Package analysis](RT4K_199300_ANALYSIS.md) · [Comparison bench](RT4K_WIDE_BINARY_PROBE.md)

## How it works

- **Analog acquisition.** The TVP7002 line-length tolerance is 96 with
  3/3 horizontal PLL coast. AES default uses 65 with the same coast.
  [TI TVP7002 data sheet](https://www.ti.com/lit/ds/symlink/tvp7002.pdf)
- **Cadence measurement.** The FPGA filters horizontal edges on the fixed
  27 MHz reference and estimates the line period with fractional precision.
  It qualifies two successive vertical periods within a quarter line of
  the measured 264-line cadence. Once it has a vertical mark, it trains
  the period away from V so one displaced H near V cannot move the
  predicted field boundary during classification. A brief vertical pulse is rejected. Two
  competing substantial vertical marks prevent initial lock.
- **Capture recovery.** The ADC pixel-clock domain rejects early H edges
  and inserts at most one successive
  missing H edge using the configured sample period. Early vertical edges
  are ignored once the 264-line cadence is established. With separated H/V
  and a 264p lock, the first valid V establishes the capture phase. Each
  subsequent real V arms the frame boundary on the 264-line H cadence.
  This keeps the image in place when V moves across H. Recovery releases
  when the next valid V edge is overdue or no qualified H edge has arrived
  for about 1.2 ms.
- **Status.** The output presents the 480p color-bar card at startup and
  on loss of sync. The acquired-input overlay shows the input and measured
  timing on an opaque black panel. **SYNC LOCKED** indicates ordinary
  acquisition. A small **AES WIDE SYNC** label appears only when the wide
  detector is locked. Its `*` suffix marks a recent recovered edge for up to
  about a second. The OSD timeout still applies.

Digital recovery is scoped to the 264-line Neo Geo cadence. The stock
detector continues in parallel so other timings can use the 1.22 selection
path. As on the standard OSSC, the video path uses line buffers and depends
on the ADC supplying a usable pixel clock. Continuous input loss returns
to the acquisition card.
Midway and Taito F3 boards may need their own measured sync qualification;
this AES detector does not claim to correct their line timing.

## Verification

`tests/sync_rtl/run_tests.py` drives the production frontend with independent
measurement and pixel clocks. It checks cold acquisition, horizontal
jitter, extra H and V edges, one missing H edge, captured H pulses per
frame, ambiguous startup V, loss, re-acquisition and switching PAL ↔ AES.
It also runs 24.000 MHz and 24.167828 MHz source clocks, changes clocks
without a menu action, and rejects extra H pulses near the top of the image.
The separated-reference regression exercises 22 cases at the two source
clocks, including delayed and advanced reference pulses, a one-line
phase shift near V, echoes and reference loss. It checks continuous lock
and 264 captured lines per image, followed by unlock and reacquisition
when the measured reference disappears and returns.
The regression also checks that loss of V cannot start a capture frame.
With Wide enabled, 262p, 263p, 265p, PAL progressive, 525i and 625i all
match the ordinary detector.

`tests/ossc122/run_rgbs_video.py` connects the frontend to the scanconverter
with the board's two line buffers. Its AES cases exercise 24 MHz and
24.167828 MHz ADC clocks with four samples per source pixel. The test
checks the 640 × 448 raster, source-pixel coordinates, frame phase and the
output of a reference TMDS encoder. It covers near-coincident H/V edges,
shifted reference pulses and echoes. A PAL/NTSC test follows the field
sequence through live input changes and can replay the same inputs on
the verified v1.22 RTL for comparison.

`tests/video_rtl/run_tests.py` checks the full 720 × 480 scanconverter
raster, the card's free-running timing during ADC strobes, and the black
status background in the production OSD. The RISC-V controller and five
RGBS input modes were exercised in the CPU bench. The official 1.22
restoration and a matching full 2 MiB image were verified in memory.
[Qualification record and test commands](OSSC18_FW122_QUALIFICATION.md)

See the [guided diagnostics build](../firmware/neoossc-v1.22/candidates/1.22n3aesw/README.md)
for the current controller, FPGA and test results. Physical cold boot, AES
acquisition, HDMI output and recovery on the OSSC 1.8 are pending. Digital
tests cannot establish analog H sync, ADC PLL stability, sampling phase or
top-of-picture geometry on a real AES.
