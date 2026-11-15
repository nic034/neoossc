import csv,json,sys,unittest
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import extract as e
import extract_polarity as p
import audit_lut_polarity as a
class PolarityTests(unittest.TestCase):
 def rows(self,key):
  with (ROOT/'results/polarity'/f'{key}_selector_bits.csv').open() as f:return list(csv.DictReader(f))
 def test_all_bits_against_matrix_unframing(self):
  for key,die in [('ce','gt75f'),('pro','gt150f')]:
   m=e.MODELS[die];meta=json.loads((ROOT/'results'/key/'summary.json').read_text());f=(ROOT/'results'/key/'cram_frames.bin').read_bytes()
   bits=np.unpackbits(np.frombuffer(f,dtype=np.uint8).reshape(m['sx'],-1),axis=1,bitorder='little')
   yy=np.arange(32,m['sy']);z=yy+meta['padding']-32;pos=224+(31^(z//(m['frame']-7)))+32*(z%(m['frame']-7))
   cram=np.zeros((m['sx'],m['sy']),dtype=np.uint8);cram[:,32:]=bits[:,pos]
   for r in self.rows(key):self.assertEqual(int(r['selection_bit']),int(cram[int(r['cram_x']),int(r['cram_y'])]))
 def test_explicit_bt_records_and_p2r(self):
  for key,die,n,zeros,ones in [('ce','gt75f',10221,9430,791),('pro','gt150f',12862,11422,1440)]:
   rows=self.rows(key);self.assertEqual(len(rows),n);self.assertEqual(sum(int(r['selection_bit'])==0 for r in rows),zeros);self.assertEqual(sum(int(r['selection_bit'])==1 for r in rows),ones)
   mapping=p.p2r_map(ROOT/'reference/polarity'/f'{die}-p2r.txt');lines=(ROOT/'results/routing'/f'{key}.bt').read_text().splitlines();count=0
   for r in rows:
    if r['explicit_in_bt']!='1':continue
    line=lines[int(r['bt_line'])-1].split(';')[0].split();self.assertEqual(line,['i',r['bt_name'],r['selection_bit']]);self.assertEqual(mapping.get(r['bt_name'],r['bt_name']),r['raw_node']);count+=1
   self.assertEqual(count,296)
  m=p.p2r_map(ROOT/'reference/polarity/gt75f-p2r.txt');self.assertEqual(m['GPIO.007.000.3:OEIN.0'],'GOUT.007.000.0002')
 def test_absence_and_selector_are_not_total_polarity(self):
  rows=self.rows('ce');r=p.selector_status(rows,rows[0]['raw_node']);self.assertEqual(r['whole_path_polarity'],'unknown');self.assertIn(r['selection_bit'],(0,1))
  missing=p.selector_status(rows,'DOES_NOT_EXIST');self.assertIsNone(missing['selection_bit']);self.assertEqual(missing['whole_path_polarity'],'unknown')
 def test_mutation_and_coordinate_bounds(self):
  key,die='ce','gt75f';r=self.rows(key)[0];m=e.MODELS[die];meta=json.loads((ROOT/'results'/key/'summary.json').read_text());f=bytearray((ROOT/'results'/key/'cram_frames.bin').read_bytes());x,y=int(r['cram_x']),int(r['cram_y']);q,rem=divmod(y+meta['padding']-32,m['frame']-7);bit=224+(31^q)+32*rem
  old=p.bit_at(f,m,meta,x,y);f[x*meta['frame_bytes']+bit//8]^=1<<(bit%8);self.assertEqual(p.bit_at(f,m,meta,x,y),1-old)
  for xx,yy in [(-1,y),(m['sx'],y),(x,31),(x,m['sy'])]:
   with self.assertRaises(ValueError):p.bit_at(f,m,meta,xx,yy)
 def test_lut_hypotheses_do_not_select_hardware_truth(self):
  records=json.loads((ROOT/'results/polarity/lut_hypotheses.json').read_text())
  for r,expect,diff in zip(records,['d050','a900'],[6,8]):
   self.assertEqual(r['distinct_truth_masks'],32);self.assertEqual(r['nextpnr_style_all_in_out_inverted_example']['truth_mask'],expect);self.assertEqual(r['nextpnr_style_all_in_out_inverted_example']['differing_vectors_from_raw'],diff)
   mask=int(r['raw_mask'],16)
   for h in r['hypotheses']:
    self.assertFalse(h['hardware_verified']);self.assertEqual(a.transform(int(h['truth_mask'],16),h['input_xor'],h['output_xor']),mask)
 def test_previous_fragments_qualified_as_raw_references(self):
  records=json.loads((ROOT/'results/functional/fragments.json').read_text())
  for r in records:self.assertFalse(r['polarity_resolved']);self.assertEqual(r['model_qualification'],'raw_table_reference_only');self.assertFalse(r['hardware_verified'])
if __name__=='__main__':unittest.main(verbosity=2)
