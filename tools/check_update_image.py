#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only container/layout preflight. A valid container is NOT boot approval."""
import argparse
import json
from pathlib import Path
import struct
import zlib
SECTOR=65536
SECONDARY=0x80000
def inspect_image(data,flash_bytes=2097152,*,source_firmware=None):
    if source_firmware not in (None,"1.12"):
        raise ValueError("unsupported source firmware qualification")
    if len(data)<512:raise ValueError('truncated header')
    key=data[:4]
    if key not in (b'OSSC',b'OSS2'):raise ValueError('invalid key')
    if source_firmware=='1.12' and key!=b'OSSC':
        raise ValueError('1.12 updater accepts only OSSC primary images; OSS2 is unsupported')
    suffix=data[6:14]
    if b'\0' not in suffix or any(v<32 or v>126 for v in suffix.split(b'\0')[0]):
        raise ValueError('unterminated/nonprintable suffix')
    hdrlen,length,crc=struct.unpack_from('>III',data,14)
    if not 26<=hdrlen<=508:raise ValueError('invalid header length')
    if zlib.crc32(data[:hdrlen])!=struct.unpack_from('>I',data,508)[0]:raise ValueError('header CRC mismatch')
    if length==0 or length>=16*SECTOR:raise ValueError('invalid payload size')
    if len(data)!=512+length:raise ValueError('payload size mismatch')
    if zlib.crc32(data[512:])!=crc:raise ValueError('payload CRC mismatch')
    address=0 if key==b'OSSC' else SECONDARY
    end=address+((length+SECTOR-1)//SECTOR)*SECTOR
    profiles=flash_bytes-16*SECTOR
    if flash_bytes<2097152 or end>profiles:raise ValueError('erase overlaps profiles / unsupported flash geometry')
    if address==0 and end>SECONDARY:raise ValueError('primary erase overlaps secondary slot')
    return dict(source_firmware_declared=source_firmware,
        image_version=f'{data[4]}.{data[5]:02d}',
        image_suffix=suffix.split(b'\0')[0].decode('ascii'),
        update_media='raw_sd_image_at_block_0' if source_firmware=='1.12' else 'not_selected',
        migration_boot_validated=False,profile_migration_validated=False,
        container_valid=True,target_slot='primary' if address==0 else 'secondary',
        flash_bytes_assumed=flash_bytes,erase_start=address,erase_end_exclusive=end,
        payload_bytes=length,trailing_word_padding_bytes=(-length)%4,
        programmed_end_exclusive=address+((length+3)//4)*4,
        profile_area_start=profiles,cpu_relocation_validated=False,fpga_boot_validated=False,
        automatic_rollback_validated=False,flash_release_allowed=False)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('image',type=Path)
    parser.add_argument('--flash-bytes',type=int,default=2097152)
    parser.add_argument('--source-firmware',choices=['1.12'],help='Declared installed firmware; not auto-detected')
    args=parser.parse_args()
    try:print(json.dumps(inspect_image(args.image.read_bytes(),args.flash_bytes,source_firmware=args.source_firmware),indent=2))
    except (ValueError,OSError) as exc:raise SystemExit(str(exc))

