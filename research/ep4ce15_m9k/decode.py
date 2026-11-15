"""Decode calibrated SP_4x2048 banks and search an independently built prefix.

Candidate bank/lane matches are reported; no executable CPU image is fabricated.
"""
import argparse
import hashlib
import itertools
import json
import lzma
from pathlib import Path
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mapping',type=Path,required=True)
    p.add_argument('--region',type=Path,required=True)
    p.add_argument('--startup-binary',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    report=json.loads((a.mapping/'report.json').read_text())
    if not report.get('full_mapping') or report.get('device')!='EP4CE15E22C8' or report.get('mode')!='SP_4x2048':
        raise ValueError('A complete verified target/mode calibration is required')
    data=a.region.read_bytes()
    if len(data)!=report.get('region_bytes'):raise ValueError('Configuration region size incompatible')
    bits=np.unpackbits(np.frombuffer(data,dtype=np.uint8),bitorder='little')
    def read_map(name,limit):
        path=a.mapping/name
        if path.exists():data=path.read_bytes()
        else:
            compressed=path.with_name(name+'.xz').read_bytes()
            decoder=lzma.LZMADecompressor()
            data=decoder.decompress(compressed,max_length=limit+1)
            if not decoder.eof or decoder.unused_data:raise ValueError('Calibration compression bounds invalid')
        if len(data)!=limit:raise ValueError('Calibration size invalid')
        return data
    map_bytes=read_map('physical_bits.u32le',56*2048*4*4)
    polarity_bytes=read_map('zero_polarity.bits',56*2048*4//8)
    if hashlib.sha256(map_bytes).hexdigest()!=report.get('mapping_sha256') or hashlib.sha256(polarity_bytes).hexdigest()!=report.get('polarity_sha256'):
        raise ValueError('Calibration file digest mismatch')
    positions=np.frombuffer(map_bytes,dtype='<u4')
    polarity=np.unpackbits(np.frombuffer(polarity_bytes,dtype=np.uint8),bitorder='little')[:len(positions)]
    if len(positions)!=56*2048*4 or np.any(positions>=len(bits)):
        raise ValueError('Map dimensions or physical addresses incompatible')
    decoded=(bits[positions]^polarity).reshape(56,2048,4)
    nibbles=np.sum(decoded*np.array([1,2,4,8],dtype=np.uint8),axis=2,dtype=np.uint8)
    prefix=a.startup_binary.read_bytes()[:0xb8]
    if len(prefix)!=0xb8:raise ValueError('Reference startup prefix too short')
    words=np.frombuffer(prefix,dtype='<u4')
    matches=[]
    for bank in range(56):
        sample=decoded[bank,:len(words)]
        for order in itertools.permutations(range(4)):
            value=np.sum(sample[:,order]*np.array([1,2,4,8],dtype=np.uint8),axis=1,dtype=np.uint8)
            for lane in range(8):
                expected=(words>>(4*lane))&15
                if np.array_equal(value,expected):
                    matches.append(dict(bank=bank,nibble_lane=lane,bit_order=list(order)))
    a.output.mkdir(parents=True,exist_ok=True)
    for bank in range(56):(a.output/('bank_%02d.nibbles'%bank)).write_bytes(nibbles[bank].tobytes())
    result=dict(status='BANKS_DECODED_CPU_ASSEMBLY_UNVERIFIED',matches=matches,
                region_sha256=hashlib.sha256(data).hexdigest(),prefix_sha256=hashlib.sha256(prefix).hexdigest(),
                expected_prefix_bytes=len(prefix),cpu_image_reconstructed=False,
                firmware_booted=False,flash_permission=False)
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
