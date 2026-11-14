#!/usr/bin/env python3
import json,re,sys,unittest
from pathlib import Path
import decode_write_control as model
ROOT=Path(sys.argv.pop(1));REPORT=Path(sys.argv.pop(1))
class ControlTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.r=json.loads(REPORT.read_text())
 def test_all_physical_bits(self):
  frame=(ROOT/'results/pro/cram_frames.bin').read_bytes();count=0
  for field in list(self.r['cell'].values())+list(self.r['globals'].values()):
   value=0
   for i,bit in enumerate(field['bits']):
    b=bool(frame[bit['offset']] & (1<<bit['bit']));self.assertEqual(b,bool(bit['value']));value+=int(b)*(2**i);count+=1
   self.assertEqual(value,int(field['raw'],16))
  self.assertEqual(len(self.r['cell'])+len(self.r['globals']),61)
  print('Physical configuration bits checked:',count)
 def test_explicit_bt_fields(self):
  lines=(ROOT/'results/routing/pro.bt').read_text().splitlines();checked=0
  for scope in ('cell','globals'):
   for name,field in self.r[scope].items():
    line=field['explicit_bt_line']
    if line is None:continue
    kind,target,value=lines[line-1].split(';')[0].split()
    self.assertEqual(kind,'s');self.assertEqual(target,'MLAB.047.042:'+name.upper()+('.8' if scope=='cell' else ''))
    if name=='lut_mask':self.assertEqual(int(value.replace('.',''),16),int(field['raw'],16))
    else:self.assertEqual(value.upper(),field['decoded'])
    checked+=1
  self.assertGreater(checked,5);print('Explicit BT fields checked:',checked)
 def test_mirrored_pkreg(self):
  self.assertEqual(self.r['register_mapping'],{'FFT0':'TPKREG1','FFT1':'TPKREG0','FFB0':'BPKREG1','FFB1':'BPKREG0'})
  self.assertEqual(self.r['cell']['tpkreg0']['raw'],'0x1')
  self.assertEqual(self.r['cell']['tpkreg1']['raw'],'0x0')
  self.assertEqual(self.r['normal_data_selector'],'tpkreg1');self.assertEqual(self.r['normal_data_path'],'combinational_ALM_output')
  self.assertFalse(self.r['integration_allowed']);self.assertFalse(self.r['controls_complete'])
 def test_boolean_defaults_do_not_invert(self):
  source=(Path(__file__).parent/'reference/cv-bmux.cc').read_text()
  body=source.split('CycloneV::bmux_b_read(')[1].split('\n}')[0]
  self.assertIn('return std::make_pair(r, r == def);',body)
  self.assertEqual(self.r['globals']['en0_en']['raw'],'0x0')
  self.assertEqual(self.r['globals']['en0_en']['decoded'],'0')
 def test_memory_fanout_and_clock_routes(self):
  lines=(ROOT/'results/routing/pro_frontier.txt').read_text().splitlines()
  writes=self.r['memory_write_routes'];clocks=self.r['memory_clock_routes']
  self.assertEqual(len(writes),7);self.assertEqual(len(clocks),14)
  self.assertEqual({e['source'] for e in clocks},{'CMUXVG.042.081.0:CLKOUT'})
  banks=self.r['memory_inventory'];self.assertEqual(len(banks),7)
  self.assertTrue(all(b['address_b_sources']==banks[0]['address_b_sources'] for b in banks))
  extra=next(b for b in banks if b['block']=='M10K.076.042')
  self.assertEqual(extra['output_routed_pins'],{'DATAAOUT':16,'DATABOUT':0})
  self.assertEqual(extra['output_route_counts']['DATAAOUT'],32)
  for e in writes+clocks+self.r['routes']+self.r['memory_routes']:
   self.assertEqual(lines[e['frontier_line']-1].split(';')[0].split(),[e['source'],e['destination']])
 def test_reproduction(self):
  actual=model.decode(ROOT)
  self.assertEqual(actual,self.r)
if __name__=='__main__':unittest.main(verbosity=2)
