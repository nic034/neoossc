# NeoOSSC 1.22-n4hdr3 source

The current source targets **OSSC Classic PCB 1.8.x** with Cyclone IV E
**EP4CE15E22C8**, derived from official OSSC 1.22-aud. It focuses on
progressive AES/MVS and arcade signals, supports progressive YPbPr on all
three inputs and RGsB on AV2, and rejects confirmed interlaced input with
**Progressive only**. The latest full FPGA and RISC-V build is published in
the [firmware root](../README.md); see [the exact build and regression evidence](../n4hdr3-evidence/README.md).
Physical cold boot, analog acquisition, HDMI stability and stock rollback
remain pending.

[Build and toolchain guide](BUILD.md) · [Current video features](../../docs/VIDEO_AND_EMULATOR.md) ·
[HDMI compatibility](../../docs/HDMI_COMPATIBILITY.md) · [QR diagnostics](../../docs/SYNC_DIAGNOSTICS.md) ·
[Bitfunx qualification](../../docs/OSSC18_FW122_QUALIFICATION.md) · [Source reconstruction history](RECONSTRUCTION_N3.md)

The [historical 1.22n3r lab candidate](https://github.com/nic034/neoossc/blob/5f0be06af479d5e778d791e61e0a58c962c9dba2/firmware/neoossc-v1.22/candidates/1.22n3r/README.md)
retains its own FPGA timing, CRC and emulated boot evidence.
