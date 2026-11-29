# Bitfunx OSSC Classic 1.8 hardware qualification

The declared device is a Bitfunx OSSC Classic PCB 1.8 with stock `1.12-aud`. The installed image and exact board components have yet to be measured. The public upstream image is a comparison reference.

| Check | Latest known status |
|---|---|
| Full 1.22n3r build on EP4CE15E22C8 | Quartus 24.1 succeeded with +0.162 ns setup and +0.101 ns hold |
| Published candidate container | Header and payload CRCs, primary-slot bounds and the RISC-V entry point passed |
| Emulated CPU boot | Boot, LCD and Neo Geo menu passed |
| Stock 1.12-aud reference | Public file hash and CRC verified. Its CPU is RISC-V PULPino/Zero-riscy. |
| Physical update from stock 1.12-aud | Pending |
| Physical FPGA/CPU boot, RGBS capture and HDMI output | Pending |
| Saved profiles, repeated cold boots and recovery | Pending |

[Candidate build evidence](../firmware/neoossc-v1.22/candidates/1.22n3r/README.md) · [Source and updater compatibility](OSSC18_FW112_COMPATIBILITY.md)

## Evidence required for hardware release

1. Record the exact board revision, flash component, installed version, and known working reference image.
2. Establish a recovery method for this board before a migration trial, including the tools and access that Nicolas can actually use. Recovery without JTAG and automatic rollback are unverified.
3. Validate the stock 1.12 updater's behavior and the flash addresses used during upgrade. Then check FPGA configuration, CPU boot, audio and HDMI, 240p/480p RGBS, and the Neo Geo and CPS2 profiles.
4. Check retention or migration of saved profiles, startup after power removal, and the documented recovery method.

Use [the earlier bench records](https://github.com/nic034/neoossc/blob/8afaeb416f4bc31df041f3977535294f972fbb86/docs/BITFUNX_18_FW112_VALIDATION.md) for the 15 November Nios II synthetic tests and bounded RGB frontend results. Those records cover host tests, the stock container and a partial digital frontend. The official [1.12 CPU architecture record](OSSC112_CPU_ARCHITECTURE_CORRECTION.md) explains the historical Nios II misidentification.

Current hardware verdict **NOT QUALIFIED**.
