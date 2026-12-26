# NeoOSSC 1.22-n4syncu LAB candidate, 2026-12-26 21:59 UTC

This lab build targets the **OSSC Classic PCB 1.8** with an EP4CE15E22C8 FPGA.
It includes Gen Lock Line2x and the five Infos pages under Diagnostics.
[Download the BIN](20261226-215924Z_NeoOSSC_1.22-n4syncu_PCB18_candidat.bin?raw=1)

- Source [`8d2114a`](https://github.com/nic034/neoossc/commit/8d2114a0254d746806f0b5ab9a1eade6f5f4a792).
- Image size 429,280 bytes. SHA-256 `f15c0a05f21952b8b29d14d42691483662caf22f5cc7e3e375159bc575b2add3`.
- Quartus Prime Lite 24.1, seed 17. **494 of 15,408 logic elements free (3.21%)**. Worst setup slack +0.158 ns and hold slack +0.101 ns.
- Header and payload CRCs, primary-slot bounds and emulated controller boot passed.
  The BIN matches the image used for the digital 240p/288p Gen Lock checks byte for byte.

Cold boot, analog acquisition, HDMI, physical update and recovery with this
candidate remain to be qualified on a board. [Qualification record](../../../../../docs/OSSC18_FW122_QUALIFICATION.md)
