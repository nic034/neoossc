"""Additional ORAM, EDCRC32 and postamble checks, based on pinned Mistral."""
from pathlib import Path
import json,re
import numpy as np
import extract as e
ROOT=e.ROOT

def geometry(die):
 s=(ROOT/'reference'/('cvd-'+die+'.cc')).read_text()
 zones=list(map(int,re.findall(r'\d+',s.split('// no edcrc zones')[1].split('// postambles')[0])))
 posts=list(map(int,re.findall(r'\d+',s.split('// postambles')[1].split('// size adjust')[0])))
 return zones,posts

def edcrc_values(framed,die):
 m=e.MODELS[die];fb=len(framed)//m['sx']
 b=np.frombuffer(framed,dtype=np.uint8).reshape(m['sx'],fb)
 bits=np.unpackbits(b,axis=1,bitorder='little')
 a=np.ones(m['sx'],dtype=np.uint32)
 for bitid in range(32):
  for block in range(m['frame']-7):
   bit=bits[:,224+(31-bitid)+32*block]^(a>>31)
   a=(a<<1)^(bit.astype(np.uint32)*np.uint32(0xf4acfb13))
 return a

def validate_edcrc(framed,die):
 m=e.MODELS[die];fb=len(framed)//m['sx'];b=np.frombuffer(framed,dtype=np.uint8).reshape(m['sx'],fb)
 calc=edcrc_values(framed,die);stored=b[:,-8:-4].copy().view('<u4').ravel()
 zones,_=geometry(die);disabled=np.zeros(m['sx'],dtype=bool)
 for start in zones:disabled[start:start+256]=True
 expected=calc.copy();expected[disabled]=0
 bad=np.flatnonzero(stored!=expected)
 if len(bad):raise ValueError(f'EDCRC mismatches: {bad[:20].tolist()} ({len(bad)} total)')
 return {'edcrc_checked':int((~disabled).sum()),'edcrc_disabled_zero_checked':int(disabled.sum())}

def validate_tail(data,die,meta):
 _,(p1,p2)=geometry(die);size=meta['cram_frames']*meta['frame_bytes']
 raw,n=e.decode(data[meta['compression_start']:],size+p1+14+p2);tail=raw[size:]
 if tail[:2]!=bytes.fromhex('ec64') or e.crc16(tail[:p1+2]):raise ValueError('postamble1')
 marker=tail[p1+2:p1+14]
 if marker[:2]!=bytes.fromhex('aefb') or e.crc16(marker):raise ValueError('marker')
 if tail[p1+14:]!=b'\xff'*p2:raise ValueError('postamble2')
 if (n+1)//2!=len(data)-meta['compression_start']:raise ValueError('unexpected bytes after postamble')
 return {'postamble1_bytes_with_crc':p1+2,'marker_bytes_with_crc':12,'postamble2_ff_bytes':p2,'compressed_bytes_consumed':(n+1)//2}

def validate(data,die):
 if e.crc16(data[0x84:0x128]):raise ValueError('ORAM CRC')
 f,meta=e.load_rbf(data,die)
 return {'oram_crc16_valid':True,**validate_edcrc(f,die),**validate_tail(data,die,meta)}
if __name__=='__main__':
 out={}
 for die,name in [('gt150f','videoref_196.rbf'),('gt75f','videorefce_196.rbf')]:
  out[die]=validate((ROOT/'firmware'/name).read_bytes(),die)
 print(json.dumps(out,indent=2));(ROOT/'results/integrity_extended.json').write_text(json.dumps(out,indent=2)+'\n')
