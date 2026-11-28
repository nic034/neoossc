import json, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import run_optimization_matrix as m


def measured(labs=962):
    return {'status':'measured','fitter_status':'successful','timing_valid':True,'exit_code':0,
            'resources':{'labs':{'used':labs,'capacity':963}},'quartus_version':'24.1std.0',
            'matrix_input_tree_sha256':'a','cpu_sha256':'b','slack_ns':{'setup':0.1,'hold':0.2}}


class FitGate(unittest.TestCase):
    def test_strict_limit(self):
        self.assertEqual(m.fit_target(measured(962))['status'],'target_met')
        self.assertEqual(m.fit_target(measured(963))['status'],'above_target')
        self.assertEqual(m.fit_target(measured(914),914)['status'],'target_met')
        self.assertEqual(m.fit_target(measured(915),914)['status'],'above_target')
    def test_failed_never_passes(self):
        for change in ({'status':'incomplete'},{'timing_valid':False},{'exit_code':1},{'fitter_status':'failed'}):
            self.assertEqual(m.fit_target(dict(measured(700),**change))['status'],'not_qualified')
    def test_capacity_missing(self):
        for cap in (None,962,True,1000):
            r=measured();r['resources']['labs']['capacity']=cap
            self.assertEqual(m.fit_target(r)['status'],'missing_or_invalid_lab_evidence')
    def test_invalid_other_metric(self):
        r=measured();r['resources']['m9k']={'used':57,'capacity':56}
        self.assertEqual(m.fit_target(r)['status'],'invalid_resource_evidence')
    def test_bad_limit(self):
        for n in (0,963,True):
            with self.assertRaises(ValueError):m.fit_target(measured(),n)
    def test_failed_base_does_not_prevent_absolute_gate(self):
        base={'status':'incomplete'};gamma=measured(930)
        self.assertEqual(m.compare({'reference':base,'gamma':gamma})['gamma']['status'],'not_comparable')
        self.assertEqual(m.fit_target(gamma)['status'],'target_met')
    def test_milestones(self):
        self.assertTrue(m.fit_target(measured(914))['stabilization_below_95_percent'])
        self.assertFalse(m.fit_target(measured(915))['stabilization_below_95_percent'])
        self.assertTrue(m.fit_target(measured(770))['future_below_80_percent'])
        self.assertFalse(m.fit_target(measured(771))['future_below_80_percent'])
    def scenario(self, results, *, gate_fails=False):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);repo=root/'repo';(repo/'tools').mkdir(parents=True)
            (repo/'tools/build_custom_firmware.py').write_text('fixture')
            out=root/'out';args=SimpleNamespace(repo=repo,output=out,quartus_root=root/'quartus',jobs=1,picolibc=None,first_fit=True,target_labs=962)
            events=[]
            def build(cmd,**kwargs):
                if 'apply' in cmd:return SimpleNamespace(returncode=0)
                folder=Path(cmd[cmd.index('--output')+1]);v=folder.name;events.append(v)
                d=folder/'build-fake';d.mkdir();(d/'build.json').write_text('{}')
                return SimpleNamespace(returncode=results[v].get('exit_code',0))
            def gate(*a):
                events.append('p4-hdl')
                if gate_fails:raise m.subprocess.CalledProcessError(1,['verilator'])
            with patch.object(m,'verify',return_value={'source_commit':m.BASE}),patch.object(m,'study_driver',return_value=''),patch.object(m.subprocess,'run',side_effect=build),patch.object(m,'report_variant',side_effect=lambda p,v,prov:dict(results[v])),patch.object(m,'export_report'),patch.object(m,'run_p4_gate',side_effect=gate):
                try:code=m.run(args)
                except (ValueError,m.subprocess.CalledProcessError):code=2
            return code,events,json.loads((out/'matrix.json').read_text())
    def test_reference_stops_without_hdl(self):
        code,events,r=self.scenario({'reference':measured(951)})
        self.assertEqual((code,events,r['selected_variant']),(0,['reference'],'reference'))
        self.assertEqual(r['p4_hdl_status'],'not_run')
    def test_gamma_fit_after_failed_reference(self):
        failed={'status':'incomplete','fitter_status':'failed','exit_code':1}
        code,events,r=self.scenario({'reference':failed,'gamma':measured(940)})
        self.assertEqual((code,events,r['selected_variant']),(0,['reference','gamma'],'gamma'))
        self.assertEqual(r['comparisons']['gamma']['status'],'not_comparable')
    def test_mismatch_blocks_selection(self):
        failed={'status':'incomplete','fitter_status':'failed','exit_code':1,'cpu_sha256':'different'}
        code,events,r=self.scenario({'reference':failed,'gamma':measured(940)})
        self.assertEqual((code,events,r['status']),(2,['reference','gamma'],'blocked'))
    def test_p4_after_two_failed(self):
        failed={'status':'incomplete','fitter_status':'failed','exit_code':1}
        code,events,r=self.scenario({'reference':failed,'gamma':failed,'p4':measured(941)})
        self.assertEqual((code,events,r['selected_variant']),(0,['reference','gamma','p4-hdl','p4'],'p4'))
    def test_gate_failure_blocks_p4(self):
        failed={'status':'incomplete','fitter_status':'failed','exit_code':1}
        code,events,r=self.scenario({'reference':failed,'gamma':failed},gate_fails=True)
        self.assertEqual((code,events,r['p4_hdl_status']),(2,['reference','gamma','p4-hdl'],'failed'))
    def test_infrastructure_stops(self):
        code,events,r=self.scenario({'reference':{'status':'incomplete','exit_code':1}})
        self.assertEqual((code,events,r['status']),(2,['reference'],'blocked'))
    def test_all_fail(self):
        failed={'status':'incomplete','fitter_status':'failed','exit_code':1}
        code,events,r=self.scenario({v:failed for v in m.VARIANTS})
        self.assertEqual((code,events,r['status']),(1,['reference','gamma','p4-hdl','p4','gamma-p4'],'target_not_met'))

if __name__=='__main__':unittest.main()
