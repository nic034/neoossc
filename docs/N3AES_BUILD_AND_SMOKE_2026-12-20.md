# NeoOSSC 1.22n3aes: full build and AES smoke bench (20 December 2026)

This checkpoint predates the temporary [RGB acquisition readout](AES_ACQUISITION_METER.md).
Its hashes identify the earlier candidate; the later meter build is recorded
with the readout.

This run used the local NeoOSSC source for OSSC Classic PCB 1.8,
`EP4CE15E22C8`, and a stock `1.12-aud` updater as the declared starting point.
Quartus Prime Lite 24.1std.0 build 1077 with Cyclone IV support compiled the
FPGA, GCC 14.2.0 compiled the RV32EMC controller, and the packer generated a
complete primary-slot update image. The build checked the container and booted
the CPU in the functional emulator. No hardware was connected.

| Build result | Measurement |
| --- | ---: |
| Fitter / timing | Successful; setup +0.162 ns, hold +0.101 ns, recovery +28.252 ns, removal +0.478 ns, minimum pulse width +1.579 ns |
| Logic elements | 15,124 / 15,408 (98.16%) |
| M9K blocks | 55 / 56 (98.21%) |
| Memory bits | 407,966 / 516,096 (79.05%) |
| FPGA RBF | 304,245 bytes; SHA-256 `f27ebfd9d89fb34ebda05a03ebdd845437621e907462e3522f77cc3a0c116817` |
| CPU flash image | 59,864 bytes; SHA-256 `5cbb99828d62a74a63fb8aac6fe2bdfc6bc8e67fcf77c62685b8fe30f0ab56e4` |
| Complete update image | 388,056 bytes; SHA-256 `04bb5dece5c0b34e5c4ea84d4eb83c6bbe20a30fbebede755ca295787d51c992` |

The FPGA RBF is byte-for-byte identical to the earlier `1.22n3r` lab RBF.
This is expected: the current AES changes affect the controller tables and
menus, while the production FPGA source and the checked-in timing patch are
unchanged. A fresh Quartus/TimeQuest run now confirms the complete `n3aes`
build; the earlier emulator-only hybrid image is byte-for-byte identical to
this candidate. This identity does not establish physical FPGA configuration
or hardware operation.

## Small AES smoke bench

`tests/aes_smoke/run.py` ran on the complete candidate. Its four parts passed:

1. Production C menu/framing callbacks and scanconverter/pixel RTL produced
   the [display](../validation/n3aes-2026-12-20/display_preview.png),
   [menu](../validation/n3aes-2026-12-20/menu_preview.png) and
   [color](../validation/n3aes-2026-12-20/color_preview.png) previews.
2. The sync RTL bench passed its synthetic AES 264-line and disturbance cases.
3. The complete update image passed the emulator's image/CPU/menu boot check.
4. Remote navigation selected AES wide sync and LCD BGR in the real controller
   menu code. The modeled TVP7002 register 3Dh became `96`, mask RAM words
   became `0x10c`, `0x20c`, `0x40c`, and mask enable was set. The
   [emulator menu capture](../validation/n3aes-2026-12-20/emulator-menu.png)
   shows the English LCD BGR action.

The [seven-stage C/RTL bug bench](../validation/n3aes-2026-12-20/bug-bench.json)
also passed on the final working tree. The
[build report](../validation/n3aes-2026-12-20/build.json) and
[smoke report](../validation/n3aes-2026-12-20/smoke-report.json) record the
exact result. Reproduce the smoke check with the command in
[its README](../tests/aes_smoke/README.md).

## Remaining qualification

The candidate was kept as a local build artifact; it is **not a flashable
release**. Physical validation must cover the Bitfunx board and installed
firmware identity, safe recovery from 1.12-aud, flash writes, profile
migration, repeated cold boots, AES RGBS sync and sampling, HDMI picture and
audio, and the visual controls on a display. The fit is close to the device's
logic and M9K limits, so source changes require another fit and timing check.
The build and smoke reports both keep `flash_release_allowed: false`.
