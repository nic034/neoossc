# NeoOSSC 1.22n3aes source

The current source targets **OSSC Classic PCB 1.8.x** with Cyclone IV E **EP4CE15E22C8**. It retains native Neo Geo AES 240p RGBS, framing, CRT/LCD looks and acquisition diagnostics while restoring PAL and interlaced RGBS timings. The installed reference is official `1.22-aud`. The rebuilt controller passes the digital tests. A full FPGA rebuild and physical qualification remain pending. [Current qualification](../../docs/OSSC18_FW122_QUALIFICATION.md)

The [historical 1.22n3r lab candidate](https://github.com/nic034/neoossc/blob/5f0be06af479d5e778d791e61e0a58c962c9dba2/firmware/neoossc-v1.22/candidates/1.22n3r/README.md) retains its own FPGA timing, CRC and emulated boot evidence. [Previous AES smoke evidence](../../docs/AES_ACQUISITION_METER.md)

[Build and toolchain guide](BUILD.md) · [Current video features](../../docs/VIDEO_AND_EMULATOR.md) · [Bitfunx qualification](../../docs/OSSC18_FW122_QUALIFICATION.md) · [Source reconstruction history](RECONSTRUCTION_N3.md)
