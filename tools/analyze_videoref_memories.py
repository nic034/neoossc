#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Inventory VIDEOREF M10K initialization and routing before identifying video LUTs.
No firmware code is modified. RAM row/bit numbers remain physical model labels.
"""
import argparse
from collections import Counter,defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import sqlite3

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'research/videoref/memory'
PIN='de01f8ed2fc654c8035c9c36c4672fe071ed0045'
SELECTED=('TRUE_DUAL_PORT','A_DATA_WIDTH','B_DATA_WIDTH','A_OUTPUT_SEL','B_OUTPUT_SEL',
          'DISABLE_UNUSED','TOP_W_SEL','BOT_W_SEL','TOP_W_INV','BOT_W_INV')

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def definitions(path):
    fields={};ram=[];current=None
    for lineno,line in enumerate(path.read_text().splitlines(),1):
        p=line.split()
        if not p:continue
        if not line[0].isspace():
            current=None
            if p[0]=='g' and p[1].upper() in SELECTED:
                current=dict(kind=p[2],coords=[tuple(map(int,v.split('.'))) for v in p[3:]],
                             choices={},line=lineno)
                fields[p[1].upper()]=current
            elif p[:2]==['m','ram']:
                if p[2]!='r-:40':raise ValueError('unexpected M10K RAM shape')
                current='ram'
        elif current=='ram':
            if p[0]!='*' or len(p)!=41:raise ValueError('bad RAM coordinate row')
            ram.append([tuple(map(int,v.split('.'))) for v in p[1:]])
        elif isinstance(current,dict):
            current['choices'][int(p[0],16)]=p[1].upper()
    if len(ram)!=256 or set(fields)!=set(SELECTED):raise ValueError('incomplete M10K map')
    if len(set(v for row in ram for v in row))!=10240:raise ValueError('duplicate RAM coordinate')
    return fields,ram

def check_generated_map(path,ram):
    text=path.read_text()
    body=re.search(r'bm_m10k\[\]\s*=\s*\{(.*?)\n\};',text,re.S)[1]
    row=re.search(r'\{\s*RAM,\s*256,\s*40,\s*MT_RAM,\s*0,\s*0,\s*(\d+),',body)
    if not row:raise ValueError('unexpected generated RAM declaration')
    offset=int(row[1]);array=re.search(r'bmux_cram_bpos\[\]\s*=\s*\{(.*?)\n\};',text,re.S)[1]
    values=list(map(int,re.findall(r'\d+',array)))
    selected=list(zip(values[2*offset:2*(offset+10240):2],values[2*offset+1:2*(offset+10240):2]))
    if selected!=[v for row in ram for v in row]:raise ValueError('text/generated RAM map disagreement')
    return dict(coordinates_crosschecked=10240,generated_bit_offset=offset)

def frame_location(meta,model,x,y,coord):
    dx,dy=coord
    bx=model['x_to_bx'][x]+dx
    by=2+86*y+dy
    chunk,within=divmod(by+meta['padding']-32,model['frame']-7)
    position=224+(31^chunk)+32*within
    return bx*meta['frame_bytes']+position//8,position%8

def read_coords(frames,meta,model,x,y,coords):
    value=0
    for i,coord in enumerate(coords):
        byte,bit=frame_location(meta,model,x,y,coord)
        if not 0<=byte<len(frames):raise ValueError('CRAM coordinate outside frames')
        value|=((frames[byte]>>bit)&1)<<i
    return value

def classify_words(words):
    if len(words)!=256 or any(not 0<=v<1<<40 for v in words):raise ValueError('incomplete/invalid RAM rows')
    count=len(set(words))
    return dict(unique_words=count,uniform_word=f'{words[0]:010x}' if count==1 else '',
                # This is a content property, never a gamma/mask classifier.
                nonuniform=count!=1,
                raw_sha256=hashlib.sha256(b''.join(v.to_bytes(5,'little') for v in words)).hexdigest())

def analyze(checkpoint,output=OUT):
    checkpoint=checkpoint.resolve();verified={}
    manifest={}
    for line in (checkpoint/'SHA256SUMS').read_text().splitlines():
        h,p=line.split(None,1);manifest[p.lstrip('*')]=h
    def checked(name):
        p=checkpoint/name;actual=sha(p)
        if manifest.get(name)!=actual:raise ValueError('checkpoint hash mismatch: '+name)
        verified[name]=actual;return p
    fields,ram=definitions(checked('reference/m10k-mux.txt'))
    map_audit=check_generated_map(checked('reference/bmux-data.cc'),ram)
    models=json.loads(checked('reference/models.json').read_text())
    checked('reference/cyclonev.h');checked('reference/mux_to_source.py')
    checked('reference/mistral_main_original.cc')
    mlab_text=checked('reference/mlab-mux.txt').read_text()
    mode_coords={}
    for line in mlab_text.splitlines():
        tokens=line.split()
        if tokens[:2] in (['i','tmode'],['i','bmode']):
            mode_coords[tokens[1]]=[tuple(map(int,v.split('.'))) for v in tokens[3:]]
    if set(mode_coords)!= {'tmode','bmode'}:raise ValueError('MLAB mode map missing')
    summaries={};inventory=[];examples={};address_groups={}
    for key in ('ce','pro'):
        meta=json.loads(checked(f'results/{key}/summary.json').read_text())
        frames=checked(f'results/{key}/cram_frames.bin').read_bytes();model=models[meta['die']]
        if hashlib.sha256(frames).hexdigest()!=meta['framed_sha256']:raise ValueError('framed digest mismatch')
        con=sqlite3.connect(checked(f'results/ir/{key}.sqlite').as_uri()+'?mode=ro',uri=True)
        blocks=defaultdict(dict);settings=defaultdict(dict)
        for target,value,line in con.execute("SELECT target,value,line FROM config WHERE target LIKE 'M10K.%'"):
            block,field=target.split(':')
            if field.startswith('RAM.'):
                idx=int(field[4:])
                if idx in blocks[block]:raise ValueError('duplicate RAM row')
                blocks[block][idx]=(int(value.replace('.',''),16),line)
            elif field in SELECTED:settings[block][field]=(value,line)
        # Stream the BT to verify every M10K RAM source line, independent of SQLite formatting.
        bt=checked(f'results/routing/{key}.bt');bt_ram_count=0
        with bt.open() as stream:
            for lineno,line in enumerate(stream,1):
                if not line.startswith('s M10K.'):continue
                _,target,value=line.split(';')[0].split();block,field=target.split(':')
                if field.startswith('RAM.'):
                    idx=int(field[4:]);expected=blocks[block][idx]
                    if expected!=(int(value.replace('.',''),16),lineno):raise ValueError('BT RAM provenance mismatch')
                    bt_ram_count+=1
                elif field in SELECTED and settings[block][field]!=(value,lineno):
                    raise ValueError('BT setting provenance mismatch')
        inputs=defaultdict(list);outputs=defaultdict(list)
        for source,dest,line in con.execute("SELECT source_name,destination_name,line FROM corrected_named_frontier "
                 "WHERE source_name LIKE 'M10K.%' OR destination_name LIKE 'M10K.%'"):
            edge=dict(source=source,destination=dest,line=line)
            if dest.startswith('M10K.'):inputs[dest.split(':')[0]].append(edge)
            if source.startswith('M10K.'):outputs[source.split(':')[0]].append(edge)
        checked(f'results/routing/{key}_frontier.txt')
        candidates=[];all_words=Counter();explicit_fields=0;field_checks=0;word_checks=0
        for block in sorted(blocks):
            if set(blocks[block])!=set(range(256)):raise ValueError('missing/extra RAM row')
            _,x,y=block.split('.');x,y=int(x),int(y)
            words=[]
            for index,coords in enumerate(ram):
                raw=read_coords(frames,meta,model,x,y,coords)
                if raw!=blocks[block][index][0]:raise ValueError(f'physical RAM mismatch {block}:{index}')
                words.append(raw);word_checks+=1
            content=classify_words(words);all_words.update(words)
            decoded={}
            for field,definition in fields.items():
                raw=read_coords(frames,meta,model,x,y,definition['coords']);field_checks+=1
                value=definition['choices'].get(raw) if definition['choices'] else str(raw)
                if value is None:raise ValueError('unsupported M10K field encoding')
                if field in settings[block]:
                    if settings[block][field][0].upper()!=value:raise ValueError('physical setting mismatch')
                    explicit_fields+=1
                decoded[field]=value
            groups_in=defaultdict(list);groups_out=defaultdict(list)
            for edge in inputs[block]:groups_in[edge['destination'].split(':')[1].split('.')[0]].append(edge)
            for edge in outputs[block]:groups_out[edge['source'].split(':')[1].split('.')[0]].append(edge)
            addr_sources=len({e['source'] for e in groups_in['ADDRB']})
            address_pins=len({e['destination'] for e in groups_in['ADDRB']})
            outpins=len({e['source'] for e in groups_out['DATABOUT']})
            candidate=(address_pins==8 and addr_sources==8 and outpins>=8)
            record=dict(variant=key,block=block,**content,**decoded,
                b_address_routed_pins=address_pins,b_address_distinct_sources=addr_sources,
                b_data_output_routed_pins=outpins,b_data_output_routes=len(groups_out['DATABOUT']),
                wren_routed_pins=len(groups_in['WREN']),
                input_routes=len(inputs[block]),output_routes=len(outputs[block]),
                geometry_candidate=candidate)
            inventory.append(record)
            if candidate:candidates.append(dict(record,input_routes=inputs[block],output_routes=outputs[block],
                qualification='geometry-only candidate; input values, dynamic writes, table role and port polarity unresolved'))
        shared=defaultdict(list)
        for candidate in candidates:
            signature=tuple(sorted((e['destination'].split(':')[1],e['source']) for e in candidate['input_routes']
                                    if ':ADDRB.' in e['destination']))
            shared[signature].append(candidate['block'])
        address_groups[key]=[dict(blocks=members,address_sources=[dict(port=p,source=s) for p,s in signature],
                                 qualification='same named routing sources; no timing, value or video-role equivalence claimed')
                             for signature,members in sorted(shared.items())]
        # Re-read MLAB mode bits and compare the checked CSV, including omitted BT settings.
        mlab_modes=defaultdict(dict)
        with checked(f'results/{key}/logic_settings.csv').open() as stream:
            for row in csv.DictReader(stream):
                if row['type']=='MLAB' and row['field'] in ('tmode','bmode'):
                    cell=(int(row['tile_x']),int(row['tile_y']),int(row['alm']))
                    mlab_modes[cell][row['field']]=int(row['raw_hex'],16)
        if any(set(v)!= {'tmode','bmode'} for v in mlab_modes.values()):raise ValueError('missing MLAB mode pair')
        mlab_fields_checked=0
        for (x,y,alm),values in mlab_modes.items():
            for field,value in values.items():
                coordinates=[(dx,85-8*alm-dy if alm<5 else 8*(alm-5)+dy) for dx,dy in mode_coords[field]]
                if read_coords(frames,meta,model,x,y,coordinates)!=value:
                    raise ValueError('MLAB mode bit/CSV disagreement')
                mlab_fields_checked+=1
        ram_mode=sum(v['tmode']==8 or v['bmode']==8 for v in mlab_modes.values())
        rom_mode=sum(v['bmode']==12 for v in mlab_modes.values())
        summaries[key]=dict(m10k_blocks=len(blocks),ram_words_crosschecked=word_checks,
            ram_bits_crosschecked=word_checks*40,bt_ram_lines_checked=bt_ram_count,
            global_fields_read=field_checks,explicit_global_fields_crosschecked=explicit_fields,
            raw_word_histogram={f'{word:010x}':count for word,count in sorted(all_words.items())},
            geometry_candidates=len(candidates),
            shared_address_group_sizes=sorted([len(members) for members in shared.values()],reverse=True),
            mlab_cells_scanned=len(mlab_modes),mlab_mode_fields_reread=mlab_fields_checked,
            mlab_ram_mode_cells=ram_mode,mlab_rom_mode_cells=rom_mode,
            limitations=['initial configuration only; no runtime RAM capture',
                         'geometry is not a video-function identification',
                         'M10K row order not proven to be logical read-address order',
                         'no MLAB global RAM controls modeled; no distributed ROM search',
                         'unrouted WREN is not proof of no writes'])
        # Full routing for three representative geometry candidates per variant, deterministic selection.
        examples[key]=candidates[:3]
        con.close()
    output.mkdir(parents=True,exist_ok=True)
    with (output/'m10k_inventory.csv').open('w') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(inventory[0]));writer.writeheader();writer.writerows(inventory)
    result=dict(scope='M10K initial raw content and geometry; not an effect port',
        mistral_commit=PIN,mux_map=map_audit,variants=summaries,input_sha256=verified,
        bmux_source=dict(path='research/videoref/reference/cv-bmux.cc',sha256=sha(ROOT/'research/videoref/reference/cv-bmux.cc'),
            url=f'https://github.com/Ravenslofty/mistral/blob/{PIN}/libmistral/cv-bmux.cc'),
        videoref_video_block_identified=False,firmware_modified=False,
        target_scope=dict(input='Neo Geo RGBS',output='OSSC HDMI',
                          scope_contract='docs/NEOGEO_RGBS_SCOPE.json',
                          candidates_qualified_for_rgbs=False))
    (output/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    (output/'shared_address_groups.json').write_text(json.dumps(address_groups,indent=2)+'\n')
    (output/'candidate_routes.json').write_text(json.dumps(examples,indent=2)+'\n')
    print(json.dumps(summaries,indent=2));return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('checkpoint_root',type=Path)
    parser.add_argument('--output',type=Path,default=OUT);args=parser.parse_args()
    analyze(args.checkpoint_root,args.output)
