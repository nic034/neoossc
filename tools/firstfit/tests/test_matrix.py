import hashlib,json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import run_optimization_matrix as m

# Small fixture containing the exact remotely verified compiler anchors.
DRIVER='''def build(args, run):
    run.stage("Préparer les sources et les outils")
    snapshot(source, project)
    if args.gamma_rom_study:
        run.data['experiment'] = 'gamma-rom-study'
        run.data['image_generation_disabled'] = True
    run.data["worst_slack_ns"] = timing_result(outputs / "ossc.fit.summary", compile_log)
    if args.gamma_rom_study:
        return
    packer = create_fw_img
    image.replace(candidate)

def main(argv=None):
    if args.gamma_rom_study and (args.patch or args.verify_boot or args.emulator_cache):
        parser.error('--gamma-rom-study est incompatible avec --patch et les options émulateur.')
    total = 5 if args.gamma_rom_study else 6 + int(args.verify_boot)
'''

class Matrix(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.p={'source_commit':m.BASE}
    def test_driver_four_modes(self):
        for variant in m.VARIANTS:
            text=m.study_driver(DRIVER,variant)
            compile(text,'driver.py','exec')
            self.assertNotIn('image.replace',text)
            self.assertNotIn('create_fw_img',text)
            self.assertIn('image_generation_disabled=True',text)
            self.assertIn('matrix_input_tree_sha256',text)
            self.assertIn(f'experiment={variant!r}',text)
    def test_anchor_changed(self):
        with self.assertRaises(ValueError):m.study_driver(DRIVER.replace('snapshot(source, project)','different()'),'reference')
    def test_boundary_changed(self):
        with self.assertRaises(ValueError):m.study_driver(DRIVER.replace('image.replace(candidate)','publish()'),'reference')
    def fixture(self,variant='reference',labs=900,failed=False):
        d=self.root/variant;d.mkdir();(d/'logs').mkdir();reports=d/'sources/output_files';reports.mkdir(parents=True)
        summary=reports/'ossc.fit.summary';log=d/'logs/04-quartus.log'
        summary.write_text(f'Fitter Status : {"Failed" if failed else "Successful"}\nDevice : EP4CE15E22C8\nTotal LABs : {labs} / 963\n')
        log.write_text('Fitter requires 980 LABs to implement the design, but the device contains only 963 LABs\n' if failed else 'Info: Running Quartus Prime TimeQuest Timing Analyzer\nWorst-case setup slack is 0.1\nWorst-case hold slack is 0.2\n')
        b=dict(source_commit=m.BASE,experiment=variant,image_generation_disabled=True,hardware_qualified=False,flash_release_allowed=False,device='EP4CE15E22C8',pcb='classic-1.8',firmware='1.22n3r',quartus_version='24.1std.0 Build 1077',status='failed' if failed else 'study_complete',worst_slack_ns={'setup':.1,'hold':.2},matrix_input_tree_sha256='a'*64,source_tree_sha256='b'*64,cpu={'sha256':'c'*64},quartus_resources=m.collect(reports,log))
        if m.VARIANTS[variant][1]:b['patch_sha256']=m.PATCH_SHA256
        (d/'build.json').write_text(json.dumps(b))
        return d
    def set_fitter_lab_report(self, directory, *, keep_summary_labs=False):
        output = directory/'sources/output_files'
        summary = output/'ossc.fit.summary'
        if not keep_summary_labs:
            summary.write_text('Fitter Status : Successful\nDevice : EP4CE15E22C8\n')
        (output/'ossc.fit.rpt').write_text(
            '; Fitter Resource Usage Summary ;\n'
            '; Resource ; Usage ;\n'
            '; Total LABs: partially or completely used ; 962 / 963 ( 100 % ) ;\n'
            '; Fitter Partition Statistics ;\n'
            '; Total LABs: partially or completely used ; 10 / 963 ; 0 / 963 ;\n'
        )
        self.update(directory, lambda build: build.update(
            quartus_resources=m.collect(output, directory/'logs/04-quartus.log')
        ))
    def update(self,d,fn):
        p=d/'build.json';b=json.loads(p.read_text());fn(b);p.write_text(json.dumps(b))
    def test_compare_four_modes(self):
        rows={v:m.report_variant(self.fixture(v,900-i*50),v,self.p) for i,v in enumerate(m.VARIANTS)}
        result=m.compare(rows)
        self.assertEqual(result['p4']['deltas']['labs']['delta'],-100)
        self.assertTrue(result['gamma-p4']['target_80_percent'])
    def test_failed_fit(self):
        r=m.report_variant(self.fixture(failed=True),'reference',self.p)
        self.assertEqual(r['resources'],{})
        self.assertEqual(r['failed_lab_demands'][0]['required'],980)
    def test_cyclone_iv_lab_panel_reaches_strict_target(self):
        directory = self.fixture()
        self.set_fitter_lab_report(directory)
        result = m.report_variant(directory, 'reference', self.p)
        result['exit_code'] = 0
        self.assertEqual(result['resources']['labs']['used'], 962)
        self.assertEqual(m.fit_target(result)['status'], 'target_met')
    def test_conflicting_total_lab_rows_refused(self):
        directory = self.fixture()
        self.set_fitter_lab_report(directory, keep_summary_labs=True)
        with self.assertRaisesRegex(ValueError, 'Conflicting fitted LAB totals'):
            m.report_variant(directory, 'reference', self.p)
    def test_mutated_evidence(self):
        d=self.fixture();(d/'sources/output_files/ossc.fit.summary').write_text('tampered')
        with self.assertRaises(ValueError):m.report_variant(d,'reference',self.p)
    def test_bin_refused(self):
        d=self.fixture();(d/'unexpected.bin').write_bytes(b'fake')
        with self.assertRaises(ValueError):m.report_variant(d,'reference',self.p)
    def test_invalid_timing(self):
        d=self.fixture();self.update(d,lambda b:b['worst_slack_ns'].update(setup=-.1))
        self.assertEqual(m.report_variant(d,'reference',self.p)['status'],'incomplete')
    def test_changed_input_or_cpu(self):
        for key in ('matrix_input_tree_sha256','cpu_sha256','quartus_version'):
            a={'status':'measured','matrix_input_tree_sha256':'a','cpu_sha256':'b','quartus_version':'c','resources':{},'slack_ns':{}}
            b=dict(a,**{key:'other'})
            self.assertEqual(m.compare({'reference':a,'p4':b})['p4']['status'],'not_comparable')
    def test_patch_mismatch(self):
        d=self.fixture('p4');self.update(d,lambda b:b.update(patch_sha256='bad'))
        with self.assertRaises(ValueError):m.report_variant(d,'p4',self.p)
    def test_report_export_never_copies_binary(self):
        d=self.fixture();(d/'sources/output_files/ossc.rbf').write_bytes(b'fake');(d/'logs/other.bin').write_bytes(b'fake')
        out=self.root/'reports';m.export_report(d,out)
        self.assertEqual(sorted(p.name for p in out.rglob('*') if p.is_file()),['04-quartus.log','build.json','ossc.fit.summary'])

if __name__=='__main__':unittest.main(verbosity=2)
