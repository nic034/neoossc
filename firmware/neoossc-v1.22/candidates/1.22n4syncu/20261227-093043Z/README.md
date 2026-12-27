# NeoOSSC 1.22-n4syncu Release Candidate

Built on 2026-12-27 09:30:43 UTC for the **OSSC Classic PCB 1.8** with an EP4CE15E22C8.
The same BIN is recognized by OSSC JTAG and the OSSC SD updater.
[Download the BIN](20261227-093043Z_NeoOSSC_1.22-n4syncu_PCB18_candidat.bin?raw=1)

- Source commit [4873ec9](https://github.com/nic034/neoossc/commit/4873ec931fa239bb638234b12d6085ec8fa9d158).
- BIN size 429,280 bytes. SHA-256 **ad2ee5703aaa04eba42c32a93bca6ffca47d9e2423bc6fa4454326ca2209dacf**.
- Quartus Prime Lite 24.1, seed 17. **494 of 15,408 logic elements free (3.21%)**.
- TimeQuest worst setup slack +0.158 ns and hold slack +0.101 ns.
- Header and payload CRCs, primary-slot bounds, RISC-V boot and menu in emulation, and OSSC JTAG offline simulation passed.
- Menu navigation and all five Infos pages passed in emulation.

Physical cold boot, analog RGBS lock, HDMI output, profile retention and rollback remain to be verified on an OSSC Classic PCB 1.8. [Qualification record](../../../../../docs/OSSC18_FW122_QUALIFICATION.md)
