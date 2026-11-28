import hashlib,json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from compare_p2_reports import compare
from quartus_resources import collect

class Comparison(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.normal=self.make('normal',False,900)
        self.study=self.make('study',True,770)
    def make(self,name,study,labs):
        root=self.root/name;root.mkdir();b=root/'build-01';b.mkdir();(b/'timing').mkdir();(b/'logs').mkdir()
        h=dict(run=name,source_commit='a'*40,bench_commit='a'*40,remote_main_commit='a'*40,
               remote_verified=True,source_policy='latest_main',target_firmware='1.22n3r',
               github_blobs={'ossc.qsf':'b'*40},github_submodules={'ip/ibex_qsys':'c'*40},
               hardware_qualified=False,flash_release_allowed=False)
        r=dict(firmware='1.22n3r',device='EP4CE15E22C8',pcb='classic-1.8',quartus_version='24.1std.0 Build 1077',
               hardware_qualified=False,flash_release_allowed=False,worst_slack_ns={'setup':0.1,'hold':0.2})
        if study:
            r.update(experiment='gamma-rom-study',image_generation_disabled=True,status='study_complete');h['experiment']='gamma-rom-study'
        else:r.update(status='candidate',image='candidate.bin')
        (b/'timing/ossc.fit.summary').write_text(f'Fitter Status : Successful\nDevice : EP4CE15E22C8\nTotal LABs : {labs} / 963\n')
        (b/'logs/04-quartus.log').write_text('Info: Running Quartus Prime TimeQuest Timing Analyzer\nWorst-case setup slack is 0.1\nWorst-case hold slack is 0.2\n')
        r['quartus_resources']=collect(b/'timing',b/'logs/04-quartus.log')
        (root/'host.json').write_text(json.dumps(h));(b/'build.json').write_text(json.dumps(r));return root
    def edit(self,root,kind,fn):
        path=root/'host.json' if kind=='host' else root/'build-01/build.json';x=json.loads(path.read_text());fn(x);path.write_text(json.dumps(x))
    def test_comparison(self):
        r=compare(self.normal,self.study);self.assertEqual(r['status'],'measured_comparison');self.assertEqual(r['resource_deltas']['labs']['delta'],-130);self.assertTrue(r['study_lab_target_80_percent']);self.assertFalse(r['flash_release_allowed'])
    def test_legacy_and_confirmed_report_formats(self):
        for folder, used, confirm in ((self.normal, 900, False), (self.study, 770, True)):
            build = folder / 'build-01'
            timing = build / 'timing'
            (timing / 'ossc.fit.summary').write_text('Fitter Status : Successful\nDevice : EP4CE15E22C8\n')
            (timing / 'ossc.fit.rpt').write_text(
                '; Fitter Resource Usage Summary ;\n'
                f'; Total LABs: partially or completely used ; {used} / 963 ;\n'
            )
            resources = collect(timing, build / 'logs/04-quartus.log', confirm_labs=confirm)
            self.edit(folder, 'build', lambda report: report.update(quartus_resources=resources))
        self.assertEqual(compare(self.normal, self.study)['resource_deltas']['labs']['delta'], -130)
    def test_different_commit(self):
        self.edit(self.study,'host',lambda x:x.update(source_commit='d'*40,remote_main_commit='d'*40,bench_commit='d'*40))
        with self.assertRaisesRegex(ValueError,'source_commit'):compare(self.normal,self.study)
    def test_changed_evidence(self):
        (self.study/'build-01/timing/ossc.fit.summary').write_text('tampered')
        with self.assertRaisesRegex(ValueError,'evidence changed'):compare(self.normal,self.study)
    def test_failed_fit(self):
        b=self.normal/'build-01';(b/'timing/ossc.fit.summary').write_text('Fitter Status : Failed\nDevice : EP4CE15E22C8\n');(b/'logs/04-quartus.log').write_text('Fitter requires 980 LABs to implement the design, but the device contains only 963 LABs\n');self.edit(self.normal,'build',lambda x:x.update(quartus_resources=collect(b/'timing',b/'logs/04-quartus.log')))
        r=compare(self.normal,self.study);self.assertEqual(r['resource_deltas'],{});self.assertEqual(r['normal_failed_lab_demands'][0]['required'],980)
    def test_negative_slack(self):
        self.edit(self.study,'build',lambda x:x['worst_slack_ns'].update(setup=-0.01));self.assertEqual(compare(self.normal,self.study)['resource_deltas'],{})
    def test_study_bin_refused(self):
        (self.study/'build-01/candidate.bin').write_bytes(b'fake');
        with self.assertRaisesRegex(ValueError,'isolated'):compare(self.normal,self.study)
    def test_wrong_version(self):
        self.edit(self.study,'build',lambda x:x.update(quartus_version='24.1std.0 Build 1234'))
        with self.assertRaisesRegex(ValueError,'different Quartus'):compare(self.normal,self.study)
    def test_missing_lab(self):
        b=self.study/'build-01';(b/'timing/ossc.fit.summary').write_text('Fitter Status : Successful\nDevice : EP4CE15E22C8\n');self.edit(self.study,'build',lambda x:x.update(quartus_resources=collect(b/'timing',b/'logs/04-quartus.log')))
        r=compare(self.normal,self.study);self.assertIsNone(r['study_lab_target_80_percent']);self.assertEqual(r['status'],'partial_measurement_no_confirmed_lab_total')
    def test_metric_tampered(self):
        self.edit(self.study,'build',lambda x:x['quartus_resources']['fitted_resources']['labs'].update(used=1))
        with self.assertRaisesRegex(ValueError,'resource values'):compare(self.normal,self.study)
    def test_unverified_source(self):
        self.edit(self.study,'host',lambda x:x.update(remote_verified=False))
        with self.assertRaisesRegex(ValueError,'source commit not verified'):compare(self.normal,self.study)
if __name__=='__main__':unittest.main(verbosity=2)
