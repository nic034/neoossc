# OSSC v1.12 — exact upstream HEX generation recipe (verified 2026-11-21)

Source: `marqs85/ossc` tag `v1.12`, `software/sys_controller/Makefile` Git blob `1a919fe175c89981e61bf16a5458c4ab22652ded`, lines 764 and 1144-1151. Upstream `tools/bin2hex.c` fetched from same tag.

The **exact** rule is:

```make
RV_OBJCOPY = riscv64-unknown-elf-objcopy

mem_init/sys_onchip_memory2_0.hex: sys_controller.elf
	$(RV_OBJCOPY) --change-addresses -0x10000 -O binary --gap-fill 0 $< mem_init/sys_onchip_memory2_0.bin
	../../tools/bin2hex 4 mem_init/sys_onchip_memory2_0.bin mem_init/sys_onchip_memory2_0.hex

.PHONY: mem_init_generate_new
mem_init_generate_new: mem_init/sys_onchip_memory2_0.hex

.PHONY: generate_hex
generate_hex: clean mem_init_generate_new
```

The upstream `tools/bin2hex.c` emits Intel HEX records of width 4 with byte order reversed **inside each record**. For an independent round-trip verifier, parse Intel HEX checksums and reverse each 4-byte data record to reconstruct original binary words. Do not interpret Intel HEX addresses as CPU addresses without applying base `0x10000`.

## Source availability checked
- Upstream tag `v1.12` `software/sys_controller/sys_controller.elf`: **404**, not checked into the repository.
- Upstream tag `v1.12` `software/sys_controller/mem_init/sys_onchip_memory2_0.hex`: **404**, generated artifact not checked in.
- Upstream `README.md` confirms prerequisites RISC-V GNU toolchain and Picolibc and command `make generate_hex`.
- A v1.12 source build would produce a **recompiled candidate**, not proof of bit-for-bit identity to stock Bitfunx 1.12-aud.

## Authenticity gate
Before treating any generated HEX as an oracle for the missing CPU regions `0x12000..0x13fff` and `0x14000..0x15fff`, compare its known `0x10000`, `0x16000`, and `0x18000` blocks with the 8192-byte physical M9K checkpoint bytes and their pinned SHA256. Require independent stock provenance; matching source tag or toolchain alone is insufficient.

No HEX, ELF, CPU image, or firmware bytes were generated in this investigation. No native/RTL/hardware tests were executed.

**NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false**.
