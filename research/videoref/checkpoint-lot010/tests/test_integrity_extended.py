import json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import extract as e
import validate_integrity as v
class IntegrityTests(unittest.TestCase):
 def test_full_integrity(self):
  expect={'gt150f':(5301,2304),'gt75f':(3958,2048)}
  for die,name in [('gt150f','videoref_196.rbf'),('gt75f','videorefce_196.rbf')]:
   b=(ROOT/'firmware'/name).read_bytes();r=v.validate(b,die)
   self.assertEqual((r['edcrc_checked'],r['edcrc_disabled_zero_checked']),expect[die])
 def test_oram_mutation(self):
  b=bytearray((ROOT/'firmware/videorefce_196.rbf').read_bytes());b[0x90]^=1
  with self.assertRaisesRegex(ValueError,'ORAM'):v.validate(b,'gt75f')
 def test_edcrc_stored_value_mutation(self):
  die='gt75f';b=(ROOT/'firmware/videorefce_196.rbf').read_bytes();f,m=e.load_rbf(b,die)
  for frame in [0,318]: # enabled and disabled EDCRC locations
   bad=bytearray(f);off=frame*m['frame_bytes'];end=off+m['frame_bytes'];bad[end-8]^=1
   crc=e.crc16(bad[off:end-2]);bad[end-2:end]=crc.to_bytes(2,'little')
   e.validate_frames(bad,m['frame_bytes'],'CRAM') # CRC16 passes; CRC32 must reject
   with self.assertRaisesRegex(ValueError,'EDCRC'):v.validate_edcrc(bad,die)
 def test_tail_corruptions(self):
  die='gt75f';b=(ROOT/'firmware/videorefce_196.rbf').read_bytes();f,m=e.load_rbf(b,die);_,(p1,p2)=v.geometry(die)
  raw,n=e.decode(b[m['compression_start']:],len(f)+p1+14+p2)
  for relative,expected in [(2,'postamble1'),(p1+4,'marker'),(p1+15,'postamble2')]:
   bad=bytearray(raw);bad[len(f)+relative]^=1;image=b[:m['compression_start']]+e.encode(bad)
   with self.assertRaisesRegex(ValueError,expected):v.validate_tail(image,die,m)
  with self.assertRaises(ValueError):v.validate_tail(b[:-20],die,m)
if __name__=='__main__':unittest.main(verbosity=2)
