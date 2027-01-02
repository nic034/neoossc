# OSSC Classic 1.8 RGBS and recovery qualification

## Current firmware: 1.22-n4hdr3

The [latest published laboratory BIN](../firmware/README.md) passed full Cyclone IV/RISC-V compilation, static timing and exact-BIN emulated boot/menu checks. [Build and regression report](../firmware/n4hdr3-evidence/README.md). Physical cold boot, progressive analog acquisition, HDMI stability, profile migration and return to stock 1.22-aud remain unverified. Current NeoOSSC rejects confirmed interlaced inputs with **Progressive only**; the older interlaced test results below describe historical builds and are not acceptance results for n4hdr3.

The reference hardware is the Bitfunx OSSC Classic PCB 1.8 running official `1.22-aud`, with ISSI IS25LP016D flash (`9D6015`). The owner confirmed that the official firmware runs after a JTAG write and a matching readback of all 2 MiB. The physical result applies to that official image. [OSSC JTAG 0.2.2 record](https://github.com/nic034/neoossc/releases/tag/ossc-jtag-v0.2.2)

## Historical controller changes

- RGBS acquisition uses the official line-count rules. The 320-column Neo Geo mode and its colour controls remain scoped to RGBS progressive 260–266-line signals. Other signals use the official 1.22 mode selector.
- **Framing / zoom → Line multiply** exposes 240p/288p processing and 480i/576i processing. The standard tests cover PAL 288p, NTSC 525i and PAL 625i on AV1. The default bob setting produces progressive HDMI output timings for the interlaced inputs.
- **Profiles/setup → Launch 2nd FW** again uses the existing secondary-firmware check and handoff. The software validates complete update headers and rejects payloads that would cross the 512 KiB slot boundaries.

## Earlier controller-only test

The GCC RISC-V build generated a 62,864-byte controller. The CPU test container uses the FPGA section of the supplied LAB image and the newly compiled controller. Its SHA-256 is `dcadc7da3fd4fe5db8ccffb61b8f9d615643dab388494f1421ccb292df6a3fe0`. The FPGA portion of the container serves as a test input. The measurements below describe the earlier controller test. See the [guided diagnostics build](https://github.com/nic034/neoossc/blob/5f0be06af479d5e778d791e61e0a58c962c9dba2/firmware/neoossc-v1.22/candidates/1.22n3aesw/README.md) for that earlier checkpoint.

| Input on AV1 | Modeled CPU acquisition | Active parallel output on the RTL bridge |
| --- | --- | --- |
| Neo Geo RGBS 264p | `AV1_RGBS 264-p` | 640 × 448 progressive |
| Neo Geo RGBS 264p at MAME nominal clock | `AV1_RGBS 264-p`, 59.18 Hz | 640 × 448 progressive |
| PAL RGBS 312 lines | `AV1_RGBS 312-p` | 720 × 576 progressive |
| NTSC RGBS 525i, two fields of 262.5 lines | `AV1_RGBS 525-i` | 720 × 480 progressive |
| PAL RGBS 625i | `AV1_RGBS 625-i` | 720 × 576 progressive |

The test compares the standard-mode output timing and modeled IT6613 clock and AVI InfoFrame registers with official `1.22-aud`. Verilator runs the current TVP frontend, line buffer and scanconverter RTL with generated RGB samples and field sync. The output shows four complete frames per input and the reference TMDS encoder round-trips the sampled RGB data. The Neo Geo vectors include nominal MAME timing from its 6 MHz pixel clock and 384 × 264 raster. [MAME pixel clock](https://github.com/mamedev/mame/blob/master/src/mame/snk/neogeo.h) · [MAME raster](https://github.com/mamedev/mame/blob/master/src/mame/snk/neogeo_spr.h)

The LAB now passes the frontend interlace status and field ID to the
scanconverter through the v1.22 board connections. In the 625i and 525i
fixtures this restores the alternating source fields used by the bob
deinterlacer. The progressive PAL fixture bypasses AES Wide Sync. The
two-line-buffer RGBS bench switches between these modes and AES without
resetting the simulated FPGA. It models the timing-register writes at
each source change and checks complete frames after the input settles.

```sh
python3 tests/ossc122/run_rgbs_video.py results-rgbs --official /path/to/ossc-v1.22
```

The recovery test models the completed SD copy in RAM, starting with the confirmed official primary slot and the profile sectors from a PCB 1.8 backup. It writes the updated primary region in memory, restores the official region, compares all 2 MiB and boots the restored official firmware. The profile area matches before and after the modeled copies. The simulated empty secondary slot is rejected by the restored menu action. A physical SD write, interruption recovery and secondary boot remain unqualified.

## Before hardware use

The guided diagnostics build passed Cyclone IV fit and static timing analysis. Qualification of n4hdr3 still requires a cold boot on PCB 1.8, lock on supported physical progressive sources, correct rejection of interlaced input, stable video and audio through the IT6613, and a return to the official 1.22 with the saved settings intact. The SD updater requires a running firmware and a readable FAT32 or exFAT card with the official `.bin` in `fw`. The current LAB is a bench candidate.

```sh
python3 tests/ossc122/check_rgb_modes.py official.bin lab.bin results --rtl
```

The bench accepts `--backup` for a verified PCB 1.8 dump. Install Unicorn for CPU execution and Verilator for the optional digital bridge. The previous stock 1.12 workflow and its validation records are archived under a tag. [Stock 1.12 archive](https://github.com/nic034/neoossc/tree/neoossc-archive-stock112)
