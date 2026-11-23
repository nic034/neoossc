.PHONY: generate_hex update_mif generate_firmware assemble_ossc neoossc-firmware

all: generate_firmware

generate_hex: bin2hex
	$(MAKE) -C ../software/sys_controller generate_hex

update_mif: generate_hex
	cd .. && quartus_cdb ossc --update_mif

assemble_ossc: update_mif
	cd .. && quartus_asm ossc

generate_firmware: assemble_ossc create_fw_img
	./create_fw_img ../output_files/ossc.rbf 0.86 aud-psp

bin2hex: bin2hex.c
	$(CC) bin2hex.c -o bin2hex

create_fw_img: create_fw_img.c
	gcc create_fw_img.c -o create_fw_img

PYTHON ?= python3

neoossc-firmware:
	cd .. && $(PYTHON) tools/build_custom_firmware.py $(NEOOSSC_BUILD_ARGS)

# vim: set noet ts=2 sw=2 sts=2
