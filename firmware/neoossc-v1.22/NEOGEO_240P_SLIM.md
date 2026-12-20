# NeoOSSC 1.22n3aes 240p scope

The current source focuses on Neo Geo AES 240p RGBS. AV1 SCART and AV3 RGBS
are accepted. The progressive mode filter recognizes 260–266 lines at
14–17 kHz horizontal. Interlace and 480p **input** are rejected. Its default
320-column mode is 384 × 264 total with 320 × 224 active at a nominal
59.60 Hz. Passthrough and Line2x–6x use this native mode.

## Retained features

- HDMI audio, OSD, LCD, IR, the progressive acquisition pattern and temporary RGB ADC/estimated TVP-input voltage readouts.
- AES default and experimental AES wide sync (TVP7002 tolerance 65 and 96,
  respectively), 304/320-pixel framing and AES timing adjustment.
- 240p passthrough and Line2x–6x. A 480p **output** from 240p Line2x remains
  valid; 480p source sampling and CPS2 sampling are outside this scope.
- CRT masks and A/B, scanlines, seven quick looks including LCD RGB/BGR,
  level, gamma and horizontal
  beam filtering. The analog Video LPF remains accessible.
- English-only menus; the Japanese build path was removed.
- Update support and existing profile layouts. Historical timing tables may still contain out-of-scope modes to preserve layout and serve related code.

Lumacode, the latency tester, interlaced scaling and the digital Reverse LPF
are removed from the active path. 288p, 480p input, YPbPr, PSP 480×272 and
640×512 are outside the selected mode family. Historical fields and timing
table slots remain for profile layout compatibility. This source keeps the
original Cyclone IV target; it does not import Cyclone V configuration bits.

## Qualification

The seven host C/digital RTL stages pass, including the production menu
callbacks and simulated AES acquisition. A complete Quartus 24.1 FPGA and
RISC-V CPU build passes fitter, TimeQuest, container checks and functional
emulator boot. The AES smoke bench passes display previews, sync RTL, and
menu navigation to AES wide sync and LCD BGR. The current RBF is identical
to the prior [1.22n3r lab RBF](candidates/1.22n3r/README.md); the AES changes
are in the controller. Analog and HDMI tests on the Bitfunx board remain
pending. These digital results cannot qualify flash from the installed 1.12.
See [current build evidence](../../docs/AES_ACQUISITION_METER.md),
[VIDEOREF analysis](../../docs/VIDEOREF_199300_ANALYSIS.md) and
[hardware qualification](../../docs/BITFUNX_18_FW112_VALIDATION.md).
