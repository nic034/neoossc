"""Bounded structural decoder and raw LAB/MLAB settings extractor.
Mappings derived from Mistral (see reference/MISTRAL_LICENSE).
No routing recovery, functional netlist, or firmware source recovery is claimed.
"""
import argparse, csv, hashlib, json
from functools import lru_cache
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
MODELS=json.loads((ROOT/'reference/models.json').read_text())
CRC_TABLE=[]
for i in range(256):
    c=i
    for _ in range(8): c=(c>>1) ^ (0xa001 if c&1 else 0)
    CRC_TABLE.append(c)
def crc16(data):
    c=0xffff
    for b in data: c=(c>>8)^CRC_TABLE[(c^b)&255]
    return c

def decode(data, size):
    if size%2: raise ValueError('even output size required')
    out=bytearray(); n=0
    def nib():
        nonlocal n
        if n//2>=len(data): raise ValueError('truncated compressed input')
        v=(data[n//2]>>(4*(n%2)))&15; n+=1
        return v
    while len(out)<size:
        k=nib(); v=[nib() if k&(1<<j) else 0 for j in range(4)]
        out.extend((v[0]|v[1]<<4,v[2]|v[3]<<4))
    return bytes(out),n

def encode(data):
    if len(data)%2: raise ValueError('even input size required')
    ns=[]
    for i in range(0,len(data),2):
        v=[data[i]&15,data[i]>>4,data[i+1]&15,data[i+1]>>4]
        ns.append(sum(1<<j for j,x in enumerate(v) if x));ns.extend(x for x in v if x)
    return bytes(ns[i]|((ns[i+1] if i+1<len(ns) else 0)<<4) for i in range(0,len(ns),2))

def validate_frames(data,size,label):
    if len(data)%size: raise ValueError('partial '+label+' frame')
    for i in range(len(data)//size):
        if crc16(memoryview(data)[i*size:(i+1)*size]):raise ValueError(f'{label} CRC frame {i}')
    return len(data)//size

def load_rbf(data,die):
    m=MODELS[die]; pf=(m['frame']+2)*4; of=pf+104; np=(max(m['pram'])+m['frame']-1)//m['frame']; start=of+np*pf
    if len(data)<start: raise ValueError('truncated peripheral section')
    if data[:128]!=b'\xff'*128 or data[128:132]!=b'jjjj':raise ValueError('unsupported preamble')
    # COMPRESSION_DIS strip 6 bit 35, as specified in opt-mux.txt (b-).
    if data[0x84+35*4] & (0x80>>6): raise ValueError('uncompressed stream not supported by this extractor')
    validate_frames(data[of:start],pf,'PRAM')
    pad=(64-(m['sy']&63))^32; fb=(m['sy']+256+pad)//8
    framed,n=decode(data[start:],m['sx']*fb)
    validate_frames(framed,fb,'CRAM')
    return framed,dict(die=die,pram_frames=np,cram_frames=m['sx'],frame_bytes=fb,compression_start=start,consumed_nibbles=n,padding=pad,framed_sha256=hashlib.sha256(framed).hexdigest(),rbf_sha256=hashlib.sha256(data).hexdigest(),trailing_bytes_not_decoded=len(data)-start-(n+1)//2)

def tile_positions(m):
    a=m['spans'];i=0
    while i<len(a):
        xs,xe,n=a[i:i+3];i+=3;sp=a[i:i+2*n];i+=2*n
        for x in range(xs,xe+1):
            typ=m['column_types'][x]
            if typ not in ('T_LAB','T_MLAB'):continue
            for j in range(0,len(sp),2):
                for y in range(sp[j],sp[j+1]+1):yield x,y,typ[2:]

@lru_cache(maxsize=2)
def fields(typ):
    # Export direct numeric fields only. Enums retain raw encodings.
    result=[]
    for line in (ROOT/'reference'/f'{typ.lower()}-mux.txt').read_text().splitlines():
        ls=line.split()
        if not line or line[0].isspace() or len(ls)<4 or ls[0]!='i':continue
        coords=[tuple(map(int,b.split('.'))) for b in ls[3:]]
        result.append((ls[1],coords))
    return result

def read_setting(framed,m,meta,x,y,idx,coords,typ):
    value=0
    for b,(dx,dy) in enumerate(coords):
        if typ=='MLAB' and len(coords)==64 and idx in (4,9):
            yy=(53 if b<32 else 47) if idx==4 else (32 if b<32 else 38)
        else: yy=85-8*idx-dy if idx<5 else 8*(idx-5)+dy
        by=2+86*y+yy;bx=m['x_to_bx'][x]+dx
        ya,yb=divmod(by+meta['padding']-32,m['frame']-7)
        # divmod yields quotient then remainder
        pos=224+(31^ya)+32*yb
        off=bx*meta['frame_bytes']+(pos>>3)
        value|=((framed[off]>>(pos&7))&1)<<b
    return value

def extract(rbf,die,out):
    data=Path(rbf).read_bytes();framed,meta=load_rbf(data,die);m=MODELS[die]
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    (out/'cram_frames.bin').write_bytes(framed)
    counts={};total=0;nonzero=0
    with (out/'logic_settings.csv').open('w') as f:
        w=csv.writer(f);w.writerow(['type','tile_x','tile_y','alm','field','raw_hex'])
        for x,y,typ in tile_positions(m):
            counts[typ]=counts.get(typ,0)+1
            for idx in range(10):
                for field,coords in fields(typ):
                    v=read_setting(framed,m,meta,x,y,idx,coords,typ)
                    w.writerow([typ,x,y,idx,field,hex(v)])
                    if field=='lut_mask': total+=1;nonzero+=v!=0
    meta.update(tiles=counts,lut_masks=total,nonzero_lut_masks=nonzero,warning='Nonzero LUT is not proof of active logic. Routing and modes required.')
    (out/'summary.json').write_text(json.dumps(meta,indent=2)+'\n');return meta
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('rbf');p.add_argument('die',choices=MODELS);p.add_argument('out');a=p.parse_args();print(json.dumps(extract(a.rbf,a.die,a.out),indent=2))
