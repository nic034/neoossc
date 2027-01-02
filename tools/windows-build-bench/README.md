# NeoOSSC Build Bench for Windows 11 x64

Latest firmware: [NeoOSSC 1.22-n4hdr3](../../firmware/README.md). The [published binary and exact build report](../../firmware/n4hdr3-evidence/README.md) come from Quartus Prime Lite 24.1 / RISC-V GCC 14.2 (seed 11). The Windows bench builds the current main checkout; physical hardware qualification is still pending.

Run [NeoOSSC_Bench.pyw](NeoOSSC_Bench.pyw) with Python 3.11 or newer and Tkinter. The bench fetches the selected NeoOSSC repository, builds on a persistent Debian 13 WSL2 distribution, and copies the result back to Windows. It targets OSSC Classic PCB 1.8.x with FPGA EP4CE15E22C8.

## First run

1. Open the launcher. The repository defaults to `nic034/neoossc`. It accepts an HTTPS GitHub URL or `owner/repository`. Git Credential Manager may request access to the private repository. The launcher stores no GitHub credentials.
2. In **Options**, install or select the dedicated Debian 13 WSL2 distribution. Allow about 50 GiB for the toolchain, distribution and builds. The launcher reuses its existing VHDX on subsequent runs.
3. Provide the Linux Quartus Prime Lite 24.1 downloader `qinst-lite-linux-24.1std-1077.run` or the matching offline Quartus and Cyclone IV media. Put the files beside the launcher or in `downloads/`. Read the Altera license and use the consent checkbox if you accept it. The launcher checks the media hashes. [Official Linux media](https://www.altera.com/downloads/fpga-development-tools/quartus-prime-lite-edition-design-software-version-24-1-linux)
4. Click **Compiler**. On later runs, click **Compiler** after pushing changes to `main`. **Ouvrir le résultat** opens the candidate or the reports folder.

When updating the launcher, replace the script in place so that it can reuse the local settings, caches, downloads and `wsl/` directory. To check the launcher version, run `py -3 NeoOSSC_Bench.pyw --version`.

## Source selection

| Target shown in the launcher | Behavior |
|---|---|
| **GitHub main — dernier firmware custom** | Resolves the current remote `main` commit for every import, preflight or build and applies the timing patch supplied by that commit. |
| **GitHub référence — 1.22ng03** | Builds the fixed commit `40c104f1b66edc7bf2bdcd83ffa39ad36345a045` with its original tools. |

Each source cache is keyed by commit. The bench verifies a clean tree, critical Git blobs and recursive submodule revisions and stops if remote source verification fails. On Windows, Git Bundle transfers the commit to a WSL-owned repository. Scoped HTTPS rewrites cover the public marqs85 submodules. See [the source manifest](github-source-manifest.json).

The **Étude gamma P2** option is a report-only study on the unpatched 1.22n3r design. For baseline comparisons use the same inputs and pass `--without-repository-patch` to the Linux command. [FirstFit experiments](../firstfit/README.md)

## Build output

| Directory | Contents |
|---|---|
| `downloads/`, `wsl/` | Verified media, the WSL distribution, toolchain and isolated builds |
| `neoossc/`, `tools/` | Git cache and extracted preflight utility |
| `reports/`, `logs/` | Verified commit, source checks, tool output, timing, fit and image reports |
| `candidates/` | Full BIN only after FPGA timing, image SHA-256 and emulated boot checks pass |

Results remain lab candidates while hardware qualification is pending. The bench performs local builds and exports. [OSSC 1.8 qualification and return to official 1.22](../../docs/OSSC18_FW122_QUALIFICATION.md)

Version 1.2.1 of the launcher accepts the UTC date and time prefix on new
candidates as well as the original filenames from older source commits.

## Test the launcher

```sh
python NeoOSSC_Bench.pyw --self-test
python -m unittest -v test_bench
```

The launcher tests run on Linux with simulated WSL commands and local Git fixtures. The complete Quartus build was verified on Linux. Windows 11 installation and end-to-end operation on the user's PC still need a separate run. [Linux build and output details](../../firmware/neoossc-v1.22/BUILD.md)
