# NeoOSSC

NeoOSSC is a custom firmware and development bench for **OSSC Classic PCB 1.8.x**. Its video path focuses on progressive 240p and 480p RGBS from Neo Geo and arcade systems such as CPS2. The firmware menu is in English. The hardware reference is a Bitfunx OSSC Classic 1.8 with stock `1.12-aud`.

## Download 1.22n3r

[Download the full 1.22n3r lab BIN](firmware/neoossc-v1.22/candidates/1.22n3r/NeoOSSC_1.22n3r_PCB18_lab-candidate.bin?raw=1) · [Build evidence and SHA-256](firmware/neoossc-v1.22/candidates/1.22n3r/README.md)

The 390,292-byte image contains the Cyclone IV E bitstream and the RISC-V controller program. It passed Quartus TimeQuest, the image and CRC checks, and the CPU emulator boot and menu checks. **Use this candidate in the lab or emulator. Hardware migration from 1.12-aud, profile handling, cold boot, and recovery on the Bitfunx still need qualification.**

## Build from GitHub

- **Windows 11 x64.** Run [NeoOSSC_Bench.pyw](tools/windows-build-bench/NeoOSSC_Bench.pyw), select [nic034/neoossc](https://github.com/nic034/neoossc), and click **Compiler**. The bench fetches the current `main` commit, uses a persistent Debian WSL2 environment, and exports the candidate and reports once the checks pass. [Windows bench guide](tools/windows-build-bench/README.md)
- **Linux or WSL2.** Clone the repository, initialize the recursive submodules and run `tools/build_custom_firmware.py` with Quartus Prime Lite 24.1 and Cyclone IV support. The build applies the checked-in 1.22n3r timing patch to its source copy. [Build guide](firmware/neoossc-v1.22/BUILD.md)

## Firmware and emulator

Fresh settings select AV1 SCART. The FPGA test pattern runs during acquisition. The green lock OSD shows a TV icon, input number and signal information. **RGBS settings** includes Neo Geo AES/CD and MVS options. **CPS2 384** selects 384-column sampling. **CRT rendering** includes scanlines, an A/B shadow-mask toggle, RGB level and gamma controls, and a horizontal Beam filter.

Open [NeoOSSC_Windows11.pyw](NeoOSSC_Windows11.pyw) with Python 3.11+ and Tkinter. Select the BIN in **Choisir la ROM**, click **OFF** to power on the virtual board, and press **M** for the menu. The fast engine runs the custom 1.22 CPU image and supplies a modeled RGBS signal. The native RTL engine co-simulates the supported upstream reference. [Emulator and video guide](docs/VIDEO_AND_EMULATOR.md)

## Tools

| Task | Tool |
|---|---|
| Fetch and build `main` under Windows and WSL2 | [Windows Build Bench](tools/windows-build-bench/README.md) |
| Build the RISC-V CPU, FPGA bitstream and full BIN | [Linux/WSL build guide](firmware/neoossc-v1.22/BUILD.md) |
| Inspect image structure, CRCs and flash bounds | [Image checker](tools/check_update_image.py) |
| Compare Quartus utilization and timing | [Quartus report parser](tools/quartus_resources.py), [FirstFit experiments](tools/firstfit/README.md) |
| Run emulator performance and loading regressions | [QA runner](tools/neoossc_qa.py) |
| Review the physical 1.12-aud upgrade and recovery gates | [Bitfunx qualification](docs/BITFUNX_18_FW112_VALIDATION.md) |

[Documentation index](docs/README.md) · [Firmware references](firmware/README.md) · [License](LICENSE) · [Credits](CREDITS)
