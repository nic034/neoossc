# Stock 1.12 SD and profile preflight (20 December 2026)

Historical stock 1.12 update model. The latest firmware is [n4hdr3](../firmware/README.md), for the 1.22-aud reference. The earlier image and results below are retained for traceability.

Historical qualification. The active PCB 1.8 reference is now [official 1.22-aud](OSSC18_FW122_QUALIFICATION.md).

This is a software preflight for the declared Bitfunx OSSC Classic PCB 1.8
running stock `1.12-aud`. It does not identify the actual flash chip, program
the board, or prove that the new FPGA image starts on it.

## Updater behavior checked against official source

The pinned [v1.12 firmware updater](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller/ossc/firmware.c)
reads the `OSSC` header at SD block 0, verifies its CRCs, then copies the
payload from block 1 into primary flash. Its
[SD copy loop](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller/memory/sdcard.c)
reverses each byte's bits before writing. The pinned
[flash geometry definitions](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller/memory/flash.h)
use 256-byte pages and 64 KiB erase sectors. A file copied into a FAT
directory is not the stock 1.12 update medium; this updater reads a raw image
starting at SD block 0.

The historical candidate has SHA-256
`a33021c41f1f50bb70b14ee0aae709bbad9d256d86a7de5a1a295b4711929e6c`.
The [archived copy-loop model](https://github.com/nic034/neoossc/blob/neoossc-archive-stock112/tools/model_stock112_sd_update.py) ran on this exact
image, with an **assumed** 2 MiB flash. Its
[report](../validation/n3aes-stock112-menu-2026-12-20/stock112-model.json)
records six sector erases, ending at `0x60000` (393,216 bytes), and 388,524
payload bytes. Bit-reversed readback matched the payload. The model's
profile region, starting at `0x100000`, remained untouched. These are
in-memory results, not a readback from Nicolas's board.

The new firmware sets `flashctrl_dev.flash_size` to `0x200000` in
[`av_controller.c`](../software/sys_controller/av_controller.c), and the image
preflight rejects smaller flash sizes. The exact chip on the Bitfunx board
must be identified before treating the modeled profile addresses as physical
addresses.

## Existing profile format

The stock [v1.12 profile header](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller/ossc/userdata.h)
starts with `USRDATA`, version bytes and a type, followed by packed settings.
The current 1.22 [header](../software/sys_controller/inc/userdata.h) instead
contains a name, type and item count, followed by tagged items. Reading a
stock sector as a 1.22 header can misinterpret its data. NeoOSSC now rejects
recognized 1.12 headers in either byte order and refuses to erase that sector
during a profile save. The English menu identifies such slots as
`<1.12 saved>`, reports `1.12 slot kept` if a save is attempted, and reports
`1.12 not loaded` if loading is attempted. The host checks and the
[guest menu guard](../validation/n3aes-stock112-menu-2026-12-20/legacy-menu-guard.json)
passed for both profile actions and both byte orders. A
[negative-control run](../validation/n3aes-stock112-protect-2026-12-20/legacy-guard-negative-control.json)
against the preceding candidate attempted a modeled flash command, confirming
that the guard changes the controller path.

This guard **does not convert old settings**. NeoOSSC falls back to AES
defaults when it encounters a stock profile. The modeled flash blocks all
writes, so the guest menu check proves only that the guard returns before
the write attempt; it cannot prove the hardware write path. Unknown legacy
formats and the actual bytes on the Bitfunx have not been examined.

## Hardware release still blocked

The [full build](../validation/n3aes-stock112-menu-2026-12-20/build.json)
and [AES smoke bench](../validation/n3aes-stock112-menu-2026-12-20/smoke-report.json)
pass, but both retain `flash_release_allowed: false`. Before a user-facing SD
image can be qualified, identify the board and flash component, verify the
installed firmware and a recovery path that Nicolas can actually use, and
test the complete 1.12 update, cold boot, profiles, RGBS acquisition and HDMI
on representative hardware. A valid container and in-memory copy do not
establish those outcomes.
