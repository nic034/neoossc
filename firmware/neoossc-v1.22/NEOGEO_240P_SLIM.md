# NeoOSSC 1.22n3aes RGBS modes

The current source focuses on Neo Geo AES 240p RGBS. AV1 SCART and AV3 RGBS
are accepted. The Neo Geo timing selector recognizes progressive 260–266 lines at
14–17 kHz horizontal. PAL 288p, 525i and 625i select the official 1.22 timings. The AES
320-column mode is 384 × 264 total with 320 × 224 active at a nominal
59.60 Hz. Passthrough and Line2x–6x use this native mode.

## Retained features

- HDMI audio, OSD, LCD, IR, the progressive acquisition pattern and temporary RGB ADC/estimated TVP-input voltage readouts.
- AES default and [AES wide sync with FPGA cadence recovery](../../docs/AES_WIDE_SYNC.md),
  304/320-pixel framing and AES timing adjustment.
- 240p passthrough and Line2x–6x. The line-multiplier menu also exposes PAL 288p
  processing and 480i/576i passthrough and scaling.
- CRT masks and A/B, scanlines, seven quick looks including LCD RGB/BGR,
  level, gamma and horizontal
  beam filtering. The analog Video LPF remains accessible.
- English-only menus; the Japanese build path was removed.
- Update support and existing profile layouts. Historical timing tables may still contain out-of-scope modes to preserve layout and serve related code.

The source retains the RGBS input menu and original Cyclone IV target. Historical
profile fields and timing-table indices preserve the layout of saved profiles.

## Qualification

The host tests cover the AES framing engine and the restored standard modes.
See the [current RGBS and hardware qualification](../../docs/OSSC18_FW122_QUALIFICATION.md),
[previous full-build evidence](../../docs/AES_ACQUISITION_METER.md) and [VIDEOREF analysis](../../docs/VIDEOREF_199300_ANALYSIS.md).
