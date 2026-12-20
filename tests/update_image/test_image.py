#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from tools.model_stock112_sd_update import model_stock112_copy
spec=importlib.util.spec_from_file_location('image_check',ROOT/'tools/check_update_image.py')
check=importlib.util.module_from_spec(spec);spec.loader.exec_module(check)
class UpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();p=Path(cls.tmp.name)
        subprocess.run([
            'gcc', '-O2', '-D_FORTIFY_SOURCE=2', '-Werror=format-security', '-Wformat',
            str(ROOT/'tools/create_fw_img.c'), '-o', str(p/'packer'),
        ], check=True)
        (p/'fixture.rbf').write_bytes(bytes(range(16)));(p/'fixture.bin').write_bytes(bytes(range(32)))
        subprocess.run([str(p/'packer'),'fixture.rbf','fixture.bin','0x50000','1.22','ngtest'],cwd=p,check=True,stdout=subprocess.DEVNULL)
        cls.data=(p/'ossc_1.22-ngtest.bin').read_bytes()
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_real_packer(self):
        r=check.inspect_image(self.data)
        self.assertTrue(r['container_valid']);self.assertEqual(r['erase_end_exclusive'],0x60000)
        self.assertFalse(r['flash_release_allowed'])
    def test_corruption_and_length(self):
        for offset in (0,14,18,22,508,512,len(self.data)-1):
            d=bytearray(self.data);d[offset]^=1
            with self.assertRaises(ValueError):check.inspect_image(d)
        for d in (self.data[:511],self.data[:-1],self.data+b'\0'):
            with self.assertRaises(ValueError):check.inspect_image(d)
    def test_suffix_secondary_and_layout(self):
        d=bytearray(self.data);d[:4]=b'OSS2';struct.pack_into('>I',d,508,zlib.crc32(d[:26]))
        r=check.inspect_image(d);self.assertEqual(r['erase_start'],0x80000)
        self.assertFalse(r['cpu_relocation_validated'])
        d[6:14]=b'abcdefgh';struct.pack_into('>I',d,508,zlib.crc32(d[:26]))
        with self.assertRaises(ValueError):check.inspect_image(d)
        with self.assertRaises(ValueError):check.inspect_image(self.data,1048576)
    def test_crc_valid_oversized_slot(self):
        for key,length in ((b'OSSC',0x80004),(b'OSS2',0x80004)):
            d=bytearray(self.data[:512]);d[:4]=key;payload=bytes(length)
            struct.pack_into('>II',d,18,length,zlib.crc32(payload))
            struct.pack_into('>I',d,508,zlib.crc32(d[:26]))
            with self.assertRaises(ValueError):check.inspect_image(d+payload)
    def test_source_112_primary_protocol(self):
        r=check.inspect_image(self.data,source_firmware='1.12')
        self.assertEqual(r['update_media'],'raw_sd_image_at_block_0')
        self.assertEqual(r['image_version'],'1.22')
        self.assertFalse(r['migration_boot_validated'])
        self.assertFalse(r['profile_migration_validated'])
        self.assertFalse(r['flash_release_allowed'])
        copy=model_stock112_copy(self.data)
        self.assertEqual(copy['erase_starts'],list(range(0,0x60000,0x10000)))
        self.assertEqual(copy['erased_end_exclusive'],r['erase_end_exclusive'])
        self.assertTrue(copy['readback_matches_payload'])
        self.assertTrue(copy['profile_area_unchanged'])
        self.assertFalse(copy['hardware_qualified'])
    def test_source_112_rejects_secondary(self):
        d=bytearray(self.data);d[:4]=b'OSS2';struct.pack_into('>I',d,508,zlib.crc32(d[:26]))
        self.assertTrue(check.inspect_image(d)['container_valid'])
        with self.assertRaisesRegex(ValueError,'1.12 updater'):
            check.inspect_image(d,source_firmware='1.12')
    def test_unknown_source_is_not_inferred(self):
        self.assertIsNone(check.inspect_image(self.data)['source_firmware_declared'])
        with self.assertRaises(ValueError):check.inspect_image(self.data,source_firmware='1.20')
    def test_real_packer_unaligned_tail(self):
        p=Path(self.tmp.name)
        for remainder in (1,2,3):
            (p/'tail.bin').write_bytes(bytes(range(32+remainder)))
            subprocess.run([str(p/'packer'),'fixture.rbf','tail.bin','0x50000','1.22','tail'],cwd=p,check=True,stdout=subprocess.DEVNULL)
            result=check.inspect_image((p/'ossc_1.22-tail.bin').read_bytes())
            self.assertEqual(result['trailing_word_padding_bytes'],4-remainder)
            self.assertLessEqual(result['programmed_end_exclusive'],result['erase_end_exclusive'])
            self.assertFalse(result['flash_release_allowed'])
            copy=model_stock112_copy((p/'ossc_1.22-tail.bin').read_bytes())
            self.assertTrue(copy['readback_matches_payload'])
            self.assertTrue(copy['profile_area_unchanged'])
if __name__ == '__main__':
    from test_build_custom_firmware import FirmwareBuildTests

    unittest.main(verbosity=2)

