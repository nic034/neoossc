# OSSC JTAG for Windows x64

Program a classic OSSC hardware revision 1.8 through USB-Blaster I (`09FB:6001`). The Windows package includes the application, openFPGALoader, the EP4CE15E22 JTAG-to-SPI bridge and Zadig. Python and Quartus are optional for development and unnecessary for running the package.

## First use

1. Extract the entire ZIP into one folder and run `OSSC-JTAG/OSSC-JTAG.exe`.
2. With the OSSC powered off, connect the JTAG ribbon with pin 1 aligned. Plug the USB-Blaster into the PC and power up the OSSC.
3. Open **WinUSB Driver** to see the startup check. For a single `09FB:6001` cable that needs WinUSB, select **Set up WinUSB** and approve the Windows UAC prompt. Confirm USB ID `09FB:6001` in Zadig and select **Install Driver** or **Replace Driver** with **WinUSB** selected. The tool checks the driver again after Zadig closes. A working WinUSB installation needs no elevation. [Zadig manual](https://github.com/pbatard/libwdi/wiki/Zadig)
4. On **Programmer**, select the PCB marking `1.8`, then select **Check connection** and **Identify flash**. The expected chain has one device with IDCODE `020F20DD`. The IDCODE identifies the FPGA family. Verifying the revision requires reading the marking on the PCB. The tool blocks flash access for earlier or unconfirmed revisions.
5. Select **Back up flash** and keep the `.dump` file. The application reads all 2 MiB twice, checks the JEDEC ID in both reads, compares every byte and checks the sealed backup before saving it.
6. Select **Open file** and choose the file appropriate for the operation. **Simulate programming** is available for all accepted formats. **Program and verify** displays the selected format and the scope of the write before asking for confirmation.
7. Leave the cable connected and the OSSC powered until the final result. The bridge temporarily replaces the running FPGA configuration, so the video can pause. After a successful write, power off the OSSC, remove the JTAG ribbon and boot the board to check the firmware version.

## File formats

| File | Choose it to | Checks before it is accepted |
| --- | --- | --- |
| OSSC SD firmware `.bin` or `.img` | Update the firmware region and preserve settings and profiles | `OSSC` header, version `1.xx`, exact payload length and CRC-32 of the header and payload |
| JTAG image `.jic` | Program all 2 MiB from a JIC made for the classic OSSC 1.8 | Container layout, EP4CE15/EPCS16 target, CRC-16 and a complete image at address zero |
| Backup `.dump` or older `.osscbak` | Restore all 2 MiB from a backup of this board | ZIP structure and CRCs, 2 MiB physical image, manifest, SHA-256 and JEDEC match before programming |

The application recognizes each format by its contents. A `.dump` contains the exact physical bytes in `flash.bin`, together with `manifest.json`. For a `.bin`, the application uses the OSSC updater’s SPI byte order and erases whole 64 KiB sectors in the firmware region. It reads the existing flash before writing so that the final comparison can check the entire 2 MiB, including the bytes outside the update. A format check establishes integrity and expected layout. Choose a firmware built for your hardware revision. [OSSC firmware updater](https://github.com/marqs85/ossc/blob/v1.22/software/sys_controller/src/firmware.c) · [OSSC SD image generator](https://github.com/marqs85/ossc/blob/v1.22/tools/create_fw_img.c)

## Flash and programming checks

| JEDEC ID | SPI flash |
| --- | --- |
| `014015` | S25FL216K / S25FL116K |
| `EF4015` | W25Q16 |
| `202015` | M25P16 |
| `9D6015` | ISSI IS25LP016D, 16 Mbit |

The application rechecks the Windows driver, cable instance, JTAG IDCODE, flash identity and status before writing. The bundled engine has an explicit `9D6015` profile. The ISSI path checks the function register and requires its block protection bits to be clear. Programming requires both the engine verification and a separate readback of all 2 MiB. The progress bar shows the current phase and uses the engine’s counters when available. It reaches 100% after the requested operation and its final checks pass. [Linux SPI NOR identification](https://github.com/torvalds/linux/blob/master/drivers/mtd/spi-nor/issi.c) · [Flashrom ISSI flash parameters](https://github.com/flashrom/flashrom/blob/main/flashchips/issi.c)

On Windows, two short beeps signal a successful backup, flash comparison or completed program-and-verify operation.

Use **Save log** if a device or programming check fails. For a clone that enumerates in Windows but reads unstable IDCODEs or blocks, check the board power, ribbon and cable. The two matching reads are required to produce a backup. [Altera community discussion](https://community.altera.com/discussions/quartus-prime/compatibility-issue-or-bad-altera-usb-blasters/325752)

Physical backup, programming and readback passed on a Classic OSSC PCB 1.8 with an ISSI IS25LP016D (`9D6015`), using USB-Blaster I and WinUSB on Windows. The v0.2.2 hardware test programmed the official OSSC `1.22-aud` SD firmware in one pass. openFPGALoader verification and an independent comparison of all 2,097,152 bytes passed, including the bytes retained outside the firmware region. Cold boot and recovery with NeoOSSC lab firmware remain separate hardware qualification steps.

## Sources and tests

Run the app from source with `py -3 ossc_jtag.py` on Windows with Python 3.10+ and Tk. Keep the release’s `moteur` directory alongside the Python files for USB operations. Run the tests with `py -3 -m unittest -v test_ossc`. The released ZIP includes the engine, bridge HDL, redistribution notices and the patch for the ISSI profile. [openFPGALoader 1.2.0](https://github.com/trabucayre/openFPGALoader/tree/v1.2.0) · [OSSC 1.8 schematic](https://github.com/marqs85/ossc_pcb/blob/v1.8/doc/ossc_board.pdf) · [Altera Programmer guide](https://docs.altera.com/r/docs/683039/23.1/intel-quartus-prime-pro-edition-user-guide-programmer/download-document)
