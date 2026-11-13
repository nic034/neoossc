#!/usr/bin/env python3
"""Import qualified raw-table evidence from an extracted REA checkpoint.
Usage: python3 tools/import_videoref_reference.py /path/to/REA_VIDEOREF
No original firmware bytes are copied and no video meaning is assigned.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'research/videoref'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(source):
    records = json.loads((source/'results/functional/fragments.json').read_text())
    if len(records) != 2:
        raise ValueError('expected the two qualified reference fragments')
    evidence = []
    rtl = ['// SPDX-License-Identifier: GPL-3.0-or-later',
           '// Reconstructed RAW LUT TABLES ONLY. Port polarity and video role unknown.',
           '// Research only: excluded from ossc.qsf. See evidence.json.']
    for record in records:
        if record['polarity_resolved'] or record['video_function_identified']:
            raise ValueError('changed qualification requires a fresh review')
        key = record['variant']
        if key not in ('ce', 'pro') or record['scope'] != 'INTERNAL_LUT4_A_ONLY':
            raise ValueError('unexpected fragment scope')
        mask = int(record['mask16'], 16)
        for row in record['truth_table']:
            index = sum(row[name] << n for n, name in enumerate(('a','b','c','ta')))
            if row['y'] != ((mask >> index) & 1):
                raise ValueError('truth table disagrees with raw mask')
        config = {}
        for name, proof in record['configuration'].items():
            path = source/proof['file']
            if sha(path) != proof['sha256']:
                raise ValueError('configuration provenance hash mismatch')
            line = path.read_text().splitlines()[proof['line']-1]
            expected = f"s {record['block']}:{name}.{record['alm']} {proof['value']}"
            if line != expected:
                raise ValueError('configuration evidence mismatch')
            config[name] = dict(proof, text=line)
        destinations = {p['physical_input_port'] for p in record['inputs']}
        routes = {}
        with (source/f'results/routes_polarity/{key}_paths.csv').open() as stream:
            for row in csv.DictReader(stream):
                if row['destination'] in destinations:
                    if row['destination'] in routes:
                        raise ValueError('ambiguous input route')
                    routes[row['destination']] = row
        if set(routes) != destinations:
            raise ValueError('missing corrected input route')
        evidence.append(dict(variant=key, block=record['block'], alm=record['alm'],
            mask16=record['mask16'], mask64=record['mask64'], mode=record['mode'],
            configuration=config, inputs=record['inputs'], corrected_routes=routes,
            truth_table=record['truth_table'], polarity_resolved=False,
            video_function_identified=False, deployable=False))
        # Table indexing expresses only the documented raw LUT boundary.
        rtl += [f'module videoref_raw_{key}_lut4a(input a,b,c,ta, output y);',
                f" localparam [15:0] MASK = 16'h{mask:04x};",
                ' assign y = MASK[{ta,c,b,a}];', 'endmodule']
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT/'raw_lut4a.sv').write_text('\n'.join(rtl)+'\n')
    (OUT/'fragments.c').write_bytes((source/'results/functional/fragments.c').read_bytes())
    report = dict(checkpoint='REA_VIDEOREF_checkpoint_20261113_lot006.zip',
                  source_archive=json.loads((source/'results/source_archive.json').read_text()),
                  scope='raw_table_reference_only', fragments=evidence)
    (OUT/'evidence.json').write_text(json.dumps(report,indent=2)+'\n')
    print('Imported two raw LUT references with configuration and corrected input-route evidence')

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkpoint_root',type=Path)
    run(parser.parse_args().checkpoint_root)
