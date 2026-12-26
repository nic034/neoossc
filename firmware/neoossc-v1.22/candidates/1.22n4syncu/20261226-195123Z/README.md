# NeoOSSC 1.22-n4syncu LAB candidate, 2026-12-26 19:51 UTC

Target: OSSC Classic PCB 1.8, Cyclone IV EP4CE15E22C8. This is a LAB
candidate, not a hardware-qualified release.

[Download the BIN](20261226-195123Z_NeoOSSC_1.22-n4syncu_PCB18_candidat.bin)
for the NeoOSSC JTAG tool or the OSSC SD updater (`fw` directory). It uses the
primary OSSC slot. File size: **428,720 bytes** including the 512-byte header.
SHA-256: `da421945b1139d3ae7299531f45acd630ea6d6943e8cfcdbdb8efc6c78708962`.
The image checker accepted its header CRC, payload CRC, flash bounds and FPGA
fingerprint. The prior 19:36 candidate was withdrawn because its SD readback
path still wrote 32-bit words to the new byte-wide CRC peripheral.

This build adds the five-page **Infos** menu and simplifies the CRT menu.
Its SD updater checks the complete image before confirmation, displays
check/erase/write/verify progress on the LCD, compares a physical flash
readback CRC, and refuses to reboot after a mismatch. The LCD code keeps the
ST7032's per-character write delay. The Delta Island idle saver is enabled by
default; the menu, remote activity and signal return interrupt it.

Quartus Lite 24.1, seed 17: **14,794 / 15,408 LEs** (614 free), 53 / 56 M9Ks,
setup slack **+0.138 ns**, hold slack **+0.101 ns**. The byte-wide CRC32 saves
99 LEs compared with the reference fit. The full BIN booted in the peripheral
emulator; menu, Infos, RTL CRC and digital video checks passed. See the
[build report](build.json), [Fitter summary](ossc.fit.summary),
[TimeQuest summary](ossc.sta.summary), [SD updater details](../../../../../docs/SD_UPDATE_SAFETY.md)
and [FPGA logic audit](../../../../../docs/FPGA_LOGIC_AUDIT.md).

Cold boot, analog acquisition, HDMI output, SD flashing and recovery after a
failed update have not been qualified on this physical board. Keep the known
good backup, USB-Blaster JTAG cable and official 1.22-aud image available.
