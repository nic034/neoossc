"""Fail-closed orchestration of existing real Verilator suites and digital bus."""
from pathlib import Path
from types import SimpleNamespace
import importlib.util
import unittest
import subprocess
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "validate_video_chain_v36.py"
SPEC = importlib.util.spec_from_file_location("video_gate", SCRIPT)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


class Gate(unittest.TestCase):
    def test_all_stages_pass_still_no_hardware_qualification(self):
        seen = []
        def fake(command, **kwargs):
            seen.append(command)
            return SimpleNamespace(returncode=0, stdout="PASS on synthetic data")
        report = m.run(runner=fake, env={"VERILATOR":"python -m verilator"})
        self.assertEqual(len(seen),8)
        self.assertEqual(report["schema"],"NEOOSSC_V50_EIGHT_STAGE_FIRST_DIFFERENCE_TRACE")
        self.assertTrue(report["production_rtl_executed"])
        self.assertTrue(report["linebuf_rtl_path_executed"])
        self.assertTrue(report["linebuf_gradient_integrity_executed"])
        self.assertTrue(report["linebuf_spatial_oracle_executed"])
        self.assertTrue(report["linebuf_output_frames_confirmed"])
        self.assertTrue(report["linebuf_separate_pclk_phase_executed"])
        self.assertTrue(report["linebuf_output_phase_sweep_executed"])
        self.assertTrue(report["linebuf_finite_pclk_waveform_executed"])
        self.assertTrue(report["tvp_cap_input_setup_verified_rtl"])
        self.assertEqual(report["tvp_cap_input_setup_ticks"],200)
        self.assertFalse(report["tvp_cap_cold_start_sample_qualified"])
        self.assertEqual(report["linebuf_cap_high_ticks_nominal"],200)
        self.assertEqual(report["linebuf_out_high_ticks_nominal"],200)
        self.assertEqual(report["linebuf_output_phase_sweep"],[1,50,100,199,200,300,399])
        self.assertFalse(report["linebuf_trace_requested"])
        self.assertEqual(report["linebuf_trace_phase_files_present"],[])
        self.assertFalse(report["linebuf_trace_all_phase_files_present"])
        self.assertFalse(report["linebuf_independent_frequency_qualified"])
        self.assertEqual(report["linebuf_spatial_frame_delimiter"],"registered_output_de_xy")
        self.assertFalse(report["linebuf_spatial_alignment_verified"])
        self.assertFalse(report["altera_mf_vendor_model_executed"])
        self.assertTrue(report["all_digital_checks_passed"])
        self.assertFalse(report["flash_permission"])
        self.assertFalse(report["it6613_tmds_emulated"])
        self.assertFalse(report["cpu_firmware_stock_112_booted"])

    def test_failed_real_frontend_blocks_cross_stage_pass(self):
        counter = [0]
        def fake(command, **kwargs):
            counter[0] += 1
            return SimpleNamespace(returncode=1 if counter[0] == 1 else 0,stdout="fail")
        report = m.run(runner=fake,env={"VERILATOR":"python -m verilator"})
        self.assertEqual(report["stages"][0]["status"],"FAIL")
        self.assertFalse(report["production_rtl_executed"])
        self.assertFalse(report["all_digital_checks_passed"])

    def test_absent_verilator_blocks_real_rtl(self):
        seen = []
        def fake(command, **kwargs):
            seen.append(command)
            return SimpleNamespace(returncode=0,stdout="mock")
        with patch.object(m.shutil, "which", return_value=None):
            report=m.run(runner=fake,env={})
        self.assertEqual(len(seen),1)
        self.assertEqual(report["stages"][0]["status"],"BLOCKED_NO_VERILATOR")
        self.assertEqual(report["stages"][1]["status"],"BLOCKED_NO_VERILATOR")
        self.assertEqual(report["stages"][2]["status"],"BLOCKED_NO_VERILATOR")
        self.assertEqual(report["stages"][3]["status"],"BLOCKED_NO_VERILATOR")
        self.assertEqual(report["stages"][4]["status"],"BLOCKED_NO_VERILATOR")
        self.assertEqual(report["stages"][5]["status"],"BLOCKED_NO_VERILATOR")
        self.assertEqual(report["stages"][6]["status"],"BLOCKED_NO_VERILATOR")
        self.assertFalse(report["production_rtl_executed"])

    def test_connected_ram_does_not_pass_if_only_bypass_passed(self):
        seen=[]
        def run(command,**kwargs):
            seen.append(command)
            is_ram=len(command)>2 and command[-1]=="--linebuf"
            return SimpleNamespace(returncode=1 if is_ram else 0,
                                   stdout="explicit RAM stage failure" if is_ram else "pass")
        report=m.run(runner=run,env={"VERILATOR":"python -m verilator"})
        self.assertEqual(len(seen),8)
        self.assertFalse(report["all_digital_checks_passed"])
        self.assertFalse(report["production_rtl_executed"])
        self.assertFalse(report["linebuf_rtl_path_executed"])
        self.assertTrue(report["linebuf_gradient_integrity_executed"])
        self.assertTrue(report["linebuf_spatial_oracle_executed"])
        self.assertEqual(report["stages"][3]["status"],"FAIL")
        self.assertEqual(report["stages"][2]["status"],"PASS")
        self.assertFalse(report["flash_permission"])

    def test_gradient_failure_blocks_digital_validation_even_when_ram_constant_passes(self):
        seen=[]
        def run(command,**kwargs):
            seen.append(command)
            is_gradient=command[-2:]==["--linebuf","--gradient"]
            return SimpleNamespace(returncode=2 if is_gradient else 0,
                                   stdout="gradient rejected" if is_gradient else "pass")
        report=m.run(runner=run,env={"VERILATOR":"python -m verilator"})
        self.assertEqual(len(seen),8)
        self.assertEqual(report["stages"][3]["status"],"PASS")
        self.assertEqual(report["stages"][4]["status"],"FAIL")
        self.assertTrue(report["linebuf_rtl_path_executed"])
        self.assertFalse(report["linebuf_gradient_integrity_executed"])
        self.assertFalse(report["all_digital_checks_passed"])
        self.assertFalse(report["production_rtl_executed"])
        self.assertFalse(report["flash_permission"])

    def test_spatial_failure_blocks_seven_stage_gate(self):
        seen=[]
        def run(command,**kwargs):
            seen.append(command)
            is_spatial=command[-2:]==["--linebuf","--spatial"]
            return SimpleNamespace(returncode=2 if is_spatial else 0,
                                   stdout="spatial mismatch" if is_spatial else "pass")
        report=m.run(runner=run,env={"VERILATOR":"custom-verilator"})
        self.assertEqual(len(seen),8)
        self.assertEqual(report["stages"][3]["status"],"PASS")
        self.assertEqual(report["stages"][4]["status"],"PASS")
        self.assertEqual(report["stages"][5]["status"],"FAIL")
        self.assertFalse(report["production_rtl_executed"])
        self.assertFalse(report["linebuf_spatial_oracle_executed"])
        self.assertFalse(report["linebuf_output_frames_confirmed"])
        self.assertFalse(report["all_digital_checks_passed"])
        self.assertFalse(report["linebuf_spatial_alignment_verified"])
        self.assertFalse(report["flash_permission"])

    def test_dual_clock_phase_failure_blocks_eight_stage_digital_gate(self):
        seen=[]
        def fake(command,**kwargs):
            seen.append(command)
            fail=command[-3:]==["--linebuf","--dual-clock","--phase-sweep"]
            return SimpleNamespace(returncode=2 if fail else 0,
                                   stdout="dualclock failure" if fail else "pass")
        report=m.run(runner=fake,env={"VERILATOR":"custom-verilator"})
        self.assertEqual(len(seen),8)
        self.assertEqual(report["stages"][5]["status"],"PASS")
        self.assertEqual(report["stages"][6]["status"],"FAIL")
        self.assertTrue(report["linebuf_spatial_oracle_executed"])
        self.assertFalse(report["linebuf_separate_pclk_phase_executed"])
        self.assertFalse(report["linebuf_output_phase_sweep_executed"])
        self.assertFalse(report["linebuf_finite_pclk_waveform_executed"])
        self.assertFalse(report["tvp_cap_input_setup_verified_rtl"])
        self.assertFalse(report["production_rtl_executed"])
        self.assertFalse(report["all_digital_checks_passed"])
        self.assertFalse(report["flash_permission"])

    def test_v47_seven_phase_verilator_has_independent_1200_second_deadline(self):
        observed=[]
        def fake(command,**kwargs):
            observed.append((command,kwargs["timeout"]))
            return SimpleNamespace(returncode=0,stdout="mock only")
        report=m.run(timeout=300,phase_timeout=1200,runner=fake,
                     env={"VERILATOR":"verilator"})
        self.assertEqual(len(observed),8)
        sweep=[(command,deadline) for command,deadline in observed
               if "--phase-sweep" in command]
        self.assertEqual(len(sweep),1)
        self.assertEqual(sweep[0][1],1200)
        self.assertTrue(all(deadline==300 for command,deadline in observed
                            if "--phase-sweep" not in command))
        self.assertEqual(report["linebuf_phase_sweep_timeout_seconds"],1200)
        self.assertFalse(report["flash_permission"])

    def test_v47_phase_sweep_timeout_is_fail_closed(self):
        def fake(command,**kwargs):
            if "--phase-sweep" in command:
                raise subprocess.TimeoutExpired(command,kwargs["timeout"])
            return SimpleNamespace(returncode=0,stdout="mock only")
        report=m.run(timeout=300,phase_timeout=1200,runner=fake,
                     env={"VERILATOR":"verilator"})
        self.assertEqual(report["stages"][6]["status"],"BLOCKED")
        self.assertFalse(report["linebuf_output_phase_sweep_executed"])
        self.assertFalse(report["linebuf_finite_pclk_waveform_executed"])
        self.assertFalse(report["tvp_cap_input_setup_verified_rtl"])
        self.assertFalse(report["production_rtl_executed"])
        self.assertFalse(report["all_digital_checks_passed"])
        self.assertFalse(report["flash_permission"])

    def test_v50_traces_not_invented_by_mock_runner(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            requested=str(Path(tmp)/"would-be-video-traces")
            def fake(command,**kwargs):
                return SimpleNamespace(returncode=0,stdout="simulator not actually run")
            report=m.run(runner=fake,env={
                "VERILATOR":"custom-verilator",
                "NEOOSSC_VIDEO_DIAG_DIR":requested})
            self.assertTrue(report["linebuf_trace_requested"])
            self.assertEqual(report["linebuf_trace_directory"],requested)
            self.assertEqual(report["linebuf_trace_phase_files_present"],[])
            self.assertFalse(report["linebuf_trace_all_phase_files_present"])
            self.assertEqual(report["linebuf_trace_validated_phase_files"],[])
            self.assertFalse(report["linebuf_trace_digital_evidence_complete"])
            self.assertFalse(report["production_rtl_executed"])
            self.assertFalse(report["all_digital_checks_passed"])
            self.assertFalse(report["flash_permission"])

    def test_exception_never_counts_as_pass(self):
        def bad(command, **kwargs):
            raise OSError("no execution")
        report=m.run(runner=bad,env={"VERILATOR":"custom-verilator"})
        self.assertEqual([x["status"] for x in report["stages"]],["BLOCKED"]*8)
        self.assertFalse(report["all_digital_checks_passed"])


if __name__ == "__main__":
    unittest.main()
