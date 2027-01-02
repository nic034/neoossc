# Bitfunx OSSC Classic 1.8 hardware qualification

Historical stock 1.12 / n3aes qualification record. The current project reference is stock 1.22-aud; see [latest n4hdr3 firmware and evidence](../firmware/README.md) and [current physical qualification](OSSC18_FW122_QUALIFICATION.md). These historical results do not qualify n4hdr3.

Historical hardware record from the stock 1.12 period. [Current PCB 1.8 qualification](OSSC18_FW122_QUALIFICATION.md)

The declared device is a Bitfunx OSSC Classic PCB 1.8 with stock `1.12-aud`. The installed image and exact board components have yet to be measured. The public upstream image is a comparison reference.

| Check | Latest known status |
|---|---|
| Historical 1.22n3aes source | Seven C/RTL stages and the AES smoke bench pass. Full Cyclone IV fit, TimeQuest, complete image and emulated boot pass. The RBF is byte-identical to the earlier lab RBF; AES changes are in the CPU. |
| Full 1.22n3aes build on EP4CE15E22C8 | Quartus 24.1 succeeded with +0.162 ns setup, +0.101 ns hold; 15,124/15,408 logic elements and 55/56 M9Ks. Container valid for the declared 1.12 primary updater; physical update untested. |
| Full 1.22n3r build on EP4CE15E22C8 | Quartus 24.1 succeeded with +0.162 ns setup and +0.101 ns hold |
| Lab candidate container | Header and payload CRCs, primary-slot bounds and the RISC-V entry point passed |
| Emulated CPU boot | Boot, LCD and Neo Geo menu passed |
| Temporary RGBS acquisition readout | Digital ADC injection, labeled R/G/B estimate and ADC codes, HSYNC pulse width in `us`, lock state, ADC edge marker and automatic OSD timeout pass in the smoke bench. Voltage accuracy at the AES connector is unmeasured; `S` is timing, not sync voltage. |
| Stock 1.12 SD copy and profiles | The pinned 1.12 copy loop was modeled with the current candidate: six sectors erased, payload readback matched, and the modeled profile area stayed untouched. Stock 1.12 profile headers differ from 1.22; NeoOSSC now marks recognized legacy slots in English and refuses to load or overwrite them. The modeled menu passes for both actions and byte orders. Migration of settings and physical rollback remain pending. [Preflight details](STOCK112_SD_COMPATIBILITY_MODEL.md). |
| Stock 1.12-aud reference | Public file hash and CRC verified. Its CPU is RISC-V PULPino/Zero-riscy. |
| Physical update from stock 1.12-aud | Pending |
| Physical FPGA/CPU boot, RGBS capture and HDMI output | Pending |
| Saved profiles, repeated cold boots and recovery | Pending |

[Historical full build](../validation/n3aes-stock112-menu-2026-12-20/build.json) · [Historical 240p smoke bench](../validation/n3aes-stock112-menu-2026-12-20/smoke-report.json) · [Stock 1.12 preflight](STOCK112_SD_COMPATIBILITY_MODEL.md) · [Acquisition meter](AES_ACQUISITION_METER.md) · [Source and updater compatibility](OSSC18_FW112_COMPATIBILITY.md)

## Evidence required for hardware release

1. Record the exact board revision, flash component, installed version, and known working reference image.
2. Establish a recovery method for this board before a migration trial, including the tools and access that Nicolas can actually use. Recovery without JTAG and automatic rollback are unverified.
3. Validate the stock 1.12 updater's behavior and the flash addresses used during upgrade. Then check FPGA configuration, CPU boot, audio and HDMI, AES 240p RGBS on AV1/AV3, the wide sync setting, native framing and CRT/LCD looks.
4. Check retention or migration of saved profiles, startup after power removal, and the documented recovery method.

Use [the earlier bench records](https://github.com/nic034/neoossc/blob/8afaeb416f4bc31df041f3977535294f972fbb86/docs/BITFUNX_18_FW112_VALIDATION.md) for the 15 November Nios II synthetic tests and bounded RGB frontend results. Those records cover host tests, the stock container and a partial digital frontend. The official [1.12 CPU architecture record](OSSC112_CPU_ARCHITECTURE_CORRECTION.md) explains the historical Nios II misidentification.

Current hardware verdict **NOT QUALIFIED**.
