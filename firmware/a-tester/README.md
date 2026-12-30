# NeoOSSC YCbCr matrix + N3 diagnostic QR — test candidate dated 2026-12-30

For **Bitfunx OSSC Classic PCB 1.8 / EP4CE15E22C8**, derived from the
NeoOSSC 1.22-n4syncy sources and intended for testing against an installed
official `1.22-aud` image. This candidate has **not** been qualified by a
physical cold boot, HDMI capture, profile migration or rollback test.

[BIN: 2026-12-30_NeoOSSC_1.22-n4syncy_PCB18_YCbCr-BT709_QR-N3-CENTERED_A-TESTER.bin](2026-12-30_NeoOSSC_1.22-n4syncy_PCB18_YCbCr-BT709_QR-N3-CENTERED_A-TESTER.bin?raw=1) ·
[SHA-256 sidecar](2026-12-30_NeoOSSC_1.22-n4syncy_PCB18_YCbCr-BT709_QR-N3-CENTERED_A-TESTER.bin.sha256)

SHA-256: `966812cf5212cadec8f12d74a0e61f8ec386b167846e513e7014ccefe31c0d23`
Size: **432,148 bytes** (431,636-byte payload plus 512-byte header). The SD
update container targets the primary firmware slot. Its calculated erase
range ends at `0x70000`, before the profile area
starting at `0x100000`. This is a static model check, not hardware proof.

## Changes and menu locations

- **Advanced → HDMI output → YCbCr matrix**: Auto (default), BT.601, BT.709.
  Auto selects BT.601 below 720 active output lines and BT.709 from 720
  active lines upward. The IT6613 RGB-to-YCbCr matrix and HDMI AVI InfoFrame
  use the same choice. This change only applies to HDMI YCbCr444 output.
- **Diagnostics → Signal Check → OK → Show QR** after a 5, 30 or 60 second
  capture: one `N3` QR with input sync measurements, active settings, output
  timing and HDMI mode, and advertised TV EDID fields. Left/right browse five
  LCD fragments when the HDMI image is unavailable. The QR is protected by
  CRC-16; the offline decoder also accepts the prior `N2` format.
- The single QR is centered with a compact white quiet zone and two lines:
  "please provide this qrcode to the author for diagnosis". Its scale is
  chosen to fit the active output resolution. The QR payload and LCD fallback
  are preserved. No audio injection is implemented on PCB 1.8.

For the reported Philips 50PUS8545/12 setup, start with **HDMI YCbCr444**,
**YCbCr matrix Auto** and **PQ signal test Off**. Record the TV's HDMI Ultra HD
mode and port separately; they cannot be read from EDID. See the
[QR scanning and analysis procedure](../../docs/SYNC_DIAGNOSTICS.md#procédure-danalyse-après-lecture-du-qr-n3).

The matrix fixes YCbCr colorimetry. It does not convert Line3x into a
standard 720p HDMI timing or establish a fix for intermittent HDMI blackouts.
The QR cannot measure a TV-side HDMI interruption. Its EDID fields show
capabilities announced at QR opening, not the format actually received by
the television. The EDID serial number is included, so consider it before
sharing a report publicly.

## Build evidence and limits

- Quartus Prime Lite 24.1std Build 1077 and RISC-V GCC 14.2 produced the
  FPGA and CPU images. Fitter: **14,893 / 15,408 logic elements** and
  **53 / 56 M9K**. TimeQuest worst setup/hold slack: **+0.024/+0.101 ns**.
  Setup margin is positive but small. The display change reuses the OSD
  character RAM and extended origin bits, without additional M9K blocks.
- The exact BIN passed container CRC, bounds and SHA-256 checks and an
  emulated RISC-V boot. A read-only slot model places the update before the
  profile area. The Signal Check duration bench passed 5, 30 and 60 seconds.
- The controller/RTL integration bench covered loss, recovery, steady input,
  no sync and cancellation. It reconstructed all five LCD pages, rejected
  stale characters on the final page, decoded the rasterized QR with ZBar
  and confirmed the exit path. The exact controller-generated QR was
  rendered and optically decoded at 320×224, 640×448, 720×480, 1280×720 and
  1920×1080; centering and the original menu/status palette were verified.
  HDMI matrix and EDID parser unit tests passed.
- Physical flash, analog acquisition, TV HDMI behavior, profile retention and
  return to official `1.22-aud` remain **unverified**. No assertion of
  hardware-level freedom from bugs follows from these bench results.

See [Bitfunx qualification notes](../../docs/OSSC18_FW122_QUALIFICATION.md)
and the [official OSSC firmware update guide](https://junkerhq.net/xrgb/index.php/OSSC#Firmware_update).
