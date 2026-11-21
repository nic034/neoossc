#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OSSC v1.12 cross-stage DIGITAL validation, no physical HDMI/ADC qualification.

Source-first: invokes the production Verilator scanconverter and TVP frontend
test suites already in this repo, then verifies the Avalon/Python-to-IT6613
parallel pin bridge. All stages must really execute to return "PASS".
No real 1.12 CPU image is invented; no hardware write or flash operations.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
STAGES = (
    ("tvp7002_frontend_verilator", ["tests/sync_rtl/run_tests.py"], True),
    ("fpga_scanconverter_verilator", ["tests/video_rtl/run_tests.py"], True),
    ("tvp_fpga_it6613_connected_rtl", ["tests/video_integrated_rtl/run_tests.py"], True),
    ("tvp_fpga_linebuf_bram_connected_rtl",
     ["tests/video_integrated_rtl/run_tests.py","--linebuf"], True),
    ("tvp_fpga_linebuf_gradient_integrity",
     ["tests/video_integrated_rtl/run_tests.py","--linebuf","--gradient"], True),
    ("tvp_fpga_linebuf_spatial_alignment",
     ["tests/video_integrated_rtl/run_tests.py","--linebuf","--spatial"], True),
    ("tvp_fpga_linebuf_independent_clocks",
     ["tests/video_integrated_rtl/run_tests.py","--linebuf","--dual-clock","--phase-sweep"], True),
    ("guest_avalon_tvp_it6613_parallel", ["-m", "unittest", "discover",
                                        "-s", "tests/video_pin_bridge", "-v"], False),
)


def run(*, timeout=300, phase_timeout=1200, runner=None, env=None):
    if runner is None:
        runner = subprocess.run
    variables = dict(os.environ if env is None else env)
    stages = []
    for name, args, needs_verilator in STAGES:
        if needs_verilator and not variables.get("VERILATOR") and not shutil.which("verilator"):
            stages.append({"name": name, "status": "BLOCKED_NO_VERILATOR",
                           "reason": "Verilator executable not installed or supplied"})
            continue
        command = [sys.executable, *args]
        stage_timeout = phase_timeout if "--phase-sweep" in args else timeout
        try:
            proc = runner(command, cwd=str(ROOT), env=variables,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, timeout=stage_timeout, check=False)
            status = "PASS" if proc.returncode == 0 else "FAIL"
            stages.append({"name": name, "status": status,
                           "returncode": proc.returncode,
                           "log_tail": proc.stdout[-12000:]})
        except (OSError, subprocess.TimeoutExpired) as exc:
            stages.append({"name": name, "status": "BLOCKED",
                           "reason": str(exc)[:1000]})
    trace_dir=variables.get("NEOOSSC_VIDEO_DIAG_DIR")
    required_phases=(1,50,100,199,200,300,399)
    trace_phases=[p for p in required_phases
                  if trace_dir and (Path(trace_dir)/f"phase_{p:03d}.log").is_file()]
    # Mere file presence is not enough. Require the actual stock RTL driver's
    # diagnostic header, completed failure-aware summary and explicit PASS in
    # EACH phase. This remains a digital bench test, never hardware validation.
    validated_phases=[]
    for p in trace_phases:
        payload=(Path(trace_dir)/f"phase_{p:03d}.log").read_text(
            encoding="utf-8",errors="replace")
        if ("kind,tick,x,y,rgb24,hs,vs,de,ram_write,detail" in payload
            and "# summary,rtl_test_pass=1" in payload
            and "STOCK112_TWO_CLOCKS_TEST_PASS" in payload):
            validated_phases.append(p)
    trace_complete=len(validated_phases)==len(required_phases)
    digital_pass=all(stage["status"]=="PASS" for stage in stages)
    if trace_dir:
        digital_pass=digital_pass and trace_complete
    return {
        "schema": "NEOOSSC_V50_EIGHT_STAGE_FIRST_DIFFERENCE_TRACE",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "stages": stages,
        "all_digital_checks_passed": digital_pass,
        "production_rtl_executed": all(s["status"] == "PASS" for s in stages[:7]) and
                                   (not trace_dir or trace_complete),
        "linebuf_rtl_path_executed": stages[3]["status"] == "PASS",
        "linebuf_gradient_integrity_executed": stages[4]["status"] == "PASS",
        "linebuf_spatial_oracle_executed": stages[5]["status"] == "PASS",
        "linebuf_spatial_frame_delimiter": "registered_output_de_xy",
        "linebuf_output_frames_confirmed": stages[5]["status"] == "PASS",
        "linebuf_separate_pclk_phase_executed": stages[6]["status"] == "PASS",
        "linebuf_output_phase_sweep": [1, 50, 100, 199, 200, 300, 399],
        "linebuf_trace_requested": bool(trace_dir),
        "linebuf_trace_directory": str(trace_dir) if trace_dir else None,
        "linebuf_trace_phase_files_present": trace_phases,
        "linebuf_trace_validated_phase_files": validated_phases,
        "linebuf_trace_digital_evidence_complete": trace_complete,
        "linebuf_trace_all_phase_files_present": len(trace_phases)==7,
        "linebuf_output_phase_sweep_executed": stages[6]["status"] == "PASS",
        "linebuf_finite_pclk_waveform_executed": stages[6]["status"] == "PASS",
        "tvp_cap_input_setup_verified_rtl": stages[6]["status"] == "PASS",
        "tvp_cap_input_setup_ticks": 200,
        "tvp_cap_cold_start_sample_qualified": False,
        "linebuf_cap_high_ticks_nominal": 200,
        "linebuf_out_high_ticks_nominal": 200,
        "linebuf_phase_sweep_timeout_seconds": phase_timeout,
        "linebuf_independent_frequency_qualified": False,
        "linebuf_spatial_alignment_verified": False,
        "altera_mf_vendor_model_executed": False,
        "cpu_firmware_stock_112_booted": False,
        "tvp7002_analog_rgb_s_emulated": False,
        "fpga_linebuffer_emif_pll_fully_emulated": False,
        "it6613_tmds_emulated": False,
        "hdmi_physical_output_verified": False,
        "flash_permission": False,
        "qualification": "NOT_QUALIFIED"
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, required=True, help="New JSON evidence report")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--phase-timeout", type=int, default=1200,
                    help="Separate total deadline for RTL compile plus seven phase runs")
    ns = ap.parse_args(argv)
    if not (10 <= ns.timeout <= 1800):
        ap.error("Timeout must be 10..1800 seconds")
    if not 900 <= ns.phase_timeout <= 1800:
        ap.error("Phase sweep timeout must be 900..1800 seconds")
    if ns.output.suffix.lower() != ".json" or ns.output.exists():
        ap.error("Output must be a new JSON path; refusing to overwrite")
    diagnostic_dir=ns.output.with_suffix(".phase-traces")
    if diagnostic_dir.exists():
        ap.error("Trace directory already exists; refusing to overwrite")
    variables={**os.environ,"NEOOSSC_VIDEO_DIAG_DIR":str(diagnostic_dir.resolve())}
    report = run(timeout=ns.timeout, phase_timeout=ns.phase_timeout,
                 env=variables)
    ns.output.parent.mkdir(parents=True, exist_ok=True)
    ns.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    print(json.dumps({**{k: v for k, v in report.items() if k != "stages"},
                      "stage_statuses": {s["name"]: s["status"] for s in report["stages"]}},
                     indent=2, ensure_ascii=False))
    return 0 if report["all_digital_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
