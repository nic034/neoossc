import csv,ctypes,hashlib,json,random,re,subprocess,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import extract as e
class Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  subprocess.run(['gcc','-Wall','-Wextra','-Werror','-shared','-fPIC','-O2',str(ROOT/'src/codec.c'),'-o',str(ROOT/'results/codec.so')],check=True)
  cls.lib=ctypes.CDLL(str(ROOT/'results/codec.so'));cls.lib.cv_decode.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_size_t)]
 def cdecode(self,b,size):
  out=ctypes.create_string_buffer(size);n=ctypes.c_size_t();rc=self.lib.cv_decode(b,len(b),out,size,ctypes.byref(n));return rc,out.raw,n.value
 def test_crc_known_vector(self):self.assertEqual(e.crc16(b'123456789'),0x4b37)
 def test_codec_vectors(self):
  r=random.Random(196)
  for b in [bytes(512),b'\xff'*512,bytes(range(256))]+[r.randbytes(2*r.randrange(1,2048)) for _ in range(100)]:
   packed=e.encode(b);self.assertEqual(e.decode(packed,len(b))[0],b);rc,v,n=self.cdecode(packed,len(b));self.assertEqual(rc,0);self.assertEqual(v,b)
 def test_codec_bounds(self):
  for b in [b'',b'\x0f',b'\xff']:
   with self.assertRaises(ValueError):e.decode(b,2)
   self.assertEqual(self.cdecode(b,2)[0],-1)
  self.assertEqual(self.cdecode(b'\0',1)[0],-2)
 def test_real_streams_and_mutations(self):
  for die,name,key in [('gt75f','videorefce_196.rbf','ce'),('gt150f','videoref_196.rbf','pro')]:
   b=(ROOT/'firmware'/name).read_bytes();f,meta=e.load_rbf(b,die)
   self.assertEqual(f,(ROOT/'results'/key/'cram_frames.bin').read_bytes())
   c=self.cdecode(b[meta['compression_start']:],len(f));self.assertEqual(c,(0,f,meta['consumed_nibbles']))
   self.assertEqual(e.decode(e.encode(f),len(f))[0],f)
   for pos in [0,len(f)//2,len(f)-1]:
    mutant=bytearray(f);mutant[pos]^=1
    with self.assertRaises(ValueError):e.validate_frames(mutant,meta['frame_bytes'],'CRAM')
   mutant=bytearray(b);mutant[(e.MODELS[die]['frame']+2)*4+104+12]^=1
   with self.assertRaises(ValueError):e.load_rbf(mutant,die)
   with self.assertRaises(ValueError):e.load_rbf(b[:meta['compression_start']+10],die)
 def test_upstream_coordinate_oracle(self):
  s=(ROOT/'reference/bmux-data.cc').read_text();a=s.split('bmux_cram_bpos[] = {')[1].split('};')[0];nums=list(map(int,re.findall(r'\d+',a)))
  # Generated C table is independent from this extractor's expansion code.
  for typ in ['LAB','MLAB']:
   block=s.split('bm_'+typ.lower()+'[] = {')[1].split('};')[0]
   for field,coords in e.fields(typ):
    line=next(l for l in block.splitlines() if re.search(r'\{ '+field.upper()+r',',l))
    vals=[v.strip() for v in line.strip(' {},').split(',')];offset=int(vals[6]);bits=int(vals[2])
    self.assertEqual(bits,len(coords))
    for idx in range(10):
     computed=[]
     for bit,(dx,dy) in enumerate(coords):
      if typ=='MLAB' and bits==64 and idx in (4,9):yy=(53 if bit<32 else 47) if idx==4 else (32 if bit<32 else 38)
      else:yy=85-8*idx-dy if idx<5 else 8*(idx-5)+dy
      computed.extend([dx,yy])
     self.assertEqual(computed,nums[2*(offset+idx*bits):2*(offset+(idx+1)*bits)],(typ,field,idx))
 def test_lut_against_independent_unframing(self):
  import numpy as np
  for die,key in [('gt75f','ce'),('gt150f','pro')]:
   m=e.MODELS[die];meta=json.loads((ROOT/'results'/key/'summary.json').read_text());f=(ROOT/'results'/key/'cram_frames.bin').read_bytes()
   bits=np.unpackbits(np.frombuffer(f,dtype=np.uint8).reshape(m['sx'],-1),axis=1,bitorder='little')
   yy=np.arange(32,m['sy']);shift=meta['padding']-32;pos=224+(31^((yy+shift)//(m['frame']-7)))+32*((yy+shift)%(m['frame']-7))
   cram=np.zeros((m['sx'],m['sy']),dtype=np.uint8);cram[:,32:]=bits[:,pos]
   with (ROOT/'results'/key/'logic_settings.csv').open() as inp:
    for row in csv.DictReader(inp):
     if row['field']!='lut_mask':continue
     typ=row['type'];x=int(row['tile_x']);y=int(row['tile_y']);idx=int(row['alm']);coords=dict(e.fields(typ))['lut_mask'];v=0
     for bit,(dx,dy) in enumerate(coords):
      if typ=='MLAB' and idx in (4,9):cy=(53 if bit<32 else 47) if idx==4 else (32 if bit<32 else 38)
      else:cy=85-idx*8-dy if idx<5 else (idx-5)*8+dy
      v|=int(cram[m['x_to_bx'][x]+dx,2+86*y+cy])<<bit
     self.assertEqual(v,int(row['raw_hex'],16))
 def test_golden_regression(self):
  expected={
   "ce":(6006,56,29080,25134,"fa2431f12aa83ff4866157618326ed2f967319e793048b25320fc55626ac0cf2"),
   "pro":(7605,58,56480,46445,"7e30da6a3d44e8ffa8e312e6307bb84c32977afe0a8b491d9d474471df259ec6")}
  for key,want in expected.items():
   m=json.loads((ROOT/"results"/key/"summary.json").read_text());self.assertEqual(tuple(m[k] for k in ("cram_frames","pram_frames","lut_masks","nonzero_lut_masks","framed_sha256")),want)
   self.assertEqual(hashlib.sha256((ROOT/"results"/key/"cram_frames.bin").read_bytes()).hexdigest(),want[-1])
 def test_update_container(self):
  b=(ROOT/'firmware/videorefup.bin').read_bytes();self.assertEqual(b[0x40:0x46],b'1.9.6\0');self.assertEqual(hashlib.sha256(b[512:]).digest(),b[0xc0:0xe0])
  bad=bytearray(b);bad[512]^=1;self.assertNotEqual(hashlib.sha256(bad[512:]).digest(),bad[0xc0:0xe0])
if __name__=='__main__':unittest.main(verbosity=2)
