# NeoOSSC

NeoOSSC is a custom firmware and development bench for **OSSC Classic PCB 1.8.x**. The current `1.22n3aes` source focuses on Neo Geo AES progressive 240p RGBS, with English-only menus. The hardware reference is a Bitfunx OSSC Classic 1.8 with stock `1.12-aud`.

## Current AES development

The source selects native 384 × 264 / 320 × 224 timing through AV1 SCART or AV3 RGBS. Passthrough and Line2x–6x use its 320-column mode. The AES sync menu has default and experimental wide tolerance settings for the TVP7002. Seven visual looks include CRT beams and LCD RGB/BGR masks. The 1.99.30 Videoref package has been [analyzed](docs/VIDEOREF_199300_ANALYSIS.md); no VIDEOREF algorithm has been claimed as recovered.

The seven host C/digital RTL checks pass. A full Quartus 24.1 Cyclone IV fit and RV32EMC build now pass, and the complete `1.22n3aes` image boots in the functional emulator. The small AES smoke bench checks display previews, sync RTL, the temporary RGB acquisition readout and menu navigation to AES wide sync and LCD BGR; the modeled TVP7002 and mask registers receive the expected values. The RBF is byte-identical to the earlier `1.22n3r` lab RBF because the new AES changes are in controller code. [Current build and smoke evidence](docs/AES_ACQUISITION_METER.md). The [stock 1.12 SD and profile preflight](docs/STOCK112_SD_COMPATIBILITY_MODEL.md) models the updater copy and blocks overwriting recognized legacy profile sectors. The resulting candidate is **not a flashable release**: physical AES lock, cold boot, HDMI output, profile migration and recovery from 1.12 remain unqualified.

## Historical 1.22n3r lab image

[Earlier 1.22n3r candidate and build evidence](firmware/neoossc-v1.22/candidates/1.22n3r/README.md) passed its own TimeQuest, CRC and emulated boot checks. It does not contain the AES-only modes, wide sync menu or LCD BGR mask described here. Use it only as a historical lab/emulator artifact; hardware migration from 1.12-aud remains unqualified.

## Build from GitHub

- **Windows 11 x64.** The [Windows Build Bench](tools/windows-build-bench/README.md) fetches GitHub `main` and builds the published AES source as a local candidate. Its output still requires physical qualification before flashing.
- **Linux or WSL2.** Build this local source with `tools/build_custom_firmware.py`, Quartus Prime Lite 24.1 and Cyclone IV support. The build applies the checked-in CRT timing patch to its isolated copy. [Build guide](firmware/neoossc-v1.22/BUILD.md)

## Firmware and emulator

Fresh settings select AV1 SCART and the native AES 240p timing. The FPGA test pattern runs during acquisition. The green lock OSD shows the input and sync information, plus a temporary [RGB ADC and estimated TVP-input voltage readout](docs/AES_ACQUISITION_METER.md). **RGBS settings** offers AES default/wide sync and analog RGB calibration. **CRT rendering** offers scanlines, mask A/B, beam with grille or slot, and LCD RGB/BGR looks. **Color** contains RGB level and gamma controls.

Open [NeoOSSC_Windows11.pyw](NeoOSSC_Windows11.pyw) with Python 3.11+ and Tkinter to inspect a local lab image. Select the image in **Choisir la ROM**, click **OFF** to power on the virtual board, and press **M** for the menu. The complete current candidate passed the functional CPU/menu emulator check; the emulator does not model analog input or a physical HDMI sink. [Emulator and video guide](docs/VIDEO_AND_EMULATOR.md)

## Tools

| Task | Tool |
|---|---|
| Fetch and build `main` under Windows and WSL2 | [Windows Build Bench](tools/windows-build-bench/README.md) |
| Back up, verify and program classic OSSC 1.8 over JTAG | [OSSC JTAG for Windows](tools/ossc-jtag/README.md) |
| Build the RISC-V CPU, FPGA bitstream and full BIN | [Linux/WSL build guide](firmware/neoossc-v1.22/BUILD.md) |
| Inspect image structure, CRCs and flash bounds | [Image checker](tools/check_update_image.py) |
| Model the stock 1.12 SD copy and profile-sector bounds | [Stock updater copy model](tools/model_stock112_sd_update.py) |
| Compare Quartus utilization and timing | [Quartus report parser](tools/quartus_resources.py), [FirstFit experiments](tools/firstfit/README.md) |
| Run emulator performance and loading regressions | [QA runner](tools/neoossc_qa.py) |
| Check AES 240p display, sync, boot and menu together | [AES smoke bench](tests/aes_smoke/README.md) |
| Review the physical 1.12-aud upgrade and recovery gates | [Bitfunx qualification](docs/BITFUNX_18_FW112_VALIDATION.md) |

[Documentation index](docs/README.md) · [Firmware references](firmware/README.md) · [License](LICENSE) · [Credits](CREDITS)
