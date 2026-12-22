# NeoOSSC 1.22n3aesw · guided diagnostics

**Bench candidate only, OSSC Classic PCB 1.8.x.** Physical cold boot, lock
on real sources, HDMI video and audio, and recovery to official 1.22-aud
on the Bitfunx board remain unqualified. Keep the known working firmware
on the device.

Use **Menu → Diagnostics → OK** in the controller model. The five-second
capture displays one QR and the matching LCD text. [Report fields and
test commands](../../../../docs/SYNC_DIAGNOSTICS.md)

![Simulated OSD after an injected sync loss](osd-example.png)

## Build

The [standard build](../../BUILD.md) used Quartus Prime Lite 24.1std.0
build 1077 for EP4CE15E22C8, seed 7, and the RV32EMC GCC/Picolibc toolchain.
The fitter used the post-synthesis database with the updated placement seed.
The controller and FPGA are paired. Earlier experiments shared the
version suffix. Identify this image by its SHA-256.

- `NeoOSSC_1.22n3aesw_PCB18_lab-candidate.bin` · 398,140 bytes
- SHA-256 `266b67f8d4d8a2a814b0b41ac83c1c6a7fc482b222dc88dc03d8dc9c1545edb8`
- FPGA configuration 312,156 bytes, controller 69,948 bytes at offset `0x50000`
- [Fitter](fitter-summary.txt) used 15,237 / 15,408 ( 99 % ) logic elements.
- [TimeQuest](timequest-summary.txt) worst setup +0.164 ns and hold +0.101 ns across the analyzed corners.
- [Image checks and hashes](build-evidence.json)

The design retains the board timing constraints. Quartus warnings include
incomplete I/O assignments, PLL clock routing and a pre-existing PLL
cross-check warning (332056). The 5× clock constraint uses a 30.303 ns
master period while the PLL reports 37.037 ns. Timing margins apply to
the constrained paths in the FPGA model. They cannot establish HDMI signal
integrity, analog sampling or display compatibility.

## Verification

- The BIN passed the header and payload CRC checks, FPGA signature,
  RISC-V reset and primary slot checks. The OSSC JTAG offline simulation
  compared 1,792 virtual pages across seven 64 KiB sectors.
- The emulator booted this controller and exercised the menu. The
  diagnostic bench checked cancellation and scanned four simulated OSD
  images with ZBar. A loss followed by reacquisition preserved the first
  failure and the prior stable measurement.
- The AES video bench ran 28 digital cases at 24 MHz and 24.167828 MHz.
  The PAL 288p, 625i and NTSC 525i regression matched the official v1.22
  reference. These tests run RTL separately from the controller model.
- The [recovery model](../../../../docs/OSSC18_FW122_QUALIFICATION.md)
  exercised five RGBS input timings, preserved the profile region and
  restored all 2 MiB byte for byte, then booted the restored official
  controller. It models completed writes in memory. Power failure, physical
  SD and JTAG writes and real HDMI output were outside the test.
