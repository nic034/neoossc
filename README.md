# NeoOSSC

NeoOSSC is a custom firmware and development bench for **OSSC Classic PCB 1.8.x**. The hardware reference is a Bitfunx Classic 1.8 with official `1.22-aud` and an ISSI IS25LP016D flash.

## RGBS compatibility and AES development

[Neo Geo / Arcade 1.22n4sync](docs/NEO_ARCADE.md) targets progressive RGBS on AV1 and AV3. Fresh settings enable Adaptive AES wide sync for 264p. Choose **AES PAL wide** for 312p or **Arcade RGBS** to bypass the forced Neo Geo 320-column mode. Interlaced inputs return to the generator with a **Progressive only** message. [LCD layout simulator](tools/lcd-layout/README.txt)

[1.22-n4syncu LAB](docs/NEO_SYNCU_LAB.md) adds the Delta Island menu, a three-second phase reminder, last-save startup, progressive component inputs and an optional AV1 stereo display. The audio display requires an AV1 OUT to AV3 IN patch cable. Hardware qualification is pending.

The [1.22-n4synct LAB changes](docs/NEO_AUTO_TUNE.md) add RGB contrast measurements and a five-second **Resolution** trial via the LM key. The initial Neo Geo phase remains 16/31. Run **Neo Auto Tune → Phase only** on a paused detailed scene for your own console. Physical qualification is pending.

Latest dated LAB image: [1.22-n4syncu candidate and checks](firmware/neoossc-v1.22/candidates/1.22n4syncu/20261226-195123Z/README.md).

**CRT rendering → Quick looks** now includes **Arcade beam**, using the existing scanline engine without an RGB mask. The current **PQ signal test** sends an experimental HDMI InfoFrame; it does not convert the picture to HDR10.

**Infos → HDMI output / EDID** shows the current HDMI settings and the display's advertised EDID capabilities. Use Left and Right for the other information pages, OK to reread the display, and Back to return to the menu. The page reports software configuration and sink capabilities, not measurements from an HDMI analyzer.

The earlier [1.22-n4syncm LAB notes](firmware/neoossc-v1.22/candidates/1.22n4syncm/README.md) cover the previous menu and tests. **AES Wide Sync** and **Neo Auto Tune** are on the home screen. Press **0** with the menu closed for a shortcut to phase adjustment. Pause on a detailed scene in an optimized 320- or 384-column progressive mode. The controller checks up to 26 frames before changing the phase in RAM. Back or Menu cancels. [How the phase search works](docs/NEO_AUTO_TUNE.md) · [1.22n4sync LAB results and image identification](firmware/neoossc-v1.22/candidates/1.22n4sync/README.md)

Select **Menu → Diagnostics**. Choose 5, 30 or 60 seconds with Left and Right. Press OK and reproduce the issue. Signal Check shows the result automatically. Right repeats the test. OK displays the QR code. If HDMI drops out, the LCD shows the same report as text. **Back** cancels the capture or closes the result. [Analyze a photo or LCD text](docs/SYNC_DIAGNOSTICS.md#analyse-sur-pc) · [Python decoder](tools/analyze_sync_qr.py)

The previous [compiled LAB candidate and bench results](firmware/neoossc-v1.22/candidates/1.22n3aesw/README.md) still need physical qualification of cold boot, sync acquisition, HDMI output and recovery. [OSSC 1.8 qualification](docs/OSSC18_FW122_QUALIFICATION.md)

## Historical 1.22n3r lab image

[Earlier 1.22n3r candidate and build evidence](firmware/neoossc-v1.22/candidates/1.22n3r/README.md) records the TimeQuest, CRC and emulated boot checks of a historical lab build. [Archived stock 1.12 workflow](https://github.com/nic034/neoossc/tree/neoossc-archive-stock112)

## Build from GitHub

- **Windows 11 x64.** The [Windows Build Bench](tools/windows-build-bench/README.md) fetches GitHub `main` and builds the published AES source as a local candidate. Its output still requires physical qualification before flashing.
- **Linux or WSL2.** Build this local source with `tools/build_custom_firmware.py`, Quartus Prime Lite 24.1 and Cyclone IV support. The build applies the checked-in CRT timing patch to its isolated copy. [Build guide](firmware/neoossc-v1.22/BUILD.md)

## Firmware and emulator

Fresh settings select AV1 SCART. The FPGA test pattern runs during acquisition. The black status panel shows the input, sync information and a temporary RGB ADC readout with estimated TVP input voltage. **RGBS settings** offers AES, PAL and Arcade sync presets. **Framing / zoom** provides the progressive processing options. **CRT rendering** and **Color** contain the image controls. [Acquisition meter](docs/AES_ACQUISITION_METER.md)

Open [NeoOSSC_Windows11.pyw](NeoOSSC_Windows11.pyw) with Python 3.11+ and Tkinter to inspect a local lab image. Select the image in **Choisir la ROM**, click **OFF** to power on the virtual board, and press **M** for the menu. The complete current candidate passed the functional CPU/menu emulator check; the emulator does not model analog input or a physical HDMI sink. [Emulator and video guide](docs/VIDEO_AND_EMULATOR.md)

## Tools

| Task | Tool |
|---|---|
| Fetch and build `main` under Windows and WSL2 | [Windows Build Bench](tools/windows-build-bench/README.md) |
| Back up, verify and program classic OSSC 1.8 over JTAG | [OSSC JTAG for Windows](tools/ossc-jtag/README.md) |
| Build the RISC-V CPU, FPGA bitstream and full BIN | [Linux/WSL build guide](firmware/neoossc-v1.22/BUILD.md) |
| Inspect image structure, CRCs and flash bounds | [Image checker](tools/check_update_image.py) |
| Check the on-device SD update flow and progress | [SD updater](docs/SD_UPDATE_SAFETY.md) |
| Audit FPGA logic use and timing | [Logic audit](docs/FPGA_LOGIC_AUDIT.md) |
| Check PAL, 525i and recovery from the official 1.22 | [RGBS and recovery bench](docs/OSSC18_FW122_QUALIFICATION.md) |
| Compare Quartus utilization and timing | [Quartus report parser](tools/quartus_resources.py), [FirstFit experiments](tools/firstfit/README.md) |
| Run emulator performance and loading regressions | [QA runner](tools/neoossc_qa.py) |
| Check AES 240p display, sync, boot and menu together | [AES smoke bench](tests/aes_smoke/README.md) |

[Documentation index](docs/README.md) · [Firmware references](firmware/README.md) · [License](LICENSE) · [Credits](CREDITS)
