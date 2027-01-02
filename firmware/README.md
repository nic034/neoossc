# OSSC Classic PCB 1.8.x firmware

| Image | Purpose |
|---|---|
| [NeoOSSC 1.22-n4hdr3 laboratory candidate (2027-01-02)](a-tester/README.md) | Complete FPGA/CPU build and emulated regressions passed; Generic 4:3 Line3x, HLG/PQ/SDR, N4 diagnostics and 3× screensaver. Physical boot, HDMI and recovery qualification pending. |
| [NeoOSSC 1.22-n4syncu Release Candidate](neoossc-v1.22/candidates/1.22n4syncu/20261227-093043Z/README.md) | PCB 1.8 build for EP4CE15E22C8. FPGA timing, BIN integrity and emulated boot checks passed. Hardware qualification is pending. |
| [NeoOSSC 1.22n3aes build evidence](../docs/AES_ACQUISITION_METER.md) | Full Cyclone IV/RISC-V candidate built and emulated; AES display, sync, acquisition diagnostics and menu smoke tests pass. No flashable release. |
| [Official 1.22-aud BIN](https://github.com/marqs85/ossc/releases/download/v1.22/ossc_1.22-aud.bin) | Hardware and recovery reference. Contains the FPGA configuration and the CPU program. |

The official 1.22 updater reads `.bin` files in the `fw` folder on FAT32 or exFAT. [OSSC Classic update documentation](https://junkerhq.net/xrgb/index.php/OSSC#Firmware_update)

[NeoOSSC 1.22n3aes source](neoossc-v1.22/README.md) · [Build guide](neoossc-v1.22/BUILD.md) · [Bitfunx qualification](../docs/OSSC18_FW122_QUALIFICATION.md) · [Historical firmware references](https://github.com/nic034/neoossc/blob/neoossc-archive-stock112/firmware/README.md)
