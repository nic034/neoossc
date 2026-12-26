#!/usr/bin/env python3
"""Reproducible ROM of the existing n3r gamma, not new curves."""
from pathlib import Path
import argparse, re, hashlib
ROOT = Path(__file__).resolve().parent
SOURCE_BLOB = 'da3f4b66f20eb53408b4f0a13fb436d47a7444df'
KNOTS = (
    (0,24,44,62,79,95,111,127,142,157,172,186,200,214,228,242,255),
    (0,11,23,37,52,67,83,99,115,132,149,166,184,202,220,238,255),
    (0,6,15,27,39,53,68,84,101,118,136,155,174,194,214,235,255),
)

def check_source(path):
    data = path.read_bytes()
    sha = hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()
    assert sha == SOURCE_BLOB, (sha, SOURCE_BLOB)
    source = data.decode('utf-8')
    found = {int(a): int(b) for a,b in re.findall(r"7'd(\d+): knot=8'd(\d+);",source)}
    assert len(found) == 51
    assert tuple(tuple(found[m*32+i] for i in range(17)) for m in range(1,4)) == KNOTS
    assert 'sum={5\'b0,a}*(13\'d16-{9\'b0,v[3:0]})+{5\'b0,b}*{9\'b0,v[3:0]}+13\'d8;' in source
    print('PASS exact original source blob and knots')

def reference(mode, v):
    if mode == 0 or v == 255:
        return v
    i, f = divmod(v,16)
    a,b = KNOTS[mode-1][i:i+2]
    return ((a*(16-f) + b*f + 8) >> 4) & 255

def alternate(mode, v):
    if not mode or v == 255:
        return v
    i,f = divmod(v,16)
    a,b = KNOTS[mode-1][i:i+2]
    return a + ((b-a)*f+8)//16

def level(mode,v):
    if mode == 1: return v + ((255-v)>>5)
    if mode == 2: return min(255, max(0,v-8)*17//16)
    if mode == 3: return (v*15+8)//16
    return v

def run(write=False):
    values = [alternate(m,v) for m in range(4) for v in range(256)]
    content = ''.join(f'{v:02x}\n' for v in values)
    if write:
        (ROOT/'gamma.hex').write_text(content,encoding='ascii')
    assert (ROOT/'gamma.hex').read_text(encoding='ascii') == content, 'ROM differs from generator'
    actual = [int(x,16) for x in (ROOT/'gamma.hex').read_text().split()]
    assert len(actual) == 1024
    for m in range(4):
        curve = actual[m*256:(m+1)*256]
        assert curve[0]==0 and curve[-1]==255
        assert all(a<=b for a,b in zip(curve,curve[1:]))
        for v in range(256): assert curve[v] == reference(m,v)
    print('PASS 1024 gamma entries, 4 monotonic curves, exact integer equivalence')
    for lev in range(4):
        for m in range(4):
            for v in range(256):
                assert actual[m*256+level(lev,v)] == reference(m,level(lev,v))
    print('PASS 4096 level/gamma/input combinations in software model')
    print('ROM SHA256:', hashlib.sha256((ROOT/'gamma.hex').read_bytes()).hexdigest())
    print('NOTE: HDL simulation, M9K inference and pipeline integration are NOT validated by this test.')

if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('--write',action='store_true');p.add_argument('--source',type=Path);a=p.parse_args()
    if a.source: check_source(a.source)
    run(a.write)
