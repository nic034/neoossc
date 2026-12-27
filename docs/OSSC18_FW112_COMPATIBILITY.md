# OSSC 1.8 and the stock 1.12 updater

Historical documentation. The active build and recovery reference is [official 1.22-aud](OSSC18_FW122_QUALIFICATION.md). To reproduce the commands below, use the [archived source tree](https://github.com/nic034/neoossc/tree/neoossc-archive-stock112).

The Bitfunx hardware reference ships with stock `1.12-aud`. In the verified OSSC 1.12 source, the updater accepts the primary `OSSC` header, validates the CRCs, and copies the payload from SD block 1 to flash address zero. The user-data region starts at `0x100000`. An `OSS2` secondary image does not meet this updater's format. [Pinned upstream v1.12 source](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536)

The stock 1.12 updater reads a raw microSD image with its header at block 0. The official `fw` folder procedure applies to an installed firmware version of 1.20 or newer. [Official update procedure](https://junkerhq.net/xrgb/index.php/OSSC#Firmware_update)

## Inspect a file offline

```sh
python3 tools/check_update_image.py image.bin --source-firmware 1.12
```

The checker verifies the container, CRCs, image magic and conservative primary-slot bounds. It derives the media type from the declared installed firmware. Its pass applies to file inspection. A completed FPGA timing run and successful CPU emulation are recorded separately in the build report. [Lab build evidence](https://github.com/nic034/neoossc/blob/5f0be06af479d5e778d791e61e0a58c962c9dba2/firmware/neoossc-v1.22/candidates/1.22n3r/README.md)

The current NeoOSSC development line uses an OSSC 1.22 code base. The [stock
1.12 SD copy model and legacy profile guard](STOCK112_SD_COMPATIBILITY_MODEL.md)
provide bounded software evidence; they do not establish profile migration,
physical boot or recovery. Follow the [hardware qualification record](BITFUNX_18_FW112_VALIDATION.md)
before any hardware release.
