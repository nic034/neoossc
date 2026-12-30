# NeoOSSC HDMI correction — test candidate dated 2026-12-30

For **Bitfunx OSSC Classic PCB 1.8 / EP4CE15E22C8**, derived from the
NeoOSSC 1.22-n4syncu sources. This image has **not** been qualified by a
physical cold boot, HDMI capture, profile migration or rollback test.

[BIN: 2026-12-30_NeoOSSC_1.22-n4syncu_PCB18_correction_HDMI_YCbCr-BT709_A-TESTER.bin](2026-12-30_NeoOSSC_1.22-n4syncu_PCB18_correction_HDMI_YCbCr-BT709_A-TESTER.bin?raw=1)

SHA-256: `411901d11b4634359a403b989966da17d4bc0893237f3eeab917d21ed7e059b2`
Size: 429,772 bytes. The SD update container targets the primary firmware
slot; its calculated erase range ends at `0x70000`, before the profile area
starting at `0x100000`. This is a static model check, not hardware proof.

## Change

**Advanced → HDMI output → YCbCr matrix**: Auto (default), BT.601, BT.709.
Auto selects BT.601 for 480p output and BT.709 for output rasters with at
least 720 active lines. The IT6613 RGB-to-YCbCr matrix and HDMI AVI
InfoFrame now agree. **Diagnostics → Infos → HDMI output / EDID** shows
the selected matrix. RGB and DVI output are unchanged.

This corrects YCbCr colorimetry. It does not convert Line3x into a standard
720p timing and does not establish a fix for intermittent HDMI blackouts or
the TV's unsupported-format indication. The PQ signal test remains an HDR
flag test; this change does not modify its behavior.

## Build evidence and limits

- Quartus Prime Lite 24.1std Build 1077 and RISC-V GCC 14.2 produced the
  FPGA and CPU images. TimeQuest worst setup/hold slack: +0.158/+0.101 ns.
- Container CRC, bounds and SHA-256 checks passed; the linked RISC-V boot,
  LCD and menu passed in emulation. HDMI colorimetry TX integration tests
  passed with mocked IT6613 calls.
- The exact BIN hash above was checked after assembly. Physical flash,
  video output, profile retention and return to official `1.22-aud` have
  not been verified for this candidate.

See [Bitfunx qualification notes](../../docs/OSSC18_FW122_QUALIFICATION.md)
and the [official OSSC firmware update guide](https://junkerhq.net/xrgb/index.php/OSSC#Firmware_update).
