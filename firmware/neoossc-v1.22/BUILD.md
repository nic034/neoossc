# Build NeoOSSC 1.22n3r

The build bench compiles the RISC-V controller, fits the FPGA for **OSSC Classic PCB 1.8.x / EP4CE15E22C8**, and packs a complete firmware BIN. Use Windows 11 x64 with [the Windows Build Bench](../../tools/windows-build-bench/README.md), or follow the Linux x86-64 and WSL2 steps below.

## Install the toolchain

On Debian 13, install Python 3.11 or newer, Git, GCC, GNU Make, GNU Patch, the RISC-V RV32EMC/ILP32E toolchain, and Picolibc. Tkinter supports the emulator checks.

```sh
sudo apt update
sudo apt install build-essential git patch python3 python3-tk \
  gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf picolibc-riscv64-unknown-elf
```

Install Quartus Prime Lite **24.1std.0 build 1077** with **Cyclone IV** device support. The Linux downloader is `qinst-lite-linux-24.1std-1077.run`. For offline setup use `QuartusLiteSetup-24.1std.0.1077-linux.run` and `cyclone-24.1std.0.1077.qdz` in the same directory, verify Altera's hashes, and select Cyclone IV during installation. Under WSL2, keep the sources, build output and toolchain on the Linux filesystem. [Altera Linux downloads](https://www.altera.com/downloads/fpga-development-tools/quartus-prime-lite-edition-design-software-version-24-1-linux)

## Build the latest main

GitHub access is required for this private repository. Use the same commands after pulling later changes.

```sh
git clone --branch main https://github.com/nic034/neoossc.git
cd neoossc
git -c url.https://github.com/marqs85/.insteadOf=git@github.com:marqs85/ submodule update --init --recursive
python3 tools/build_custom_firmware.py --sources . \
  --quartus-root "$HOME/altera_lite/24.1std" --verify-boot
```

The bench infers the English suffix and applies the [bundled 1.22n3r patch](../../tools/firstfit/neoossc-1.22n3r-crt-timing.patch) to its isolated build copy. Changes to the patch's target lines may require updating the patch. For an explicit custom diff, use `--patch /path/to/change.patch` in place of the bundled patch. Use `--without-repository-patch` for a timing baseline or sources where that change has already been integrated. `--gamma-rom-study` runs the earlier P2 study on the baseline design and produces only reports.

The default output for this invocation is the sibling directory `neoossc-builds/`. Use `--output` to choose another path outside the source tree. Omit `--quartus-root` if Quartus is on `PATH`. Use `--picolibc` if its `picolibc.specs` and `include/` are outside the Debian default. Use `--emulator-cache` with `--verify-boot` to reuse a populated cache. `make -C tools neoossc-firmware` invokes the same compiler entry point.

## Read and verify the result

Each run contains `build.json` and stage logs. The bench writes the candidate only after the required fitter, TimeQuest, bitstream, RISC-V and container checks have passed. With `--verify-boot` it also checks the CPU boot and menu. Inspect the final JSON report for the timing margins, sizes and SHA-256 values. You can recheck a complete image without accessing the board.

```sh
python3 tools/check_update_image.py image.bin --source-firmware 1.12
python3 -m unittest discover -s tests/update_image -p 'test_*.py'
```

The tests exercise the real packer with synthetic FPGA and CPU outputs. See the [lab candidate measurements](candidates/1.22n3r/README.md) and the [physical qualification record](../../docs/BITFUNX_18_FW112_VALIDATION.md) for the status of the hardware checks.
