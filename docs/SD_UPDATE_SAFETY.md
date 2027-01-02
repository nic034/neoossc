# SD firmware update on OSSC Classic 1.8

The latest published [n4hdr3 image](../firmware/README.md) has a validated SD container, CRCs, primary-slot bounds and emulated boot. Its calculated erase range ends before 0x100000, the profile area. [Evidence](../firmware/n4hdr3-evidence/README.md). Physical flash update, profile retention and rollback remain unqualified; the following is a description of the updater, not authorization to flash.

Place one complete OSSC `.bin` image in the `fw` folder of a FAT32 or exFAT SD
card. Use the normal **Firmware → Update from SD** menu. A card with default
allocation size (4 KiB or larger clusters) is recommended. The controller's
16 KiB RAM limits its cluster map; a maximum-sized image on 512-byte or 1 KiB
clusters is refused before flash erase.

Before asking for confirmation, the updater checks the container key, header
length and CRC32, version text, word-aligned payload length, exact file size,
cluster chain and Cyclone IV bitstream fingerprint. It reads the full payload
from the card and compares its CRC32 with the header. The LCD shows **Check SD**
and a percentage bar. Only a passing image presents **CRC OK 1=Y 2=N**.

After confirmation, HDMI output pauses while code runs from controller RAM.
The LCD displays an eight-segment bar and percentage for **E** (erase), **W**
(write) and **V** (physical flash readback). The write stage rereads the SD
card with up to three attempts per sector and checks that stream's CRC32.
The verification stage reads the programmed flash and compares its CRC32 to
the original file. A mismatch or SD read failure stops before FPGA reboot and
shows **UPDATE FAILED / JTAG RECOVERY**. A successful verification starts FPGA
reconfiguration immediately; there is no countdown.

These checks do not create an automatic rollback. If the card fails after the
primary slot has been erased, recovery may require USB-Blaster JTAG. Keep a
verified backup and the official 1.22 image available. The digital build and
emulator tests do not replace a physical SD update and power-cycle test on
the OSSC 1.8.
