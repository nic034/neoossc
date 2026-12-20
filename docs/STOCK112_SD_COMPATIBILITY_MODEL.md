# Stock 1.12 SD and profile preflight (20 December 2026)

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

The current candidate has SHA-256
`d0045b3b06cb0b2881f9ef1e6e28f065283a2eccf064820fbe8bd06be3df4154`.
The [copy-loop model](../tools/model_stock112_sd_update.py) ran on this exact
image, with an **assumed** 2 MiB flash. Its
[report](../validation/n3aes-stock112-protect-2026-12-20/stock112-model.json)
records six sector erases, ending at `0x60000` (393,216 bytes), and 388,412
payload bytes. Bit-reversed readback matched the payload. The model's
profile region, starting at `0x100000`, remained untouched. These are
in-memory results, not a readback from Nicolas's board.

## Existing profile format

The stock [v1.12 profile header](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller/ossc/userdata.h)
starts with `USRDATA`, version bytes and a type, followed by packed settings.
The current 1.22 [header](../software/sys_controller/inc/userdata.h) instead
contains a name, type and item count, followed by tagged items. Reading a
stock sector as a 1.22 header can misinterpret its data. NeoOSSC now rejects
recognized 1.12 headers in either byte order and refuses to erase that sector
during a profile save. The host checks and the
[guest menu guard](../validation/n3aes-stock112-protect-2026-12-20/legacy-save-guard.json)
passed on the current candidate. A
[negative-control run](../validation/n3aes-stock112-protect-2026-12-20/legacy-guard-negative-control.json)
against the preceding candidate attempted a modeled flash command, confirming
that the guard changes the controller path.

This guard **does not convert old settings**. NeoOSSC falls back to AES
defaults when it encounters a stock profile. The modeled flash blocks all
writes, so the guest menu check proves only that the guard returns before
the write attempt; it cannot prove the hardware write path. Unknown legacy
formats and the actual bytes on the Bitfunx have not been examined.

## Hardware release still blocked

The [full build](../validation/n3aes-stock112-protect-2026-12-20/build.json)
and [AES smoke bench](../validation/n3aes-stock112-protect-2026-12-20/smoke-report.json)
pass, but both retain `flash_release_allowed: false`. Before a user-facing SD
image can be qualified, identify the board and flash component, verify the
installed firmware and a recovery path that Nicolas can actually use, and
test the complete 1.12 update, cold boot, profiles, RGBS acquisition and HDMI
on representative hardware. A valid container and in-memory copy do not
establish those outcomes.
