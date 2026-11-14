#!/usr/bin/env python3
"""Normalize a recorded raw MLAB mask without promoting it to a video function."""
import argparse,hashlib,json
from pathlib import Path
import mlab_mask_codec as m
p=argparse.ArgumentParser();p.add_argument('checkpoint',type=Path);p.add_argument('a04',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
r=json.loads(a.a04.read_text());cell=r['cell'];raw=int(cell['lut_mask']['raw'],16)
source_hash=hashlib.sha256((a.checkpoint/'reference/polarity/nextpnr_lab.cc').read_bytes()).hexdigest()
if source_hash!=r['input_sha256']['reference/polarity/nextpnr_lab.cc']:raise ValueError('nextpnr source does not match A04 pinned evidence')
report=dict(node=r['node'],raw_mlab_mask=f'{raw:016x}',normalized_nextpnr_writer_mask=f'{m.decode(raw):016x}',roundtrip_exact=m.encode(m.decode(raw))==raw,
 actual_modes={k:cell[k]['decoded'] for k in ('tmode','bmode','arith_sel')},validated_writer_lut5_mode=m.supported_lut5_mode(cell),
 source_a04_sha256=hashlib.sha256(a.a04.read_bytes()).hexdigest(),nextpnr_source_sha256=source_hash,
 qualification='inverse of nextpnr software mask encoding only; not physical truth-table reconstruction',hardware_verified=False,video_role='unknown',integration_allowed=False,
 unresolved=['actual TMODE D_E / BMODE C_E differs from simple E_0 / E_1 encoder case','input/output inversion TODOs remain in pinned nextpnr','ALM internal output composition and asynchronous clear unresolved','application video interface and oracle absent'])
a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
