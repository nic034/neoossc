# NeoOSSC 1.22n3r progressive RGBS scope

The firmware focuses on Neo Geo and arcade 240p and 480p RGBS. AV1 SCART and AV3 RGBS are accepted. The progressive mode filter recognizes 240p at 250–270 lines and 14–17 kHz horizontal, and 480p at 515–535 lines and 29–33 kHz horizontal. It selects valid modes within the corresponding timing family. Interlace detection remains available to reject unsupported input.

## Retained features

- HDMI audio, OSD, LCD, IR, the progressive acquisition pattern and RGB ADC measurements.
- AES/CD and MVS presets, 304/320-pixel framing and CPS2 384-column sampling.
- 240p line multiplication, 480p passthrough and the inherited 480p Line2x and Line3x options, plus DTV/VESA sampling and pixel box options.
- CRT masks and A/B, scanlines, level, gamma and horizontal beam filtering. The analog Video LPF remains accessible.
- Update support and existing profile layouts. Historical timing tables may still contain out-of-scope modes to preserve layout and serve related code.

Lumacode, the latency tester, interlaced scaling and the digital Reverse LPF are removed from the active path. YPbPr, PSP 480×272 and 640×512 are outside the selected mode families. Removed feature interfaces that are retained for register compatibility are held inactive. This design keeps the original Cyclone IV target.

## Qualification

The lab candidate completed CPU and FPGA compilation, TimeQuest, image inspection and emulated CPU boot. Physical tests still need to cover both inputs, 224/240/480 active lines, DTV and VESA sampling, 240p/480p transitions, rejection of interlace, HDMI audio, OSD, and profile behavior. [Build evidence](candidates/1.22n3r/README.md) · [Hardware qualification](../../docs/BITFUNX_18_FW112_VALIDATION.md) · [Original scope and design targets](https://github.com/nic034/neoossc/blob/8afaeb416f4bc31df041f3977535294f972fbb86/firmware/neoossc-v1.22/NEOGEO_240P_SLIM.md)
