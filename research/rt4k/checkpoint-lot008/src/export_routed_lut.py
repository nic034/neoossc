"""Bind real LUT fragment input ports to audited routing boundaries.
Exports provenance and unknown LUT mapping; does not infer FF output behavior.
"""
import csv, hashlib, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def export():
    origin=ROOT/'results/functional/fragments.json'
    fragments=json.loads(origin.read_text())
    result=[]
    for fragment in fragments:
        key=fragment['variant']; route=ROOT/f'results/routes_polarity/{key}_paths.csv'
        wanted={p['physical_input_port'] for p in fragment['inputs']}
        matches={}
        with route.open() as stream:
            for lineno,row in enumerate(csv.DictReader(stream),2):
                if row['destination'] in wanted:
                    if row['destination'] in matches:raise ValueError('duplicate destination')
                    matches[row['destination']]=(lineno,row)
        inputs=[]
        for pin in fragment['inputs']:
            line,row=matches[pin['physical_input_port']]
            if row['source']!=pin['upstream_route_source']:raise ValueError('source mismatch')
            if row['status'] not in ('fixed_known_within_model','configured_known_within_mistral'):raise ValueError('unknown path')
            parity=int(row['fixed_parity'])
            if parity not in (0,1):raise ValueError('invalid parity')
            inputs.append(dict(argument=pin['argument'],source=row['resolved_source'],destination=row['destination'],parity=parity,route_csv_line=line,route_status=row['status']))
        result.append(dict(variant=key,block=fragment['block'],alm=fragment['alm'],mask=fragment['mask16'],inputs=inputs,
            route_file=str(route.relative_to(ROOT)),route_sha256=sha(route),fragment_file=str(origin.relative_to(ROOT)),fragment_sha256=sha(origin),
            mapping_valid=False,output='internal LUT4 A output before output mux',hardware_verified=False,
            qualification='routing parities known only within Mistral; LUT mapping remains unknown; source FF outputs are external inputs'))
    return result
if __name__=='__main__':
    print(json.dumps(export(),indent=2))
