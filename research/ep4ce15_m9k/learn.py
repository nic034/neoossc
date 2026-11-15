"""Learn M9K logical-bit -> physical-bit mapping from controlled probes.

Only CRC-checked configuration regions are used. Random patterns are held-out
oracles; a map is accepted only with exactly one verified cell per logical bit.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import re
import runpy
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
TOTAL=56*2048*4


def random_bits(seed):
    rng=random.Random(seed)
    words=np.fromiter((rng.getrandbits(4) for _ in range(TOTAL//4)),dtype=np.uint8,count=TOTAL//4)
    return ((words[:,None] >> np.arange(4,dtype=np.uint8))&1).reshape(-1)


def fit_mapping(zero,ones,planes,held_out,total=TOTAL):
    base=np.unpackbits(np.frombuffer(zero,dtype=np.uint8),bitorder='little')
    all_one=np.unpackbits(np.frombuffer(ones,dtype=np.uint8),bitorder='little')
    if len(base)!=len(all_one):raise ValueError('Probe size changed')
    positions=np.flatnonzero(base^all_one)
    codes=np.zeros(len(positions),dtype=np.uint32)
    for index,sample in enumerate(planes):
        bits=np.unpackbits(np.frombuffer(sample,dtype=np.uint8),bitorder='little')
        if len(bits)!=len(base):raise ValueError('Probe size changed')
        codes|=(bits[positions]^base[positions]).astype(np.uint32)<<index
    keep=codes<total
    checked=0
    for sample,expected in held_out:
        bits=np.unpackbits(np.frombuffer(sample,dtype=np.uint8),bitorder='little')
        if len(bits)!=len(base):raise ValueError('Probe size changed')
        selected=np.flatnonzero(keep)
        keep[selected]&=((bits[positions[selected]]^base[positions[selected]])==expected[codes[selected]])
        checked+=1
    pos=positions[keep];code=codes[keep]
    counts=np.bincount(code,minlength=total)
    report=dict(logical_bits=total,candidate_physical_cells=len(positions),
                accepted_cells=len(pos),missing_bits=int(np.sum(counts==0)),
                ambiguous_bits=int(np.sum(counts>1)),held_out_patterns=checked,
                full_mapping=bool(np.all(counts==1) and checked>=16))
    if not report['full_mapping']:return None,None,report
    mapping=np.zeros(total,dtype='<u4');mapping[code]=pos
    polarity=base[mapping]
    return mapping,polarity,report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('project',type=Path)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    mod=runpy.run_path(str(ROOT/'tools/neoossc_riscv_bench.pyw'))
    provenance=[]
    def region(name):
        path=a.project/(name+'.rbf');data=path.read_bytes()
        value,info=mod['find_config_crc_run'](data)
        provenance.append(dict(path=path.name,sha256=hashlib.sha256(data).hexdigest(),region=info))
        return value
    zero=region('zero');ones=region('ones')
    planes=[region('plane_%d'%i) for i in range((TOTAL-1).bit_length())]
    seeds=list(range(19000,19016))
    held_out=[(region('random_%d'%seed),random_bits(seed)) for seed in seeds]
    mapping,polarity,report=fit_mapping(zero,ones,planes,held_out)
    a.output.mkdir(parents=True,exist_ok=True)
    report.update(device='EP4CE15E22C8',mode='SP_4x2048',probes=provenance,
                  source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  hardware_tested=False,flash_permission=False)
    sites=[]
    for line in (a.project/'output_files/probe.fit.rpt').read_text(encoding='latin-1').splitlines():
        bank=re.search(r'altsyncram:ram(\d+)\|',line)
        location=re.search(r'M9K_X\d+_Y\d+_N\d+',line)
        if bank and location:sites.append(dict(bank=int(bank[1]),location=location[0]))
    sites=sorted({x['bank']:x for x in sites}.values(),key=lambda x:x['bank'])
    if len(sites)!=56 or len({x['location'] for x in sites})!=56:
        raise ValueError('Fitter report must identify 56 distinct physical sites')
    if len({x['region']['bytes'] for x in provenance})!=1:
        raise ValueError('CRC region geometry changed between probes')
    report.update(sites=sites,region_bytes=len(zero),frame_size=255,
                  frame_count=provenance[0]['region']['frame_count'])
    if mapping is not None:
        packed=np.packbits(polarity,bitorder='little').tobytes()
        (a.output/'physical_bits.u32le').write_bytes(mapping.tobytes())
        (a.output/'zero_polarity.bits').write_bytes(packed)
        report.update(mapping_sha256=hashlib.sha256(mapping.tobytes()).hexdigest(),
                      polarity_sha256=hashlib.sha256(packed).hexdigest())
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='probes'},indent=2))
    raise SystemExit(0 if mapping is not None else 2)


if __name__=='__main__':main()
