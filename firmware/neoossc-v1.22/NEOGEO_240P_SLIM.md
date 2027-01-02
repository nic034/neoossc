# NeoOSSC 1.22-n4hdr3 RGBS modes

The current source focuses on Neo Geo AES 240p RGBS. AV1 SCART and AV3 RGBS
are accepted. The Neo Geo timing selector recognizes progressive 260–266 lines at
14–17 kHz horizontal. PAL 288p selects the official progressive 1.22 timings. Confirmed interlaced modes are rejected with Progressive only. The AES
320-column mode is 384 × 264 total with 320 × 224 active at a nominal
59.60 Hz. Passthrough and Line2x–6x normally use this native mode. Line3x sampling can instead select Generic 4:3, scoped to AES Line3x.

## Retained features

- HDMI audio, OSD, LCD, IR, the progressive acquisition pattern and temporary RGB ADC/estimated TVP-input voltage readouts.
- AES standard and [AES wide sync with FPGA cadence recovery](../../docs/AES_WIDE_SYNC.md),
  304/320-pixel framing and AES timing adjustment.
- 240p passthrough and Line2x–6x. The line-multiplier menu also exposes PAL 288p
  processing. Interlaced processing is not offered in n4hdr3.
- CRT masks and A/B, scanlines, seven quick looks including LCD RGB/BGR,
  level, gamma and horizontal
  beam filtering. The analog Video LPF remains accessible.
- English-only menus; the Japanese build path was removed.
- Update support and existing profile layouts. Historical timing tables may still contain out-of-scope modes to preserve layout and serve related code.

The source retains the RGBS input menu and original Cyclone IV target. Historical
profile fields and timing-table indices preserve the layout of saved profiles.

## Qualification

The latest full FPGA/CPU build and framing, mode-engine, menu and rollback tests passed in the bench. [Current firmware and evidence](../README.md).
See the [current RGBS and hardware qualification](../../docs/OSSC18_FW122_QUALIFICATION.md),
[previous full-build evidence](../../docs/AES_ACQUISITION_METER.md).
