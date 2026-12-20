# NeoOSSC 1.22n3aes source

The current source targets **OSSC Classic PCB 1.8.x** with Cyclone IV E **EP4CE15E22C8**. It focuses on Neo Geo AES 240p RGBS, native framing, AES sync tolerance, CRT/LCD looks, temporary RGB acquisition diagnostics and English menus. A full Quartus/RISC-V build passes, and its complete candidate boots in the functional emulator. The FPGA RBF is byte-identical to the earlier lab RBF; the AES changes are in the controller. [Current build and smoke evidence](../../docs/AES_ACQUISITION_METER.md). The Bitfunx board and upgrade from its installed 1.12-aud remain unqualified.

The full [1.22n3r lab candidate](candidates/1.22n3r/README.md) passed its earlier FPGA timing, image, CRC and emulated CPU boot checks. It does not contain the AES-only changes. A Bitfunx PCB 1.8 with stock `1.12-aud` remains the target for physical qualification. The pinned `1.22ng03` option is a separate historical build target in the Windows bench.

[Build and toolchain guide](BUILD.md) · [Current video features](../../docs/VIDEO_AND_EMULATOR.md) · [Bitfunx qualification](../../docs/BITFUNX_18_FW112_VALIDATION.md) · [Source reconstruction history](RECONSTRUCTION_N3.md)
