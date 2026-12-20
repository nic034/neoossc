# Video and emulator

## Supported inputs

The current NeoOSSC source targets **OSSC Classic PCB 1.8.x** and Neo Geo
AES RGBS through AV1 SCART or AV3 RGBS. A fresh profile uses Line2x,
320 × 224 active pixels, 384 samples per line and 264 lines per frame.
The input gate accepts progressive 260–266-line signals at 14–17 kHz.
The 304-pixel framing action crops eight source pixels per side. Line2x–6x
and native 240p passthrough all select the AES 320-column timing. The
**RGBS settings** menu offers AES default and the experimental **AES wide
sync** TVP7002 line-length tolerance setting; manual sync parameters remain
available. All active menu text is English. Existing saved profiles may
retain their former timing table until the AES display action or profile
reset is selected. Analog lock and display geometry need board measurements.

The acquisition pattern comes from the FPGA. After RGBS locks, the green OSD briefly shows the input, sync information, RGB ADC code swings and an approximate RGB voltage at the TVP7002 inputs. The estimate uses the active coarse/fine gains and is scene-dependent; no CSYNC voltage is measured. [Readout and interpretation](AES_ACQUISITION_METER.md)

## CRT rendering

Use **CRT rendering** to choose clean pixels, arcade lines, RGB grille,
beam with grille, beam with slot mask, LCD RGB or LCD BGR. Scanline strength and mask A/B can
then be adjusted separately. **Balanced RGB** is another mask choice;
RGB-level and gamma controls are under **Color**. **Beam** applies a short
horizontally filtered history that resets at a blanking or cropped boundary.
These are NeoOSSC effects developed for the OSSC video path. The LCD
subpixel order follows a feature named in the RetroTINK 4K release notes,
but its implementation is an OSSC mask pattern, not a recovered shader.

The lab build preserves the original integer level and gamma mapping through a LUT and pipelines the horizontal filter. It delays pixel coordinates, sync, data enable, and mask gains to match the five additional pixel clocks. Capture, external sync and HDMI timing on the physical board must still be checked. [Timing and simulation evidence](../tools/firstfit/BUILD-1.22n3r-2026-11-29.md)

## Run the emulator

Launch [NeoOSSC_Windows11.pyw](../NeoOSSC_Windows11.pyw) with Python 3.11+ and Tkinter. The fast engine uses Unicorn on x64 Windows or Linux. Select the full BIN using **Choisir la ROM**, click **OFF**, then use **M**, the arrow keys, **Enter** and **Esc**. The **?** buttons display help. The RGBS picker supplies blue or green with Neo Geo timings. Compare raw and processed previews with the same OSD. The older 1.22n3r lab BIN does **not** contain the source changes described above.

The current `n3aes` source now passes a full Quartus/CPU build. Its FPGA RBF is byte-identical to the old `1.22n3r` lab RBF; the AES changes are in the controller. The complete candidate boots to the English Neo Geo menu in the functional emulator. Remote navigation selects **AES wide sync**, setting modeled TVP7002 register 3Dh to 96. It then selects **LCD BGR**; mask RAM holds `0x10c`, `0x20c`, `0x40c` after strength scaling, and mask enable is set. The [small AES smoke bench](../tests/aes_smoke/README.md) also produces [display, color and menu previews](N3AES_BUILD_AND_SMOKE_2026-12-20.md). These are modeled peripheral and digital video checks, not physical video evidence. The candidate is **not a flashable release**.

```sh
python NeoOSSC_Windows11.pyw --verifier-rom image.bin
python NeoOSSC_Windows11.pyw --verifier-installation image.bin --pcb classic-1.8 --firmware-installe 1.12
python tools/neoossc_qa.py performance --output validation-local/performance
python tools/neoossc_qa.py bugs --output validation-local/bugs
```

The first command checks the CPU entry point, boot and menu. The installation checker checks the file layout, CRCs and image compatibility flags. The fast emulator models peripherals and cannot establish hardware qualification. The QA runner accepts local upstream assets via `--assets` and uses a NEOSIM1 fixture for injection tests. To inspect the bundled sources and licenses, run `python NeoOSSC_Windows11.pyw --extract-sources neoossc-sources`.
