.PHONY: all generate_hex update_mif generate_firmware assemble_ossc neoossc-firmware

all: generate_firmware

generate_hex: bin2hex
	$(MAKE) -C ../software/sys_controller generate_hex

update_mif: generate_hex
	cd .. && quartus_cdb ossc --update_mif

assemble_ossc: update_mif
	cd .. && quartus_asm ossc

generate_firmware: neoossc-firmware

bin2hex: bin2hex.c
	$(CC) bin2hex.c -o bin2hex

create_fw_img: create_fw_img.c
	$(CC) create_fw_img.c -o create_fw_img

PYTHON ?= python3
NEOOSSC_BUILD_ARGS ?= --sources . --output ../neoossc-builds

neoossc-firmware:
	cd .. && $(PYTHON) tools/build_custom_firmware.py $(NEOOSSC_BUILD_ARGS)

# vim: set noet ts=2 sw=2 sts=2
