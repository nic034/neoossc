# Video and emulator

## Supported inputs

NeoOSSC 1.22n3r is built for **OSSC Classic PCB 1.8.x**. AV1 SCART is the default on fresh settings. AV1 and AV3 support progressive 240p and 480p RGBS. The presets in **RGBS settings** give starting points for Neo Geo AES/CD and MVS. **CPS2 384** changes the sampling to 384 columns. The 320- and 304-pixel Neo Geo framing profiles are tuned for a compatible progressive RGBS lock. Their geometry still needs comparison with a board capture.

The acquisition pattern comes from the FPGA. After RGBS locks, the green OSD shows the input, sync information and ADC peak-to-peak RGB measurements. Physical voltage measurements and the ADC values need separate calibration.

## CRT rendering

Use the English **CRT rendering** menu to adjust scanlines and compare the shadow mask in A/B. **Balanced RGB** provides RGB-level and gamma controls. **Beam** applies a short horizontally filtered history that resets at a blanking or cropped boundary. These are original NeoOSSC effects developed for the OSSC video path.

The lab build preserves the original integer level and gamma mapping through a LUT and pipelines the horizontal filter. It delays pixel coordinates, sync, data enable, and mask gains to match the five additional pixel clocks. Capture, external sync and HDMI timing on the physical board must still be checked. [Timing and simulation evidence](../tools/firstfit/BUILD-1.22n3r-2026-11-29.md)

## Run the emulator

Launch [NeoOSSC_Windows11.pyw](../NeoOSSC_Windows11.pyw) with Python 3.11+ and Tkinter. The fast engine uses Unicorn on x64 Windows or Linux. Select the full BIN using **Choisir la ROM**, click **OFF**, then use **M**, the arrow keys, **Enter** and **Esc**. The **?** buttons display help. The RGBS picker supplies blue or green with Neo Geo timings. Compare raw and processed previews with the same OSD. Supported upstream RTL co-simulation uses Verilator and a C++ compiler.

```sh
python NeoOSSC_Windows11.pyw --verifier-rom image.bin
python NeoOSSC_Windows11.pyw --verifier-installation image.bin --pcb classic-1.8 --firmware-installe 1.12
python tools/neoossc_qa.py performance --output validation-local/performance
python tools/neoossc_qa.py bugs --output validation-local/bugs
```

The first command checks the CPU entry point, boot and menu. The installation checker checks the file layout, CRCs and image compatibility flags. The fast emulator models peripherals and cannot establish hardware qualification. The QA runner accepts local upstream assets via `--assets` and uses a NEOSIM1 fixture for injection tests. To inspect the bundled sources and licenses, run `python NeoOSSC_Windows11.pyw --extract-sources neoossc-sources`.
