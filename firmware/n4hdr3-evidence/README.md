# NeoOSSC 1.22-n4hdr3 — latest firmware, build and test evidence (2027-01-02)

**Target:** Bitfunx OSSC Classic PCB 1.8 / Cyclone IV EP4CE15E22C8,
derived from stock 1.22-aud. This is the latest published NeoOSSC firmware, compiled as a laboratory candidate,
not a hardware-qualified release. Physical cold boot, acquisition, HDMI,
profile migration and stock rollback have not yet been validated.
Publication on main does not certify physical operation or authorize production flashing.

[BIN](../2027-01-02_NeoOSSC_1.22-n4hdr3_PCB18.bin?raw=1) ·
[SHA-256](../2027-01-02_NeoOSSC_1.22-n4hdr3_PCB18.bin.sha256) ·
[Build report](build.json)

SHA-256: `b2f0c051c2e94ef642ee6fee126525d90a292650a7c311053ab7ff555e2886da`

The published BIN is byte-for-byte identical to the candidate built on
2027-01-02 at 16:17:43 UTC; only its filename/location changed. The original
name and build metadata remain in build.json.

Size: **432,932 bytes** (432,420-byte payload + 512-byte header). Header
CRC32: `73810f83`; payload CRC32: `aa788c33`. The update container
targets the primary slot. The calculated erase end is `0x70000` (exclusive),
before the profile area at `0x100000`. This is a static model check.

## Changes and menu locations

- **Picture → Screen size → Line multiply → Line3x sampling:** AES optimized
  (default) or Generic 4:3 (stock 1.22 generic sampling). Only affects AES
  Line3x. A five-second confirmation/rollback guards a live mode change.
- **Advanced → HDMI output → HDMI HDR flag:** HLG (HDR compat, default,
  stock 1.22 signaling), PQ compat (HDR), or Off (SDR). This is signaling,
  not conversion of SDR pixels into HDR.
- **Advanced → HDMI output → Full TX setup:** Off by default, On (compat mode)
  is manually selectable.
- **Advanced → HDMI output → YCbCr matrix:** Auto (default), BT.601 or
  BT.709. Auto chooses BT.601 below 720 active output lines, BT.709 from
  720 lines. Only applies to HDMI YCbCr444.
- **Advanced → Sync filters → Allow TVP HPLL2x:** Off by default, manual
  On (compat mode). Neo Auto Tune does not test, change or recommend it.
- **Diagnostics → Signal Check → OK → Show QR:** Single centered N4 QR;
  input measurements, settings, active output timing, HDMI and EDID data,
  protected by CRC-16, with LCD fallback. See [analysis procedure](../../docs/SYNC_DIAGNOSTICS.md).
  The QR cannot observe TV-side blackouts and includes the EDID serial.
  PCB 1.8 has no implemented diagnostic audio injection.
- **Screensaver:** moving Delta Island logo 3× larger (96×96 at 480p,
  192×192 at 720p and above). 60-second timeout unchanged; timer-wrap fix.

## Menus captured from the exact compiled BIN

[HDMI output](../../docs/images/n4hdr3/HDMI.png) ·
[Sync filters](../../docs/images/n4hdr3/Sync.png) ·
[Line multiply](../../docs/images/n4hdr3/Line-multiply.png) ·
[Generic 4:3 selected](../../docs/images/n4hdr3/Line-multiply-generic.png) ·
[Neo Auto Tune](../../docs/images/n4hdr3/Neo-Auto-Tune.png)

Actual guest menu cells rendered using the functional CPU/peripheral model,
not photographs of the physical television.

## Build and regression results

| Check | Result |
|---|---|
| Quartus Prime Lite 24.1std Build 1077 full FPGA compilation, seed 11 | Pass (0 errors, 332 warnings) |
| RISC-V GCC 14.2 compile, linked CPU and complete SD-update container | Pass |
| Logic elements / M9Ks | 14,835 / 15,408 (96.28%); 53 / 56 |
| TimeQuest worst setup / hold slack | +0.117 / +0.101 ns |
| Container CRC, bounds, SHA-256, exact BIN emulated cold start | Pass (functional model) |
| Exact BIN: menu navigation, three Auto Tune help panels, early rejection, profile UI, shortcut | Pass |
| Exact BIN: resolution trials, AES multipliers, timeout and advanced rollback | Pass |
| Exact BIN: four synthetic legacy-sector load/save guards | [Pass](legacy-profile-guard.json) |
| Exact BIN: five menu captures | Pass |
| Host: HDR EOTF, YCbCr matrix, profile compatibility | Pass |
| Host: EDID parse, DDC disconnect, timeout, FIFO, extension and error guards | Pass (ASan/UBSan, leak check disabled by environment) |
| Host: sync transition, diagnostic N4 payload/layout, QR failure/retry | Pass |
| QR encoder | 1,440 version/mask/ECC vectors + 1,024 N3 symbols pass; one decoder test skipped |
| Host: AES framing, resolution/timing, 256 frame configurations, 16 mode engine/UI cases, 7,024 mask words | Pass |
| Host: screensaver 60s activation, bounce/bounds, remote/menu/sync transitions and timer wrap | Pass |
| Physical cold boot, analog acquisition, HDMI stability, true flash write/migration and return to stock 1.22-aud | **Not tested** |

The tight fit and positive but small timing margin do not guarantee
hardware stability. Quartus warnings remain (including clock/PLL and
constraint warnings). The functional CPU and host tests do not model
actual electrical HDMI or prove that this firmware fixes the Philips
50PUS8545/12 blackouts.

See [PCB 1.8 qualification](../../docs/OSSC18_FW122_QUALIFICATION.md)
and [official OSSC update guide](https://junkerhq.net/xrgb/index.php/OSSC#Firmware_update).
