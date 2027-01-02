# OSSC Classic PCB 1.8.x firmware

## Latest firmware — NeoOSSC 1.22-n4hdr3 (2027-01-02)

**[Download 2027-01-02_NeoOSSC_1.22-n4hdr3_PCB18.bin](2027-01-02_NeoOSSC_1.22-n4hdr3_PCB18.bin?raw=1)** ·
[SHA-256](2027-01-02_NeoOSSC_1.22-n4hdr3_PCB18.bin.sha256) ·
[Build and regression evidence](n4hdr3-evidence/README.md)

- Target: Bitfunx OSSC Classic PCB 1.8 / Cyclone IV EP4CE15E22C8.
- Size: 432,932 bytes. SHA-256: `b2f0c051c2e94ef642ee6fee126525d90a292650a7c311053ab7ff555e2886da`.
- Full Quartus Prime Lite 24.1 and RISC-V GCC 14.2 build passed; BIN integrity
  and boot/menu tests passed in emulation. No binary changes during promotion.
- FPGA: 14,835 / 15,408 LEs (96.28%); 53 / 56 M9Ks.
  TimeQuest worst setup/hold slack: +0.117 / +0.101 ns.
- HLG/PQ/SDR, manual Full TX setup and TVP HPLL2x, YCbCr matrix,
  Generic 4:3 AES Line3x, N4 QR and 3× Delta screensaver.

**Qualification:** latest published laboratory firmware, not a hardware-
qualified stable release. Physical cold boot, analog acquisition, HDMI,
profile migration and return to stock 1.22-aud are not yet established.
The archived versions below are retained for traceability.

| Earlier image | Purpose |
|---|---|
| [NeoOSSC 1.22-n4syncu Release Candidate](neoossc-v1.22/candidates/1.22n4syncu/20261227-093043Z/README.md) | Historical PCB 1.8 build and test evidence. |
| [NeoOSSC 1.22n3aes build evidence](../docs/AES_ACQUISITION_METER.md) | Historical Cyclone IV/RISC-V and AES smoke evidence. |
| [Official 1.22-aud BIN](https://github.com/marqs85/ossc/releases/download/v1.22/ossc_1.22-aud.bin) | Hardware and recovery reference. |

The stock 1.22 updater reads complete `.bin` files in the `fw` folder on
FAT32 or exFAT. See [SD update safety](../docs/SD_UPDATE_SAFETY.md) and
[physical qualification](../docs/OSSC18_FW122_QUALIFICATION.md) before any
physical use.

[Current source](neoossc-v1.22/README.md) · [Build guide](neoossc-v1.22/BUILD.md) ·
[HDMI compatibility](../docs/HDMI_COMPATIBILITY.md) ·
[QR diagnostics](../docs/SYNC_DIAGNOSTICS.md) · [Documentation index](../docs/README.md) ·
[Historical firmware references](https://github.com/nic034/neoossc/blob/neoossc-archive-stock112/firmware/README.md)
