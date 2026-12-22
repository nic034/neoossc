# NeoOSSC

NeoOSSC is a custom firmware and development bench for **OSSC Classic PCB 1.8.x**. The hardware reference is a Bitfunx Classic 1.8 with official `1.22-aud` and an ISSI IS25LP016D flash.

## RGBS compatibility and AES development

AV1 SCART and AV3 RGBS retain the Neo Geo AES 384 × 264 / 320 × 224 timing. Passthrough and Line2x–6x use its 320-column mode. Other timings use the official 1.22 mode selector, including 288p PAL, 525i and 625i. **AES wide sync** is enabled for fresh profiles; it combines TVP7002 tolerance with automatic FPGA cadence recovery. Explicit saved choices remain in force. The 480p acquisition card shows **NO SIGNAL** until the OSSC can display the source. [AES wide sync](docs/AES_WIDE_SYNC.md) · [Video and emulator](docs/VIDEO_AND_EMULATOR.md)

Select **Menu → Diagnostics → OK** and reproduce the issue during the five-second countdown. Scan the single QR code or photograph it. If HDMI drops out, the LCD shows the same report as text. **Back** cancels the capture or closes the result. [Analyze a photo or LCD text](docs/SYNC_DIAGNOSTICS.md#analyse-sur-pc) · [Python decoder](tools/analyze_sync_qr.py)

The [compiled LAB candidate and bench results](firmware/neoossc-v1.22/candidates/1.22n3aesw/README.md) still need physical qualification of cold boot, sync acquisition, HDMI output and recovery. [OSSC 1.8 qualification](docs/OSSC18_FW122_QUALIFICATION.md)

## Historical 1.22n3r lab image

[Earlier 1.22n3r candidate and build evidence](firmware/neoossc-v1.22/candidates/1.22n3r/README.md) records the TimeQuest, CRC and emulated boot checks of a historical lab build. [Archived stock 1.12 workflow](https://github.com/nic034/neoossc/tree/neoossc-archive-stock112)

## Build from GitHub

- **Windows 11 x64.** The [Windows Build Bench](tools/windows-build-bench/README.md) fetches GitHub `main` and builds the published AES source as a local candidate. Its output still requires physical qualification before flashing.
- **Linux or WSL2.** Build this local source with `tools/build_custom_firmware.py`, Quartus Prime Lite 24.1 and Cyclone IV support. The build applies the checked-in CRT timing patch to its isolated copy. [Build guide](firmware/neoossc-v1.22/BUILD.md)

## Firmware and emulator

Fresh settings select AV1 SCART. The FPGA test pattern runs during acquisition. The black status panel shows the input, sync information and a temporary RGB ADC readout with estimated TVP input voltage. **RGBS settings** offers the AES and OSSC sync presets. **Framing / zoom** provides the 240p/288p and 480i/576i processing options. **CRT rendering** and **Color** contain the image controls. [Acquisition meter](docs/AES_ACQUISITION_METER.md)

Open [NeoOSSC_Windows11.pyw](NeoOSSC_Windows11.pyw) with Python 3.11+ and Tkinter to inspect a local lab image. Select the image in **Choisir la ROM**, click **OFF** to power on the virtual board, and press **M** for the menu. The complete current candidate passed the functional CPU/menu emulator check; the emulator does not model analog input or a physical HDMI sink. [Emulator and video guide](docs/VIDEO_AND_EMULATOR.md)

## Tools

| Task | Tool |
|---|---|
| Fetch and build `main` under Windows and WSL2 | [Windows Build Bench](tools/windows-build-bench/README.md) |
| Back up, verify and program classic OSSC 1.8 over JTAG | [OSSC JTAG for Windows](tools/ossc-jtag/README.md) |
| Build the RISC-V CPU, FPGA bitstream and full BIN | [Linux/WSL build guide](firmware/neoossc-v1.22/BUILD.md) |
| Inspect image structure, CRCs and flash bounds | [Image checker](tools/check_update_image.py) |
| Check PAL, 525i and recovery from the official 1.22 | [RGBS and recovery bench](docs/OSSC18_FW122_QUALIFICATION.md) |
| Compare Quartus utilization and timing | [Quartus report parser](tools/quartus_resources.py), [FirstFit experiments](tools/firstfit/README.md) |
| Run emulator performance and loading regressions | [QA runner](tools/neoossc_qa.py) |
| Check AES 240p display, sync, boot and menu together | [AES smoke bench](tests/aes_smoke/README.md) |

[Documentation index](docs/README.md) · [Firmware references](firmware/README.md) · [License](LICENSE) · [Credits](CREDITS)
