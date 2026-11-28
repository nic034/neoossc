import tempfile
import unittest
from pathlib import Path
from quartus_resources import analyze, collect, metric_rows

class Tests(unittest.TestCase):
    def test_success(self):
        r=analyze('Fitter Status : Successful - Thu Nov 26\nDevice : EP4CE15E22C8\nTotal logic elements : 12,000 / 15,408 ( 78 % )\nTotal memory bits : 1,000 / 516,096 ( < 1 % )')
        self.assertEqual(r['fitter_status'],'successful')
        self.assertEqual(r['fitted_resources']['logic_elements']['used'],12000)
        self.assertEqual(r['fitted_resources']['memory_bits']['capacity'],516096)
        self.assertFalse(r['flash_release_allowed'])
    def test_failed(self):
        r=analyze('Fitter Status : Failed\nTotal LABs : 980 / 963 (102%)',quartus_log='Error (170012): Fitter requires 980 LABs to implement the design, but the device contains only 963 LABs')
        self.assertEqual(r['fitter_status'],'failed')
        self.assertEqual(r['fitted_resources'],{})
        self.assertEqual(r['failed_lab_demands'],[dict(required=980,capacity=963,excess=17)])
    def test_absence(self):
        r=analyze(map_summary='Total logic elements : 100 / 15,408 ( 1 % )')
        self.assertEqual(r['fitter_status'],'unknown')
        self.assertEqual(r['fitted_resources'],{})
        self.assertEqual(r['map_estimates']['logic_elements']['used'],100)
    def test_contradiction(self):
        self.assertEqual(analyze('Fitter Status : Successful',quartus_log='Fitter requires 980 LABs to implement the design, but the device contains only 963 LABs')['fitter_status'],'failed')
    def test_panel(self):
        r=analyze('Fitter Status : Successful','; Fitter Resource Usage Summary ;\n+---+---+\n; Total LABs ; 700 / 963 (73%) ;\n+---+\n; Another panel ;\n; Total logic elements ; 1 / 15408 ;')
        self.assertEqual(r['fitted_resources']['labs']['used'],700)
        self.assertNotIn('logic_elements',r['fitted_resources'])
    def test_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'ossc.fit.summary').write_text('Fitter Status : Successful\n')
            r=collect(p,None)
            self.assertEqual(len(r['evidence']['ossc.fit.summary']['sha256']),64)
            self.assertFalse(r['hierarchy_report_available'])
    def test_verified_cyclone_iv_panel(self):
        with tempfile.TemporaryDirectory() as directory:
            outputs = Path(directory)
            (outputs / 'ossc.fit.summary').write_text('Fitter Status : Successful\n')
            (outputs / 'ossc.fit.rpt').write_text(
                '; Fitter Resource Usage Summary ;\n'
                '; Total LABs: partially or completely used ; 962 / 963 ( 100 % ) ;\n'
            )
            legacy = collect(outputs, None)
            report = collect(outputs, None, confirm_labs=True)
            self.assertNotIn('labs', legacy['fitted_resources'])
            self.assertEqual(report['fitted_resources']['labs']['used'], 962)
            self.assertEqual(report['evidence'], legacy['evidence'])
    def test_malformed(self):
        self.assertEqual(metric_rows('Total LABs : N/A\nTotal logic elements : 100 things'),{})
if __name__=='__main__': unittest.main()
