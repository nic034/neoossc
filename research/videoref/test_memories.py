#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test memory extraction without calling uniform contents a video effect."""
import csv
import ctypes
import importlib.util
import json
from pathlib import Path
import random
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('videoref_memory',ROOT/'tools/analyze_videoref_memories.py')
memory=importlib.util.module_from_spec(spec);spec.loader.exec_module(memory)

class MemoryTests(unittest.TestCase):
    def test_uniform_is_not_gamma_or_mask(self):
        result=memory.classify_words([(1<<40)-1]*256)
        self.assertEqual(result['unique_words'],1)
        self.assertFalse(result['nonuniform'])
        self.assertEqual(result['uniform_word'],'ffffffffff')
        changed=[(1<<40)-1]*256;changed[127]^=1<<23
        self.assertTrue(memory.classify_words(changed)['nonuniform'])
        for values in ([0]*255,[0]*257,[-1]*256,[1<<40]*256):
            with self.assertRaises(ValueError):memory.classify_words(values)

    def test_asymmetric_cram_against_c_linear_oracle(self):
        # Independent representation: dense row-major CRAM vs framed bit columns.
        # The C loop follows cv-bmux.cc BM_CRAM (pinned Mistral, BSD license alongside).
        rng=random.Random(196009);sx=80;sy=256;frame=15;frame_bytes=64
        logical=bytearray(rng.randrange(256) for _ in range(sx*sy//8))
        framed=bytearray(sx*frame_bytes)
        # Invert framing by enumerating bit-lanes rather than seeking each coordinate.
        for x in range(sx):
            for lane in range(32):
                for row in range(frame-7):
                    y=lane*(frame-7)+row
                    bit=(logical[(y*sx+x)//8]>>((y*sx+x)%8))&1
                    position=224+(31-lane)+32*row
                    framed[x*frame_bytes+position//8] |= bit<<(position%8)
        source='''#include <stdint.h>
uint64_t oracle(const uint8_t *cram,unsigned base,unsigned sx,const uint16_t *bt,unsigned count){
uint64_t value=0;
for(unsigned b=0;b<count;b++){
 unsigned pos=base+bt[2*b+1]*sx+bt[2*b];
 if((cram[pos>>3]>>(pos&7))&1)value|=(uint64_t)1<<b;
}return value;
}'''
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);(folder/'oracle.c').write_text(source)
            subprocess.run(['gcc','-Wall','-Wextra','-Werror','-shared','-fPIC',str(folder/'oracle.c'),'-o',str(folder/'oracle.so')],check=True)
            fn=ctypes.CDLL(str(folder/'oracle.so')).oracle
            fn.argtypes=[ctypes.POINTER(ctypes.c_uint8),ctypes.c_uint,ctypes.c_uint,
                         ctypes.POINTER(ctypes.c_uint16),ctypes.c_uint];fn.restype=ctypes.c_uint64
            dense=(ctypes.c_uint8*len(logical)).from_buffer_copy(logical)
            model={'x_to_bx':[0,3],'frame':frame};meta={'padding':32,'frame_bytes':frame_bytes}
            for _ in range(512):
                coordinates=[(rng.randrange(0,65),rng.randrange(0,84)) for _ in range(40)]
                flat=(ctypes.c_uint16*80)(*[n for p in coordinates for n in p])
                expected=fn(dense,2*sx+3,sx,flat,40)
                self.assertEqual(memory.read_coords(framed,meta,model,1,0,coordinates),expected)
            coordinates=[(i,10) for i in range(40)]
            previous=memory.read_coords(framed,meta,model,1,0,coordinates)
            byte,bit=memory.frame_location(meta,model,1,0,coordinates[17]);framed[byte]^=1<<bit
            self.assertEqual(memory.read_coords(framed,meta,model,1,0,coordinates),previous^(1<<17))

    def test_inventory_and_limits(self):
        folder=ROOT/'research/videoref/memory'
        summary=json.loads((folder/'summary.json').read_text())
        self.assertFalse(summary['videoref_video_block_identified'])
        self.assertFalse(summary['firmware_modified'])
        self.assertEqual(summary['target_scope']['input'],'Neo Geo RGBS')
        self.assertFalse(summary['target_scope']['candidates_qualified_for_rgbs'])
        with (folder/'m10k_inventory.csv').open() as stream:rows=list(csv.DictReader(stream))
        self.assertEqual(len(rows),994)
        for key,blocks,candidates,mlabs in [('ce',393,18,6780),('pro',601,24,13380)]:
            variant=summary['variants'][key];records=[r for r in rows if r['variant']==key]
            self.assertEqual(len(records),blocks)
            self.assertEqual(variant['ram_words_crosschecked'],blocks*256)
            self.assertEqual(variant['ram_bits_crosschecked'],blocks*10240)
            self.assertEqual(variant['bt_ram_lines_checked'],blocks*256)
            self.assertEqual(sum(r['geometry_candidate']=='True' for r in records),candidates)
            self.assertEqual(variant['mlab_cells_scanned'],mlabs)
            self.assertEqual(variant['mlab_ram_mode_cells'],0)
            self.assertEqual(variant['mlab_rom_mode_cells'],0)
            self.assertTrue(all(r['uniform_word']=='ffffffffff' for r in records))
            self.assertTrue(any('runtime' in text for text in variant['limitations']))
        self.assertEqual(summary['mux_map']['coordinates_crosschecked'],10240)
        groups=json.loads((folder/'shared_address_groups.json').read_text())
        self.assertEqual(sorted(len(g['blocks']) for g in groups['ce']),[3]*6)
        self.assertEqual(sorted(len(g['blocks']) for g in groups['pro']),[3]*6+[6])
        for key,variant in summary['variants'].items():
            self.assertEqual(variant['mlab_mode_fields_reread'],2*variant['mlab_cells_scanned'])
            for group in groups[key]:
                self.assertEqual(len(group['address_sources']),8)
                self.assertEqual(len({p['source'] for p in group['address_sources']}),8)
        for row in rows:
            self.assertGreaterEqual(int(row['b_data_output_routes']),int(row['b_data_output_routed_pins']))
        self.assertEqual(summary['bmux_source']['sha256'],memory.sha(ROOT/summary['bmux_source']['path']))

if __name__=='__main__':unittest.main(verbosity=2)
