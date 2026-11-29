# NeoOSSC 1.22n3r

The firmware targets **OSSC Classic PCB 1.8.x** with Cyclone IV E **EP4CE15E22C8**. It focuses on 240p/480p RGBS, Neo Geo framing, CPS2 384-column sampling, and CRT rendering.

The full [1.22n3r lab candidate](candidates/1.22n3r/README.md) passed the FPGA timing checks, image and CRC inspection, and the emulated CPU boot and menu checks. A Bitfunx PCB 1.8 with stock `1.12-aud` remains the target for physical qualification. The old n3 CPU fixture belongs to the historical emulator tests. The pinned `1.22ng03` option is still a separate build target in the Windows bench.

[Build and toolchain guide](BUILD.md) · [Current video features](../../docs/VIDEO_AND_EMULATOR.md) · [Bitfunx qualification](../../docs/BITFUNX_18_FW112_VALIDATION.md) · [Source reconstruction history](RECONSTRUCTION_N3.md)
