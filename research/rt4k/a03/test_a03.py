#!/usr/bin/env python3
import copy,csv,json,sys,unittest
from pathlib import Path
import audit_memory_topology as model
ROOT=Path(sys.argv.pop(1));REPORT=Path(sys.argv.pop(1))
class AuditTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.r=json.loads(REPORT.read_text())
 def test_raw_routing_and_configuration_provenance(self):
  checked=0
  for key,v in self.r['variants'].items():
   routes=(ROOT/f'results/routing/{key}_frontier.txt').read_text().splitlines()
   bt=(ROOT/f'results/routing/{key}.bt').read_text().splitlines()
   for b in v['blocks']:
    for e in b['inputs']+b['outputs']:
     self.assertEqual(routes[e['frontier_line']-1].split(';')[0].split(),[e['original_source'],e['destination']]);checked+=1
    for e in b['explicit_settings']:
     self.assertEqual(bt[e['bt_line']-1].split(';')[0].split(),['s',e['target'],e['value']]);checked+=1
  self.assertGreater(checked,2000)
  print('Raw route/configuration records checked:',checked)
 def test_control_raw_fields(self):
  for key,v in self.r['variants'].items():
   with (ROOT/f'results/{key}/logic_settings.csv').open() as stream:
    rows=list(csv.DictReader(stream))
   for origin in v['write_control_origins']:
    for field,proof in origin['raw_configuration'].items():
     row=rows[proof['csv_line']-2]
     self.assertEqual(row['field'],field);self.assertEqual(row['raw_hex'],proof['raw'])
     typ,x,y,i=origin['node'].split(':')[0].split('.')
     self.assertEqual((row['type'],int(row['tile_x']),int(row['tile_y']),int(row['alm'])),(typ,int(x),int(y),int(i)))
 def test_qualification_and_new_findings(self):
  self.assertFalse(self.r['integration_allowed']);self.assertEqual(self.r['identified_video_functions'],[])
  for key,n in [('ce',18),('pro',24)]:
   rs=self.r['variants'][key]['blocks'];self.assertEqual(len(rs),n)
   self.assertTrue(all(x['b_data_width']=='40' and x['b_output_selection']=='REG' for x in rs))
   self.assertTrue(all(x['application_role']=='unknown' and not x['qualified_for_integration'] for x in rs))
  origins=self.r['variants']['pro']['write_control_origins']
  self.assertEqual([o['node'] for o in origins],['MLAB.047.042.8:FFT0'])
  self.assertFalse(origins[0]['complete_behavior_known'])
 def test_invalid_group_rejected(self):
  groups=json.loads((REPORT.parents[1]/'memory/shared_address_groups.json').read_text())
  groups['ce'][0]['address_sources'][0]['source']='GPIO.INVALID'
  with self.assertRaisesRegex(ValueError,'address group mismatch'):model.audit(ROOT,groups)
if __name__=='__main__':unittest.main(verbosity=2)
