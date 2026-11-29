# NeoOSSC 1.22n3r lab candidate

**Target hardware** OSSC Classic PCB 1.8.x with an EP4CE15E22C8. **Status** Lab and emulator candidate. Migration from Bitfunx stock `1.12-aud` and recovery remain unqualified. Keep the candidate off hardware awaiting qualification.

[Download the full BIN · 390,292 bytes](NeoOSSC_1.22n3r_PCB18_lab-candidate.bin?raw=1)

| Check | Verified result |
|---|---|
| FPGA bitstream | 304,245 bytes, fitted by Quartus Prime Lite 24.1std.0 build 1077 |
| RISC-V application | 62,100 bytes |
| TimeQuest | Worst setup +0.162 ns, worst hold +0.101 ns |
| Container | Header and payload CRCs, primary-slot bounds, FPGA signature and RISC-V reset jump passed |
| Fast emulator | CPU boot, LCD and Neo Geo menu passed |

A second Quartus build through the standard compiler entry point produced the same binary. SHA-256 of the complete BIN

```text
2be05879977020193811af6fb762d9bc1435d61f9a8e709a69083876f49b64bd
```

```sh
sha256sum NeoOSSC_1.22n3r_PCB18_lab-candidate.bin
```

[Machine-readable build evidence](build-evidence.json) · [Fitter summary](fitter-summary.txt) · [TimeQuest summary](timequest-summary.txt)

The corresponding sources are [commit a77fdf3 and its recursive submodules](https://github.com/nic034/neoossc/tree/a77fdf3c40c75a97721c0609a9dff94078f57ddf), with the [CRT timing patch](../../../../tools/firstfit/neoossc-1.22n3r-crt-timing.patch) applied before synthesis. [Build tools and instructions](../../BUILD.md) · [Physical qualification](../../../../docs/BITFUNX_18_FW112_VALIDATION.md)
