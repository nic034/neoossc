#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit the recovered VIDEOREF reference fragments BEFORE firmware integration.
Consumes an extracted REA lot006 checkpoint; writes analysis, never firmware.
"""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT/'research/videoref/analysis'
PORT_FIELDS = {'FFT0':'tdff0','FFT1':'tdff1','FFT1L':'tdff1l',
               'FFB0':'bdff0','FFB1':'bdff1','FFB1L':'bdff1l'}
CELL_RE = re.compile(r'(LAB|MLAB)\.(\d+)\.(\d+)\.(\d+):([A-Z0-9]+)')

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def table_properties(mask):
    if not 0 <= mask < 65536:
        raise ValueError('not a LUT4 table')
    values = [(mask >> i) & 1 for i in range(16)]
    support, signs, influences = [], {}, {}
    for bit, name in enumerate(('a','b','c','ta')):
        differences = [values[i|(1<<bit)]-values[i] for i in range(16) if not i&(1<<bit)]
        influences[name] = sum(v != 0 for v in differences)
        if any(differences):
            support.append(name)
        signs[name] = ('independent' if not any(differences) else
                       'increasing' if min(differences)>=0 else
                       'decreasing' if max(differences)<=0 else 'nonmonotone')
    anf = values[:]
    for bit in range(4):
        for index in range(16):
            if index & (1<<bit):
                anf[index] ^= anf[index^(1<<bit)]
    terms = [index for index, coefficient in enumerate(anf) if coefficient]
    return dict(ones=sum(values), zeros=16-sum(values), support=support,
                monotonicity=signs, influence_pairs_out_of_8=influences,
                anf_terms=terms, algebraic_degree=max((i.bit_count() for i in terms),default=0))

def parse_fields(path):
    result, current = {}, None
    for number, line in enumerate(path.read_text().splitlines(),1):
        tokens = line.split()
        if not tokens:
            continue
        if not line[0].isspace():
            current = None
            if tokens[0]=='i':
                current = dict(kind=tokens[2], coords=[tuple(map(int,v.split('.'))) for v in tokens[3:]],
                               enums={}, reference_line=number)
                result[tokens[1]] = current
        elif current is not None and current['kind'].startswith(('m:','n:')):
            current['enums'][int(tokens[0],16)] = tokens[1].upper()
    if len(result)!=27:
        raise ValueError('unexpected LAB field definition set')
    return result

def raw_field(frames, model, metadata, x, y, alm, coordinates):
    """Documented LAB geometry only. Does not apply MLAB memory permutations."""
    if not 0 <= alm < 10:
        raise ValueError('invalid ALM')
    value, locations = 0, []
    for significance,(dx,dy) in enumerate(coordinates):
        yy = 85-8*alm-dy if alm<5 else 8*(alm-5)+dy
        bx = model['x_to_bx'][x]+dx
        by = 2+86*y+yy
        chunk = (by+metadata['padding']-32)//(model['frame']-7)
        within = (by+metadata['padding']-32)%(model['frame']-7)
        position = 224+(31^chunk)+32*within
        byte = bx*metadata['frame_bytes']+position//8
        bit = position%8
        if not 0 <= byte < len(frames):
            raise ValueError('configuration coordinate outside CRAM')
        value |= ((frames[byte]>>bit)&1)<<significance
        locations.append([byte,bit])
    return value, locations

def analyze(checkpoint, output=OUTPUT):
    checkpoint = checkpoint.resolve()
    manifest = {}
    for line in (checkpoint/'SHA256SUMS').read_text().splitlines():
        value,name = line.split(None,1)
        manifest[name.lstrip('*')] = value
    verified = {}
    def checked(relative):
        path = checkpoint/relative
        actual = digest(path)
        if manifest.get(relative)!=actual:
            raise ValueError('checkpoint hash mismatch: '+relative)
        verified[relative] = actual
        return path
    definitions = parse_fields(checked('reference/lab-mux.txt'))
    models = json.loads(checked('reference/models.json').read_text())
    records = json.loads(checked('results/functional/fragments.json').read_text())
    # Inspect the exact code being qualified, as well as the configuration.
    local_code = ROOT/'research/videoref/fragments.c'
    if digest(local_code)!=digest(checked('results/functional/fragments.c')):
        raise ValueError('local reconstructed C differs from checkpoint')
    checked('reference/polarity/nextpnr_lab.cc')
    checked('reference/polarity/nextpnr_bitstream.cc')
    checked('reference/lab-doc.txt')
    checked('reference/lab-cell.svg')
    results = []
    total_crosschecks, total_explicit = 0, 0
    for record in records:
        key = record['variant']
        if key not in ('ce','pro') or record['scope']!='INTERNAL_LUT4_A_ONLY':
            raise ValueError('unexpected reference fragment')
        block, alm = record['block'], record['alm']
        _,x,y = block.split('.')
        x,y = int(x),int(y)
        meta = json.loads(checked(f'results/{key}/summary.json').read_text())
        frames = checked(f'results/{key}/cram_frames.bin').read_bytes()
        if hashlib.sha256(frames).hexdigest()!=meta['framed_sha256']:
            raise ValueError('CRAM summary hash mismatch')
        db = checked(f'results/ir/{key}.sqlite')
        con = sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)
        source = f'{block}.{alm}'
        incoming = [dict(source=s,destination=d,original_source=o,line=l)
                    for s,d,o,l in con.execute('SELECT source_name,destination_name,original_source_name,line '
                        'FROM corrected_named_frontier WHERE destination_name LIKE ? ORDER BY line',(source+':%',))]
        outgoing = [dict(source=s,destination=d,original_source=o,line=l)
                    for s,d,o,l in con.execute('SELECT source_name,destination_name,original_source_name,line FROM corrected_named_frontier '
                                            'WHERE source_name LIKE ? ORDER BY line',(source+':%',))]
        bt_name = f'results/routing/{key}.bt'
        bt_lines = checked(bt_name).read_text().splitlines()
        frontier_lines = checked(f'results/routing/{key}_frontier.txt').read_text().splitlines()
        for edge in incoming+outgoing:
            original = frontier_lines[edge['line']-1].split(';')[0].split()
            if original != [edge['original_source'],edge['destination']]:
                raise ValueError('frontier provenance mismatch')
        # All ten cells in the containing LAB plus directly routed LAB neighbors.
        cells = {f'{block}.{n}' for n in range(10)}
        excluded = set()
        for edge in incoming+outgoing:
            for port in (edge['source'],edge['destination']):
                match = CELL_RE.fullmatch(port)
                if match:
                    cell = port.split(':')[0]
                    (cells if match[1]=='LAB' else excluded).add(cell)
        raw, csv_lines, inventory = {}, {}, Counter()
        csv_path = checked(f'results/{key}/logic_settings.csv')
        with csv_path.open() as stream:
            for number,row in enumerate(csv.DictReader(stream),2):
                if row['type']!='LAB':
                    continue
                name = f"LAB.{int(row['tile_x']):03}.{int(row['tile_y']):03}.{row['alm']}"
                field,value = row['field'],int(row['raw_hex'],16)
                if field=='arith_sel':
                    inventory[f'arith_sel_raw_{value:x}']+=1
                if name in cells:
                    if field in raw.setdefault(name,{}):
                        raise ValueError('duplicate CSV field')
                    raw[name][field]=value
                    csv_lines[(name,field)] = number
        physical = {}
        context = []
        for cell in sorted(cells):
            if set(raw.get(cell,{}))!=set(definitions):
                raise ValueError('missing physical LAB settings: '+cell)
            _,cx,cy,ci = cell.split('.')
            cx,cy,ci = int(cx),int(cy),int(ci)
            explicit = {target.rsplit(':',1)[1].rsplit('.',1)[0].lower():(value,line)
                for target,value,line in con.execute("SELECT target,value,line FROM config WHERE kind='s' AND target LIKE ?",
                                                     (f'LAB.{cx:03}.{cy:03}:%',))
                if target.endswith('.'+str(ci))}
            controls = {}
            for field,definition in definitions.items():
                value,locations = raw_field(frames,models[meta['die']],meta,cx,cy,ci,definition['coords'])
                if value!=raw[cell][field]:
                    raise ValueError('CRAM/CSV disagreement: '+cell+':'+field)
                total_crosschecks+=1
                decoded = definition['enums'].get(value) if definition['enums'] else value
                proof = dict(raw_hex=hex(value),decoded=decoded,csv_line=csv_lines[(cell,field)],
                             mux_definition_line=definition['reference_line'])
                if field in explicit:
                    text,line = explicit[field]
                    expected_line = f's LAB.{cx:03}.{cy:03}:{field.upper()}.{ci} {text}'
                    if bt_lines[line-1] != expected_line:
                        raise ValueError('BT source line mismatch')
                    expected = decoded if definition['enums'] else (int(text.replace('.',''),16) if field=='lut_mask' else int(text))
                    if (text.upper() if definition['enums'] else value)!=expected:
                        raise ValueError('explicit BT/physical field disagreement: '+cell+':'+field)
                    proof['bt_explicit'] = dict(value=text,line=line,file=bt_name)
                    total_explicit+=1
                else:
                    proof['bt_explicit'] = None  # Actual bits read; never infer a default from omission.
                if cell==source:
                    proof['cram_byte_bit_locations']=locations
                    physical[field]=proof
                if field in ('arith_sel','tclk_sel','bclk_sel',*PORT_FIELDS.values()):
                    controls[field]=decoded
            context.append(dict(cell=cell,controls=controls))
        if (raw[source]['lut_mask']&65535)!=int(record['mask16'],16):
            raise ValueError('selected LUT table mismatch')
        for row in record['truth_table']:
            index=sum(row[name]<<bit for bit,name in enumerate(('a','b','c','ta')))
            if row['y']!=((raw[source]['lut_mask']>>index)&1):
                raise ValueError('truth table not equal to physical raw table')
        outputs = {}
        for port,field in PORT_FIELDS.items():
            outputs[port] = dict(selector=physical[field]['decoded'],
                registered_path_selected=physical[field]['decoded']=='REG',
                destinations=[e for e in outgoing if e['source']==source+':'+port])
        feedback = []
        for edge in incoming:
            if edge['source'].split(':')[0]==source:
                port=edge['source'].split(':')[1]
                feedback.append(dict(edge,source_selector=outputs.get(port,{}).get('selector'),
                                     physical_state_model_verified=False))
        results.append(dict(variant=key,cell=source,mode=record['mode'],
            raw_boolean=table_properties(int(record['mask16'],16)),physical_fields=physical,
            arithmetic_selection=physical['arith_sel']['decoded'],input_routes=incoming,
            outputs=outputs,self_feedback=feedback,neighborhood=context,
            excluded_mlab_neighbors=sorted(excluded),physical_lab_inventory=dict(inventory),
            qualification=dict(video_role='unidentified',lut_port_polarity='unresolved',
                               clock_frequency_hz=None,reset_behavior='unresolved',
                               output_equivalence='not_established',integrate_into_ossc=False)))
        con.close()
    result=dict(scope='pre-port analysis; raw configuration and routing evidence, not hardware proof',
                raw_field_crosschecks=total_crosschecks,explicit_bt_crosschecks=total_explicit,
                input_files_sha256=verified,
                reviewed_local_code_sha256={str(local_code.relative_to(ROOT)):digest(local_code),
                  'research/videoref/raw_lut4a.sv':digest(ROOT/'research/videoref/raw_lut4a.sv')},
                fragments=results)
    output.mkdir(parents=True,exist_ok=True)
    (output/'reconstruction_audit.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(raw_field_crosschecks=total_crosschecks,explicit_bt_crosschecks=total_explicit,
        fragments=[dict(cell=r['cell'],arithmetic=r['arithmetic_selection'],feedback=r['self_feedback'],
                        neighbors=len(r['neighborhood']),boolean=r['raw_boolean']) for r in results]),indent=2))
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkpoint_root',type=Path)
    parser.add_argument('--output',type=Path,default=OUTPUT)
    args=parser.parse_args()
    analyze(args.checkpoint_root,args.output)
