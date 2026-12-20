# OSSC Classic PCB 1.8.x firmware

| Image | Purpose |
|---|---|
| [NeoOSSC 1.22n3r full lab BIN](neoossc-v1.22/candidates/1.22n3r/README.md) | Custom build for EP4CE15E22C8. Host and timing checks passed. Hardware qualification is pending. |
| [NeoOSSC 1.22n3aes build evidence](../docs/AES_ACQUISITION_METER.md) | Full Cyclone IV/RISC-V candidate built and emulated; AES display, sync, acquisition diagnostics and menu smoke tests pass. No flashable release. |
| [Official 1.12-aud BIN](http://www.infocult.com/m/ossc/fw/v1-series/ossc_1.12-aud.bin) | Stock Bitfunx comparison reference. Expected SHA-256 `c469d3f519b76eea2c6ca994087891a0e5bff22e99be5f1e20642f88bdf8f481`. |
| [Official 1.12-aud JIC](http://www.infocult.com/m/ossc/fw/v1-series/ossc_1.12-aud.jic) | Programmer format for the stock reference image. |
| [Official 1.22-aud BIN](https://github.com/marqs85/ossc/releases/download/v1.22/ossc_1.22-aud.bin) | Upstream emulator reference. Contains the FPGA configuration and the CPU program. |

The updater on stock 1.12 expects a raw microSD image. The official procedure for installed firmware 1.20 and newer uses the `fw` folder on FAT32 or exFAT. [OSSC Classic update documentation](https://junkerhq.net/xrgb/index.php/OSSC#Firmware_update)

[NeoOSSC 1.22n3aes source](neoossc-v1.22/README.md) · [Build guide](neoossc-v1.22/BUILD.md) · [Bitfunx qualification](../docs/BITFUNX_18_FW112_VALIDATION.md)
