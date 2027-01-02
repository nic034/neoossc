# NeoOSSC 1.22-n4hdr3 — HDMI compatibility

[Latest firmware](../firmware/README.md) · [Build evidence](../firmware/n4hdr3-evidence/README.md) · [N4 diagnostic procedure](SYNC_DIAGNOSTICS.md)

The supplied stock OSSC 1.22 screenshots were reported stable on a Philips
50PUS8545/12 using HDMI RGB, Line3x Generic 4:3, HDR flag On (HLG),
Full TX setup On and Allow TVP HPLL2x On. This is a reference for comparative
testing, not proof of NeoOSSC stability. For fresh n4hdr3 settings, the
following values differ from defaults and reproduce the visible stock choices
as closely as the available menus permit:

```text
Advanced > HDMI output
Full TX setup : On (compat mode)

Advanced > Sync filters
Allow TVP HPLL2x : On (compat mode)

Picture > Screen size > Line multiply
240p/288p proc : Line3x
Line3x sampling : Generic 4:3

Advanced > Analog video
Video LPF : 16MHz (EDTV)

Video input
AV3 RGB wiring : AV1 (only when using AV3 RGBS)

Advanced > Custom masks
Shadow mask : PVM

Picture > CRT masks
Strength : 50%

Picture > Scanlines
Scanlines : On
Sl. strength : 81%
```

The latter mask and scanline options are picture preferences, not HDMI
compatibility fixes. Fresh profiles already select RGB and HLG by default;
Full TX setup and HPLL2x remain Off unless selected manually. Neo Auto Tune
does not enable, test or recommend HPLL2x. Panasonic hack is not implemented
in n4hdr3. Its stock RTL targets Line2x, not Line3x. The adaptive AES Wide Sync
strategy can change the applied tolerance from the configured 96; use Fixed
if a controlled comparison requires holding the nominal tolerance.

Change only one compatibility parameter per comparison. Keep the console,
input, HDMI cable/port and television picture settings unchanged. Note the
duration and any HDR or unsupported-format notice. Compare Signal Check N4
reports, including the output timings and EDID. A TV-side black screen is not
directly measurable by the QR. HLG and PQ request HDR signaling only; NeoOSSC
does not convert the SDR picture to HDR. Generic 4:3 does not guarantee
a standard HDMI timing or display lock.

The presence of the compiled BIN on main does not replace physical cold
boot, analog acquisition, HDMI and recovery qualification.
