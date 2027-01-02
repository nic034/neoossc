# Video and emulator

Current version: [NeoOSSC 1.22-n4hdr3](../firmware/README.md). The complete FPGA and controller build passed in the bench; analog acquisition, physical HDMI and recovery remain pending. [Exact build evidence](../firmware/n4hdr3-evidence/README.md).

## Supported inputs

The current NeoOSSC source targets **OSSC Classic PCB 1.8.x** and Neo Geo
AES RGBS through AV1 SCART or AV3 RGBS. A fresh profile uses Line2x,
320 × 224 active pixels, 384 samples per line and 264 lines per frame.
The Neo Geo timing is selected for progressive 260–266-line signals at 14–17 kHz. PAL 288p uses the official progressive mode selector. Confirmed 525i/625i and HD interlaced sources return to the test pattern with **Progressive only**.
The 304-pixel framing action crops eight source pixels per side. Line2x–6x
and native 240p passthrough use AES 320-column timing by default; **Line3x sampling → Generic 4:3** is an explicit exception. The
**AES Wide Sync** menu offers AES standard and AES wide sync. Fresh
profiles start with wide sync enabled and automatic 264-line qualification;
manual sync parameters remain available. All active menu text is English. Existing saved profiles may
retain their former timing table until the AES display action or profile
reset is selected. Analog lock and display geometry need board measurements.

The acquisition pattern comes from the FPGA. After RGBS locks, the green OSD briefly shows the input, sync information, RGB ADC code swings and an approximate RGB voltage at the TVP7002 inputs. The estimate uses the active coarse/fine gains and is scene-dependent; no CSYNC voltage is measured. [Readout and interpretation](AES_ACQUISITION_METER.md)

## CRT rendering

Use **Picture → Quick looks** to choose clean pixels, arcade lines, RGB grille,
beam with grille, beam with slot mask, LCD RGB or LCD BGR. Scanline strength and mask A/B can
then be adjusted separately. **Balanced RGB** is another mask choice;
RGB-level and gamma controls are under **Color**. **Beam** applies a short
horizontally filtered history that resets at a blanking or cropped boundary.
These are NeoOSSC effects developed for the OSSC video path. The LCD
subpixel order is implemented as an OSSC mask pattern.

The lab build preserves the original integer level and gamma mapping through a LUT and pipelines the horizontal filter. It delays pixel coordinates, sync, data enable, and mask gains to match the five additional pixel clocks. Capture, external sync and HDMI timing on the physical board must still be checked. [Timing and simulation evidence](../tools/firstfit/BUILD-1.22n3r-2026-11-29.md)

## Run the emulator

Launch [NeoOSSC_Windows11.pyw](../NeoOSSC_Windows11.pyw) with Python 3.11+ and Tkinter. The fast engine uses Unicorn on x64 Windows or Linux. Select the full BIN using **Choisir la ROM**, click **OFF**, then use **M**, the arrow keys, **Enter** and **Esc**. The **?** buttons display help. The RGBS picker supplies blue or green with Neo Geo timings. Compare raw and processed previews with the same OSD. The older 1.22n3r lab BIN does **not** contain the source changes described above.

The earlier complete Quartus build passed the [AES smoke bench](../tests/aes_smoke/README.md), including the **AES wide sync** and **LCD BGR** menu actions. The latest n4hdr3 full FPGA and CPU build, container, emulated boot and menu regressions have passed. Physical HDMI and recovery remain pending. Earlier interlaced tests apply to older firmware. [Current qualification](OSSC18_FW122_QUALIFICATION.md) · [Earlier display, color and menu previews](N3AES_BUILD_AND_SMOKE_2026-12-20.md)

```sh
python NeoOSSC_Windows11.pyw --verifier-rom image.bin
python NeoOSSC_Windows11.pyw --verifier-installation image.bin --pcb classic-1.8 --firmware-installe 1.22
python tools/neoossc_qa.py performance --output validation-local/performance
python tools/neoossc_qa.py bugs --output validation-local/bugs
```

The first command checks the CPU entry point, boot and menu. The installation checker checks the file layout, CRCs and image compatibility flags. The fast emulator models peripherals and cannot establish hardware qualification. The QA runner accepts local upstream assets via `--assets` and uses a NEOSIM1 fixture for injection tests. To inspect the bundled sources and licenses, run `python NeoOSSC_Windows11.pyw --extract-sources neoossc-sources`.
