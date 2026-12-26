# VIDEOREF CE 1.9.6 phase and sync review

The input is the user-provided CE 1.9.6 netlist export. Its source archive
SHA-256 is `98bb3f9fdd71b48b13a2b33999e27d70d41e332bc0ff45259e353e796adcebc0`.
The extracted Verilog SHA-256 is
`62aef2f84b43a2acb8211f1446a8fef6efc31d27e1ed274ddce515a7a5b7837a`.
The netlist is a partial functional model, with unmodeled DSP and RAM blocks
and no confirmed CE board wiring. This review concerns the isolated sync
and phase paths, not a reconstruction of the VIDEOREF software.

## Findings in the isolated CE path

* A candidate H input clocks a 16-bit period counter. The candidate V input
  is extended and delayed before a field decision. A command bit selects
  a 10 or 26 cycle internal delay in the tested slice. The clock frequency
  and electrical pin mapping still need measurement on a CE board.
* The CE 1.9.6 field decision compares phase against one quarter of the
  previous H interval. This **field phase** is not the TVP7002 sampling phase
  used by Neo Auto Tune. Changing it cannot directly sharpen pixels.
* The isolated window path can advance and extend a gate around a vertical
  reference. Its pre and post widths are separately programmable in the
  netlist model. No CE menu label, output pin destination or production
  register value has been proven for those controls. Calling them the
  implementation of Wide Tolerance or Slow Lock would be premature.
* A second vertical reference path can accept a command generated reference
  after a refractory interval. It is a useful diagnostic hypothesis for
  double sync pulses, not evidence that the present OSSC needs the same gate.

The local CE replay passed 75 Z3 equivalence checks over the extracted
Boolean paths. Earlier simulation matched the isolated RTL on synthetic
264-line, 262.5-line and 312.5-line stimulus. This establishes the stated
logic on the selected slice, not performance on an AES or arcade board.

## Comparison with NeoOSSC 1.22

The current [`tvp7002_frontend.v`](../rtl/tvp7002_frontend.v) already has
separate progressive frame capture when AES Wide Sync is locked. Its
`neogeo_wide_sync` block measures qualified H at 27 MHz, applies a window
around the learned period and requires repeated vertical periods before
lock. The existing RTL test covers 24 and 24.167828 MHz AES inputs,
vertical echoes and PAL/525i/625i. The test passed on this candidate.

A proposed CE-inspired acquisition filter that ignores a second V edge
within 1.5 lines did acquire a synthetic echo one line after V. It also
locked to an injected *earlier* false edge. That counterexample could move
the video reference. This filter is **not** included in the firmware.
The CE quarter-line decision is not a suitable replacement for the
NeoOSSC sampling phase estimator. There is no verified new phase or sync
feature from this CE slice that should be added to the current LAB image.

The next useful measurement is a captured H/V trace from an actual source
that shows the defect, including the first few lines and the same source
with the defect absent. It could discriminate a misplaced V reference from
TV overscan or an input sampling issue. The 480p bottom crop reported on
the Samsung display is at the output boundary; this CE sync slice offers
no evidence of a fix for it.
