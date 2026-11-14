"""Analyze explicitly supplied observed LUT masks; never infer physical provenance."""
import argparse
import json
from pathlib import Path
from lut_fixture_design import candidates

TABLES = (0x6996, 0x8e2d, 0x4b17, 0xaaaa)

def analyze(data):
    if data.get('common_mapping_confirmed') is not True:
        raise ValueError('common mapping must be independently confirmed before combining observations')
    records = data.get('observations')
    if not isinstance(records, list) or not records:
        raise ValueError('nonempty observations required')
    pairs = []
    seen = set()
    for r in records:
        if type(r.get('fixture')) is not int or r['fixture'] not in range(4) or r['fixture'] in seen:
            raise ValueError('fixture index must be unique and in 0..3')
        raw = r.get('raw_mask')
        if not isinstance(raw, str) or len(raw) != 4 or any(c not in '0123456789abcdefABCDEF' for c in raw):
            raise ValueError('raw_mask must be four hexadecimal digits')
        if not isinstance(r.get('provenance'), str) or not r['provenance'].strip():
            raise ValueError('provenance required')
        seen.add(r['fixture'])
        pairs.append((TABLES[r['fixture']], int(raw,16)))
    found = candidates(pairs)
    return {'status': 'inconsistent' if not found else ('unique_in_model' if len(found)==1 else 'ambiguous'),
            'candidate_count':len(found), 'candidates':[{'permutation':list(p),'input_inversion':i,'output_inversion':o} for p,i,o in found],
            'qualification':'Conditional on supplied observations and shared mapping; no hardware verification implied.'}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('observations',type=Path)
    args=parser.parse_args()
    try:
        result=analyze(json.loads(args.observations.read_text()))
    except (ValueError, TypeError, KeyError, OSError) as e:
        parser.error(str(e))
    print(json.dumps(result,indent=2))
    return 2 if result['status']=='inconsistent' else 0
if __name__=='__main__':
    raise SystemExit(main())
