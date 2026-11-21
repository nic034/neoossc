"""Pin the immutable official OSSC stock v1.12 video RTL reference bytes.

Vendor copy is sourced from marqs85/ossc @ 429b0f720178f98e96b7ab63ff79934ed6026536.
SHA-1 is the canonical Git blob object ID (NOT an authenticity signature).
The independent GitHub-side source comparison must still be recorded separately.
"""
import hashlib
import re
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[2]
VENDOR=ROOT/"reference112"/"rtl"
STOCK_BLOBS={
    "tvp7002_frontend.v":"6e99bdb2fb0286a9f591ff9f19a3cc5d7e5a097e",
    "scanconverter.v":"fe5c8efecca27feeee67a68cdea514926e871207",
    "videogen.v":"935f789647e8bd9c1a5f736a8d3d3d97962fd309",
    "linebuf_top.v":"0c2ff812513744df0552cb2831ec9974bbb9de7e",
    "linebuf.v":"4190b1f7fc745bceaff9beed42c15ef59a0ea0fd",
    "lpm_mult_sl.v":"7818116395114ba5b9413c9742d0719bd947c58b",
    "lpm_mult_8x5_9.v":"e27b9dc8a65fcbbef06a5b425d28beb43e05d3dc",
    "lat_tester_includes.v":"c0a4915149a0b21a28a1a67a9e302b15b88e7bab",
}


class TestStockFidelity(unittest.TestCase):
    def test_vendor_files_byte_exact_to_pinned_official_git_blobs(self):
        for name, expected in STOCK_BLOBS.items():
            with self.subTest(name=name):
                payload=(VENDOR/name).read_bytes()
                digest=hashlib.sha1(b"blob "+str(len(payload)).encode()+
                                    b"\0"+payload).hexdigest()
                self.assertEqual(digest,expected)

    def test_stock_interface_does_not_use_later_neoossc_ports(self):
        tvp=(VENDOR/"tvp7002_frontend.v").read_text()
        sc=(VENDOR/"scanconverter.v").read_text()
        # Check only the module's PORT LIST. Stock scanconverter has an
        # internal register x_ctr_shmask_pp; that is NOT a newer public port.
        self.assertNotIn("lumacode_data",tvp.split(");",1)[0])
        self.assertNotIn("x_ctr_shmask",sc.split(");",1)[0])
        self.assertIn("x_ctr_shmask_pp",sc)
        self.assertIn("module tvp7002_frontend",tvp)
        self.assertIn("module scanconverter",sc)

    def test_all_original_module_ports_are_wired_exactly_once(self):
        top=(ROOT/"tests/video_integrated_rtl/neoossc_rtl_video_link.sv").read_text()
        cases=(
            ("tvp7002_frontend","fe", "tvp7002_frontend.v"),
            ("scanconverter", "sc", "scanconverter.v"),
        )
        for mod, inst, source in cases:
            with self.subTest(module=mod):
                rtl=(VENDOR/source).read_text()
                decl=re.search(r"\bmodule\s+"+re.escape(mod)+r"\s*\((.*?)\);",
                               rtl,re.S)
                self.assertIsNotNone(decl,"Original module header missing")
                declared=re.findall(r"\b(?:input|output)\s+(?:reg\s+)?"
                                    r"(?:\[[^]]+\]\s+)?([A-Za-z_]\w*)",
                                    decl.group(1))
                self.assertGreater(len(declared),25)
                # Permit the original module parameter override but no
                # synthesis-time change of its port names.
                wired=re.search(r"\b"+re.escape(mod)+r"\s*(?:#\(.*?\)\s*)?"
                                +re.escape(inst)+r"\s*\((.*?)\);",top,re.S)
                self.assertIsNotNone(wired,"Integration module instance missing")
                connections=re.findall(r"\.([A-Za-z_]\w*)\s*\(",
                                       wired.group(1))
                self.assertEqual(sorted(connections),sorted(declared))
                self.assertEqual(len(connections),len(set(connections)),
                                 "Duplicate port connection")

    def test_integrator_uses_only_pinned_video_rtl(self):
        runner=(ROOT/"tests/video_integrated_rtl/run_tests.py").read_text()
        top=(ROOT/"tests/video_integrated_rtl/neoossc_rtl_video_link.sv").read_text()
        self.assertIn('STOCK_RTL=ROOT/"reference112"/"rtl"',runner)
        self.assertIn('str(STOCK_RTL/"scanconverter.v")',runner)
        self.assertIn('str(STOCK_RTL/"tvp7002_frontend.v")',runner)
        self.assertNotIn('str(ROOT/"rtl/scanconverter.v")',runner)
        self.assertNotIn("lumacode_data",top)
        self.assertNotIn("x_ctr_shmask",top)
        self.assertIn(".ext_R_i((USE_LINEBUF == 0) ? fr : 8\'h00)",top)
        self.assertIn(".ext_G_i((USE_LINEBUF == 0) ? fg : 8\'h00)",top)
        self.assertIn(".ext_B_i((USE_LINEBUF == 0) ? fb : 8\'h00)",top)


    def test_real_linebuf_mode_cannot_silently_bypass_ram(self):
        runner=(ROOT/"tests/video_integrated_rtl/run_tests.py").read_text()
        top=(ROOT/"tests/video_integrated_rtl/neoossc_rtl_video_link.sv").read_text()
        tb=(ROOT/"tests/video_integrated_rtl/test_linebuf_connected.cpp").read_text()
        for expected in (
            'str(STOCK_RTL/"linebuf_top.v")',
            'str(STOCK_RTL/"linebuf.v")',
            'str(HERE/"altsyncram_linebuf_behavior.sv")',
            '"-GUSE_LINEBUF=1"',
            '"test_linebuf_connected.cpp"',
        ):
            self.assertIn(expected,runner)
        for expected in (
            ".lb_enable(USE_LINEBUF != 0)",
            ".ext_sync_mode(USE_LINEBUF == 0)",
            ".R_i(fr)", ".G_i(fg)", ".B_i(fb)",
            "sc.linebuf_top_inst.genblk1.linebuf_wren",
        ):
            self.assertIn(expected,top)
        self.assertIn("d.lb_write_event",tb)
        self.assertIn("rgb_ok==active && rgb_error==0",tb)
        self.assertNotIn("altera_mf_vendor_model=true",tb)

    def test_gradient_witness_is_from_stock_linebuf_and_never_claims_alignment(self):
        runner=(ROOT/"tests/video_integrated_rtl/run_tests.py").read_text()
        gate=(ROOT/"tools/validate_video_chain_v36.py").read_text()
        tb=(ROOT/"tests/video_integrated_rtl/test_linebuf_gradient.cpp").read_text()
        for fragment in ('p.add_argument("--gradient"', 'p.error("--gradient/--spatial/--dual-clock requires --linebuf")',
                         '"test_linebuf_gradient.cpp" if gradient else'):
            self.assertIn(fragment,runner)
        for fragment in ('"tvp_fpga_linebuf_gradient_integrity"',
                         '"--linebuf","--gradient"', 'NEOOSSC_V50_EIGHT_STAGE_FIRST_DIFFERENCE_TRACE',
                         '"linebuf_spatial_alignment_verified": False'):
            self.assertIn(fragment,gate)
        for fragment in ('d.lb_write_event', 'd.it_de', 'observed.size()>=1024u',
                         'allowed.count(rgb)', 'pixel_alignment_verified=false',
                         'vendor_altsyncram=false'):
            self.assertIn(fragment,tb)
        self.assertNotIn('pixel_alignment_verified=true',tb)

    def test_spatial_witness_requires_genuine_stock_ram_and_native_oracle(self):
        top=(ROOT/"tests/video_integrated_rtl/neoossc_rtl_video_link.sv").read_text()
        runner=(ROOT/"tests/video_integrated_rtl/run_tests.py").read_text()
        oracle=(ROOT/"tests/video_integrated_rtl/coordinate_oracle.h").read_text()
        connected=(ROOT/"tests/video_integrated_rtl/test_linebuf_spatial.cpp").read_text()
        native=(ROOT/"tests/video_integrated_rtl/test_coordinate_oracle.cpp").read_text()
        gate=(ROOT/"tools/validate_video_chain_v36.py").read_text()
        workflow=(ROOT/".github/workflows/host-validation.yml").read_text()
        for fragment in ("output reg [11:0] it_x", "output reg [10:0] it_y",
                         "it_x <= sx; it_y <= sy;"):
            self.assertIn(fragment,top)
        for fragment in ('p.add_argument("--spatial"', 'p.error("--gradient/--spatial/--dual-clock requires --linebuf")',
                         '"test_linebuf_spatial.cpp" if spatial else'):
            self.assertIn(fragment,runner)
        for fragment in ("encode_position(", "decode_position(",
                         "dominant_offset()", "dominant_count()==interior"):
            self.assertIn(fragment,oracle)
        for fragment in ("capture.observe(d.it_de,unsigned(d.it_x),unsigned(d.it_y)",
                         "capture.pass()","original_RTL_linebuf=true"):
            self.assertIn(fragment,connected)
        for fragment in ("shifted rows were accepted", "repeated columns were accepted",
                         "corrupt RGB was accepted", "frozen image was accepted"):
            self.assertIn(fragment,native)
        for fragment in ("NEOOSSC_V50_EIGHT_STAGE_FIRST_DIFFERENCE_TRACE",
                         '"tvp_fpga_linebuf_spatial_alignment"',
                         '"linebuf_spatial_oracle_executed": stages[5]["status"] == "PASS"',
                         '"linebuf_spatial_alignment_verified": False'):
            self.assertIn(fragment,gate)
        self.assertIn("test_coordinate_oracle.cpp",workflow)
        self.assertIn("video_chain_v50_ci.json",workflow)

    def test_v43_spatial_oracle_has_no_fabricated_phase_or_forgiven_pixels(self):
        header=(ROOT/"tests/video_integrated_rtl/coordinate_oracle.h").read_text()
        native=(ROOT/"tests/video_integrated_rtl/test_coordinate_oracle.cpp").read_text()
        driver=(ROOT/"tests/video_integrated_rtl/test_linebuf_spatial.cpp").read_text()
        for fragment in (
            "repeated_source=0, repeated_output=0",
            "frame_source", "frame_output", "frame_samples",
            "unsigned expected_frames=1",
            "dominant_count()==interior",
            "positions->second.size()!=n->second",
        ):
            self.assertIn(fragment,header)
        for forbidden in (
            "xy.first<32", "xy.first>80", "xy.second<18", "xy.second>30",
            "dominant_count()*1000 >= interior*995",
        ):
            self.assertNotIn(forbidden,header)
        for fragment in (
            "valid source phase dx=28 was rejected",
            "single wrong valid RGB was accepted",
            "repeated frame tag was accepted",
            "one-pixel inter-frame phase drift was accepted",
            "NEOOSSC_V43_SPATIAL_CHECKER_SYNTHETIC_ONLY",
        ):
            self.assertIn(fragment,native)
        self.assertNotIn("unsigned(n/FRAME-WARMUP)",driver)
        self.assertIn("capture.observe(d.it_de,unsigned(d.it_x),unsigned(d.it_y)",driver)
        self.assertIn("capture.pass()",driver)
        self.assertIn("source_duplicates=",driver)
        self.assertIn("output_duplicates=",driver)

    def test_v44_output_frame_capture_is_not_input_clock_partitioned(self):
        capture=(ROOT/"tests/video_integrated_rtl/output_frame_capture.h").read_text()
        native=(ROOT/"tests/video_integrated_rtl/test_output_frame_capture.cpp").read_text()
        driver=(ROOT/"tests/video_integrated_rtl/test_linebuf_spatial.cpp").read_text()
        workflow=(ROOT/".github/workflows/host-validation.yml").read_text()
        for fragment in ("class OutputFrameCapture",
                         "x!=0 || y!=0", "pixel_index%W", "pixel_index/W",
                         "oracle.observe(rgb,x,y,complete_frames)",
                         "unexpected_active", "out_of_order"):
            self.assertIn(fragment,capture)
        for fragment in ("ignored_prefix==130",
                         "dropped pixel in frame 2 accepted",
                         "output coordinate reordering accepted",
                         "source RGB phase drift accepted",
                         "active DE outside frame accepted"):
            self.assertIn(fragment,native)
        self.assertIn("capture.observe(d.it_de,unsigned(d.it_x),unsigned(d.it_y)",driver)
        self.assertNotIn("unsigned(n/FRAME-WARMUP)",driver)
        self.assertIn("OUTPUT_WINDOW=5",driver)
        self.assertIn("test_output_frame_capture.cpp",workflow)

    def test_v45_two_clocks_are_separate_and_original_rtl_is_unchanged(self):
        top=(ROOT/"tests/video_integrated_rtl/neoossc_rtl_video_link.sv").read_text()
        driver=(ROOT/"tests/video_integrated_rtl/test_linebuf_dualclock.cpp").read_text()
        runner=(ROOT/"tests/video_integrated_rtl/run_tests.py").read_text()
        gate=(ROOT/"tools/validate_video_chain_v36.py").read_text()
        for fragment in (
            "parameter integer SEPARATE_CLOCKS=0",
            "input clk_out",
            "(SEPARATE_CLOCKS != 0) ? clk_out : clk",
            ".PCLK_CAP_i(clk), .PCLK_OUT_i(pclk_output)",
            "always @(posedge pclk_output)",
        ):
            self.assertIn(fragment,top)
        for fragment in ("VerilatedContext context", "context.timeInc(",
                         "d.clk=1;d.clk_measure=1;d.eval()",
                         "d.clk_out=1;d.eval()",
                         "coincident_edges==0",
                         "timing_closure_proven=false"):
            self.assertIn(fragment,driver)
        scheduler=(ROOT/"tests/video_integrated_rtl/dual_clock_schedule.h").read_text()
        native_clock=(ROOT/"tests/video_integrated_rtl/test_dual_clock_schedule.cpp").read_text()
        self.assertIn("DualClockWaveform schedule(cap_limit,slip?401:400,phase)",driver)
        self.assertIn("#include \"dual_clock_waveform.h\"",driver)
        self.assertIn("schedule.next(edge)",driver)
        for fragment in ("CAP_PERIOD=400", "OUT_INITIAL_PHASE=100",
                         "out_next+=out_period_units"):
            self.assertIn(fragment,scheduler)
        for fragment in ("NEOOSSC_V46_PHASE_SWEEP_SYNTHETIC_ONLY",
                         "skew_collisions>0", "nominal separated edges coincide"):
            self.assertIn(fragment,native_clock)
        self.assertIn('"test_linebuf_dualclock.cpp" if dual_clock else',runner)
        self.assertIn('"-GSEPARATE_CLOCKS=1"',runner)
        self.assertIn('p.add_argument("--dual-clock"',runner)
        self.assertIn('p.add_argument("--clock-slip"',runner)
        self.assertIn('p.add_argument("--phase-sweep"',runner)
        self.assertIn('p.add_argument("--phase-units"',runner)
        self.assertIn('phases=(1,50,100,199,200,300,399) if phase_sweep',runner)
        self.assertIn('"--linebuf","--dual-clock","--phase-sweep"',gate)
        self.assertIn('"linebuf_output_phase_sweep_executed": stages[6]["status"] == "PASS"',gate)
        self.assertIn('"linebuf_finite_pclk_waveform_executed": stages[6]["status"] == "PASS"',gate)
        self.assertIn('"tvp_cap_input_setup_verified_rtl": stages[6]["status"] == "PASS"',gate)

        self.assertIn('NEOOSSC_V50_EIGHT_STAGE_FIRST_DIFFERENCE_TRACE',gate)
        self.assertIn('"tvp_fpga_linebuf_independent_clocks"',gate)
        self.assertIn('"linebuf_separate_pclk_phase_executed": stages[6]["status"] == "PASS"',gate)
        self.assertIn('"linebuf_independent_frequency_qualified": False',gate)

    def test_v50_diagnostic_is_bounded_and_attached_to_stock_rtl_driver(self):
        driver=(ROOT/"tests/video_integrated_rtl/test_linebuf_dualclock.cpp").read_text()
        header=(ROOT/"tests/video_integrated_rtl/video_first_diff_trace.h").read_text()
        native=(ROOT/"tests/video_integrated_rtl/test_video_first_diff_trace.cpp").read_text()
        runner=(ROOT/"tests/video_integrated_rtl/run_tests.py").read_text()
        gate=(ROOT/"tools/validate_video_chain_v36.py").read_text()
        workflow=(ROOT/".github/workflows/host-validation.yml").read_text()
        for fragment in ('#include "video_first_diff_trace.h"',
                         'std::make_unique<neoossc::VideoFirstDiffTrace>(std::cout,12)',
                         'trace->capture(edge.time_units',
                         'trace->output(edge.time_units',
                         'if(trace) trace->finish(pass)', '--diagnostic'):
            self.assertIn(fragment,driver)
        for fragment in ('RAM_WRITE_CAP','CAP_HS_EDGE','OUT_VS_EDGE',
                         'RGB_UNDECODABLE_CANDIDATE','RGB_PHASE_CHANGE_CANDIDATE',
                         'OUT_XY_JUMP','OUT_XY_BOUNDS',
                         'vendor_ram_qualified=0'):
            self.assertIn(fragment,header)
        for fragment in ('NEOOSSC_V50_FIRST_DIFFERENCE_TRACE_SYNTHETIC_ONLY',
                         'log.size()<10000', 'actual_rtl_executed=false'):
            self.assertIn(fragment,native)
        for fragment in ('p.add_argument("--diagnostic-dir"',
                         'diagnostic_dir.mkdir(parents=True,exist_ok=False)',
                         '(diagnostic_dir/"verilator_build.log").write_text',
                         'report=diagnostic_dir/f"phase_{phase:03d}.log"',
                         'executable.append("--diagnostic")'):
            self.assertIn(fragment,runner)
        for fragment in ('NEOOSSC_V50_EIGHT_STAGE_FIRST_DIFFERENCE_TRACE',
                         '"linebuf_trace_requested": bool(trace_dir)',
                         '"linebuf_trace_phase_files_present": trace_phases'):
            self.assertIn(fragment,gate)
        self.assertIn('test_video_first_diff_trace.cpp',workflow)
        self.assertIn('video_chain_v50_ci.phase-traces/',workflow)

    def test_v49_tvp_input_has_real_cap_setup_before_rising_edge(self):
        driver=(ROOT/"tests/video_integrated_rtl/test_linebuf_dualclock.cpp").read_text()
        helper=(ROOT/"tests/video_integrated_rtl/capture_input_setup.h").read_text()
        native=(ROOT/"tests/video_integrated_rtl/test_capture_input_setup.cpp").read_text()
        workflow=(ROOT/".github/workflows/host-validation.yml").read_text()
        rising=driver.split("if(edge.capture) {",1)[1].split(
            "            } else {",1)[0]
        falling=driver.split("if(edge.capture) {",1)[1].split(
            "            } else {",1)[1].split(
            "        } else {\n            if(edge.rising) {",1)[0]
        for wire in ("tvp_r","tvp_g","tvp_b","tvp_hs","tvp_vs"):
            self.assertNotIn("d."+wire+"=",rising,
                "Never change TVP source signals on CAP sampling edge")
            self.assertIn("d."+wire+"=next.",falling)
        self.assertIn("input_setup.prime(0)",driver)
        self.assertIn("input_setup.capture_rise(cap_cycles,edge.time_units)",rising)
        self.assertIn("input_setup.prepare_on_fall(cap_cycles,edge.time_units)",falling)
        self.assertIn("input_setup.prepared_updates()+1==cap_cycles",driver)
        self.assertIn("CaptureInputSetup::SETUP_TICKS",driver)
        self.assertIn("time-prepared_at_!=SETUP_TICKS",helper)
        self.assertIn("time-last_rise_!=SETUP_TICKS",helper)
        self.assertIn("NEOOSSC_V49_CAPTURE_INPUT_SETUP_SYNTHETIC_ONLY",native)
        self.assertIn("test_capture_input_setup.cpp",workflow)

    def test_v48_both_clocks_have_finite_high_and_low_pulses(self):
        driver=(ROOT/"tests/video_integrated_rtl/test_linebuf_dualclock.cpp").read_text()
        waveform=(ROOT/"tests/video_integrated_rtl/dual_clock_waveform.h").read_text()
        native=(ROOT/"tests/video_integrated_rtl/test_dual_clock_waveform.cpp").read_text()
        workflow=(ROOT/".github/workflows/host-validation.yml").read_text()
        for fragment in ("struct ClockTransition", "CAP_HIGH=200",
                         "if(cap_fall==t)", "else if(out_fall==t)",
                         "ev.coincident_rises=(cap_rise==out_rise",
                         "ev.rising=false", "out_high_flag=false",
                         "out_next_fall=t+out_high_"):
            self.assertIn(fragment,waveform)
        for fragment in ("DualClockWaveform schedule(cap_limit,slip?401:400,phase)",
                         "if(edge.rising)",
                         "d.clk=0;d.clk_measure=0;d.eval()",
                         "d.clk_out=0;d.eval()",
                         "cap_falls==cap_cycles", "out_falls==out_cycles",
                         "high_width_cap_units=", "high_width_out_units="):
            self.assertIn(fragment,driver)
        for fragment in ("NEOOSSC_V48_TWO_CLOCK_FINITE_DUTY_SYNTHETIC_ONLY",
                         "tested_phases=", "skew_posedge_collisions=",
                         "rejected_invalid_configs="):
            self.assertIn(fragment,native)
        self.assertIn("test_dual_clock_waveform.cpp",workflow)

    def test_v47_cap_domain_witness_not_sampled_on_output_pclk(self):
        driver=(ROOT/"tests/video_integrated_rtl/test_linebuf_dualclock.cpp").read_text()
        witness=(ROOT/"tests/video_integrated_rtl/capture_domain_witness.h").read_text()
        native=(ROOT/"tests/video_integrated_rtl/test_capture_domain_witness.cpp").read_text()
        workflow=(ROOT/".github/workflows/host-validation.yml").read_text()
        # Real driver branch boundaries, not mere presence of class names.
        capture_branch=driver.split("if(edge.capture) {",1)[1].split(
            "        } else {\n            if(edge.rising) {",1)[0]
        output_branch=driver.split("        } else {\n            if(edge.rising) {",1)[1].split(
            "    }\n    const bool pass=",1)[0]
        self.assertIn("witness.capture_rising(d.fe_de,d.lb_write_event)",capture_branch)
        self.assertNotIn("witness.capture_rising(",output_branch)
        self.assertNotIn("d.fe_de",output_branch)
        self.assertNotIn("d.lb_write_event",output_branch)
        self.assertIn("witness.output_rising(d.it_de)",output_branch)
        self.assertIn("witness.output_window_open()",output_branch)
        self.assertIn("witness.sufficient_capture_traffic(",driver)
        self.assertIn("warmup_capture_edges",witness)
        self.assertIn("capture_edges >= warmup_capture_edges",witness)
        self.assertIn("output_window_open()",witness)
        for proof in ("w->frontend_de==200", "linebuf_writes==114",
                      "faster.output_edges==2000", "slower.output_edges==998",
                      "real_RTL_executed=false NOT_QUALIFIED"):
            self.assertIn(proof,native)
        self.assertIn("tests/video_integrated_rtl/test_capture_domain_witness.cpp",workflow)

    def test_icarus_smoke_must_use_stock_112_frontend(self):
        """Regression: an Icarus stock-1.12 label must not load enhanced RTL."""
        tb=(ROOT/"validation/rtl_frontend/tvp_frontend_rtl_smoke.sv").read_text()
        workflow=(ROOT/".github/workflows/host-validation.yml").read_text()
        self.assertIn("tvp7002_frontend dut(",tb)
        self.assertNotIn(".lumacode_data(",tb)
        self.assertNotIn(".lumacode_addr(",tb)
        self.assertNotIn(".lumacode_rden(",tb)
        self.assertIn(
            "validation/rtl_frontend/tvp_frontend_rtl_smoke.sv reference112/rtl/tvp7002_frontend.v",
            workflow)
        self.assertNotIn(
            "validation/rtl_frontend/tvp_frontend_rtl_smoke.sv rtl/tvp7002_frontend.v",
            workflow)

    def test_linebuf_v39_stays_stock_and_never_claims_vendor_model(self):
        """The stock wrapper and model must remain separately identified."""
        wrapper=(VENDOR/"linebuf.v").read_text()
        behavioral=(ROOT/"tests/video_integrated_rtl/altsyncram_linebuf_behavior.sv").read_text()
        bench=(ROOT/"tests/video_integrated_rtl/tb_stock112_linebuf.sv").read_text()
        workflow=(ROOT/".github/workflows/host-validation.yml").read_text()
        self.assertIn("altsyncram\taltsyncram_component",wrapper)
        self.assertIn("module altsyncram",behavioral)
        self.assertIn("TEST-ONLY",behavioral)
        self.assertIn("module tb_stock112_linebuf;",bench)
        self.assertIn("reference112/rtl/linebuf.v",workflow)
        self.assertIn("tests/video_integrated_rtl/altsyncram_linebuf_behavior.sv",workflow)
        self.assertNotIn("            rtl/linebuf.v",workflow)



if __name__=="__main__":
    unittest.main()
