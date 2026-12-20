# Build NeoOSSC 1.22n3aes

The build bench compiles the RISC-V controller, fits the FPGA for **OSSC Classic PCB 1.8.x / EP4CE15E22C8**, and packs a complete firmware BIN. Use Windows 11 x64 with [the Windows Build Bench](../../tools/windows-build-bench/README.md), or follow the Linux x86-64 and WSL2 steps below.

## Install the toolchain

On Debian 13, install Python 3.11 or newer, Git, GCC, GNU Make, GNU Patch, the RISC-V RV32EMC/ILP32E toolchain, and Picolibc. Tkinter supports the emulator checks.

```sh
sudo apt update
sudo apt install build-essential git patch python3 python3-tk \
  gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf picolibc-riscv64-unknown-elf
```

Install Quartus Prime Lite **24.1std.0 build 1077** with **Cyclone IV** device support. On the [official Linux download page](https://www.altera.com/downloads/fpga-development-tools/quartus-prime-lite-edition-design-software-version-24-1-linux), the recommended installer is `qinst-lite-linux-24.1std-1077.run` (SHA-1 `03b7abe3990ce26a70bd953253e7c8a6923126cc`). The installer supplied by Nicolas matched this SHA-1. Its command-line downloader fetched the official Quartus and Cyclone IV packages without the blocked website sign-in. For offline setup, the files are `QuartusLiteSetup-24.1std.0.1077-linux.run` (SHA-1 `62a899e695d4ea478bc51850867cf6222d9589cf`) and `cyclone-24.1std.0.1077.qdz` (SHA-1 `176c1f54c7da0623555a02864d3eb144fe6c00d3`). Under WSL2, keep the sources, build output and toolchain on the Linux filesystem. The [Windows page](https://www.altera.com/downloads/fpga-development-tools/quartus-prime-lite-edition-design-software-version-24-1-windows) lists the matching Windows installer and Cyclone IV pack.

For a verified local copy of `qinst`, the command-line installation is:

```sh
bash qinst-lite-linux-24.1std-1077.run --cli \
  --download-dir /path/to/quartus-media --components quartus,cyclone \
  --install-dir /path/to/quartus-24.1 --accept-eula
```

If the downloader cannot access its package server, use an existing authorized Quartus 24.1 installation or the verified offline files. [Mistral](https://prjmistral.readthedocs.io/en/latest/) and the [experimental nextpnr Mistral backend](https://github.com/YosysHQ/nextpnr) target Cyclone V, not this Cyclone IV E. Other Quartus versions are not drop-in substitutes: `sys.qsys` contains 24.1 components and the build bench checks for 24.1; a version change needs IP migration and renewed timing checks.

## Build the current source

The current `n3aes` source is in the private repository. Build it from a fresh clone or the current checkout; keep the resulting candidate out of the flash workflow until the physical qualification record is complete.

```sh
cd neoossc
git -c url.https://github.com/marqs85/.insteadOf=git@github.com:marqs85/ submodule update --init --recursive
python3 tools/build_custom_firmware.py --sources . \
  --quartus-root "$HOME/altera_lite/24.1std" --verify-boot
```

The bench infers the English `n3aes` suffix and applies the [bundled CRT timing patch](../../tools/firstfit/neoossc-1.22n3r-crt-timing.patch) to its isolated build copy. The patch also served the earlier `n3r` lab build. The current full build passes fitter, TimeQuest and emulator boot; its FPGA RBF is byte-identical to the earlier lab RBF because the AES changes are in controller code. [Measured result](../../docs/AES_ACQUISITION_METER.md). Changes to the patch's target lines may require updating it. For an explicit custom diff, use `--patch /path/to/change.patch` in place of the bundled patch. Use `--without-repository-patch` for a timing baseline or sources where that change has already been integrated. `--gamma-rom-study` runs the earlier P2 study on the baseline design and produces only reports.

The default output for this invocation is the sibling directory `neoossc-builds/`. Use `--output` to choose another path outside the source tree. Omit `--quartus-root` if Quartus is on `PATH`. Use `--picolibc` if its `picolibc.specs` and `include/` are outside the Debian default. Use `--emulator-cache` with `--verify-boot` to reuse a populated cache. `make -C tools neoossc-firmware` invokes the same compiler entry point.

## Read and verify the result

Each run contains `build.json` and stage logs. The bench writes the candidate only after the required fitter, TimeQuest, bitstream, RISC-V and container checks have passed. With `--verify-boot` it also checks the CPU boot and menu. Inspect the final JSON report for the timing margins, sizes and SHA-256 values. You can recheck a complete image without accessing the board.

```sh
python3 tools/check_update_image.py image.bin --source-firmware 1.12
python3 -m unittest discover -s tests/update_image -p 'test_*.py'
```

The tests exercise the real packer with synthetic FPGA and CPU outputs. See the [lab candidate measurements](candidates/1.22n3r/README.md) and the [physical qualification record](../../docs/BITFUNX_18_FW112_VALIDATION.md) for the status of the hardware checks.

Run the [AES smoke bench](../../tests/aes_smoke/README.md) on the generated complete image to check video previews, sync RTL and menu actions together. Its output is digital and emulated evidence; it does not authorize flashing the board.
