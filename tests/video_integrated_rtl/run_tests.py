#!/usr/bin/env python3
"""Build and run connected real OSSC 1.12 TVP -> FPGA RTL -> IT6613 input pins.

Only *pinned* OSSC v1.12 RTL at 429b0f7; not patched NeoOSSC RTL.
Only digital RTL. TVP7002 analog conversion, input PLL, actual RGBS sync
separator, physical IT6613 HDMI PHY and firmware 1.12 CPU boot are outside scope.
Default mode uses the explicit upstream-style line-buffer stub (bypass).
--linebuf mode instead compiles original stock 1.12 linebuf_top and linebuf.v
with a narrowly bounded TEST-ONLY altsyncram model, and refuses ext bypass.
"""
from collections import Counter
import argparse
from pathlib import Path
import os
import re
import shlex
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
STOCK_RTL=ROOT/"reference112"/"rtl"


def run(*, linebuf=False, gradient=False, spatial=False,
        dual_clock=False, clock_slip=False, phase_units=100, phase_sweep=False,
        diagnostic_dir=None):
    if (gradient or spatial or dual_clock) and not linebuf:
        raise ValueError('Gradient/spatial needs original linebuf RTL enabled')
    if sum(bool(x) for x in (gradient,spatial,dual_clock))>1:
        raise ValueError('Choose only one RGB/dual-clock test driver')
    if clock_slip and not dual_clock:
        raise ValueError('--clock-slip requires --dual-clock')
    if phase_sweep and not dual_clock:
        raise ValueError('--phase-sweep requires --dual-clock')
    if not 1 <= phase_units < 400:
        raise ValueError('--phase-units must be between 1 and 399')
    if diagnostic_dir is None and dual_clock:
        diagnostic_dir=os.environ.get("NEOOSSC_VIDEO_DIAG_DIR")
    if diagnostic_dir is not None and not dual_clock:
        raise ValueError('--diagnostic-dir requires --dual-clock')
    diagnostic_dir=Path(diagnostic_dir).resolve() if diagnostic_dir is not None else None
    if diagnostic_dir is not None and diagnostic_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing trace directory: {diagnostic_dir}")
    verilator=shlex.split(os.environ.get("VERILATOR","verilator"))
    if not verilator:
        raise RuntimeError("VERILATOR command is empty")
    config=(ROOT/"software/sys_controller/inc/avconfig.h").read_text(encoding="utf-8")
    found=re.search(r"^#define\s+SL_HYBRIDSTR_MAX\s+(\d+)",config,re.M)
    if found is None or not 0 <= int(found.group(1)) <= 31:
        raise RuntimeError("Unsupported original OSSC RTL hybrid strength")
    # Enforce exact stock v1.12 Git blob hashes/ports even when this runner
    # is invoked directly, without the GitHub CI workflow.
    subprocess.run([sys.executable, "-m", "unittest", "discover",
                    "-s", str(HERE), "-p", "test_vendor_fidelity.py", "-v"],
                   cwd=str(ROOT), check=True, timeout=30)
    # Source-first: identical bounded test-only linebuffer stub preparation
    # as tests/video_rtl/run_tests.py, no invented EMIF timing.
    src=(STOCK_RTL/"linebuf_top.v").read_text(encoding="utf-8")
    interface=src[src.index("module linebuf_top"):src.index("localparam EMIF_WR_MAXBURST")]
    outputs=re.findall(r"output\s+(?:reg\s+)?(?:\[[^\]]+\]\s+)?(\w+)",interface)
    if not {"R_linebuf","G_linebuf","B_linebuf"}.issubset(outputs):
        raise RuntimeError("Original linebuffer RTL interface changed")
    stub=interface+"\n"+"\n".join(f"assign {name} = '0;" for name in outputs)+"\nendmodule\n"
    if linebuf:
        # Disable all bypasses. Use production RTL and stock Intel IP wrapper;
        # only the proprietary altsyncram implementation is test-modeled.
        ram_sources=[str(STOCK_RTL/"linebuf_top.v"),
                     str(STOCK_RTL/"linebuf.v"),
                     str(HERE/"altsyncram_linebuf_behavior.sv")]
        driver=str(HERE/("test_linebuf_dualclock.cpp" if dual_clock else
                          ("test_linebuf_spatial.cpp" if spatial else
                           ("test_linebuf_gradient.cpp" if gradient else
                            "test_linebuf_connected.cpp"))))
    else:
        ram_sources=None
        driver=str(HERE/"test_integrated.cpp")
    with tempfile.TemporaryDirectory(prefix="neoossc-connected-rtl-") as temp:
        folder=Path(temp)
        if diagnostic_dir is not None:
            diagnostic_dir.mkdir(parents=True,exist_ok=False)
        if not linebuf:
            (folder/"linebuf_stub.sv").write_text(stub,encoding="utf-8")
        command=verilator+[
            "--cc","--exe","--build","-j","2",
            "--top-module","neoossc_rtl_video_link",
            *( ["-GUSE_LINEBUF=1", "-DNEOOSSC_TRACK_LINEBUF_WRITES"] if linebuf else [] ),
            *( ["-GSEPARATE_CLOCKS=1"] if dual_clock else [] ),
            "--Mdir",str(folder/"obj"),"-Wno-fatal",
            "-CFLAGS",f"-DSL_HYBRIDSTR_MAX={found.group(1)}",
            "-I"+str(STOCK_RTL),
            str(HERE/"stock112.vlt"),
            str(HERE/"neoossc_rtl_video_link.sv"),
            str(STOCK_RTL/"tvp7002_frontend.v"),
            str(STOCK_RTL/"scanconverter.v"),
            # No NeoOSSC custom neogeo_pixel.v in exact stock 1.12.
            str(STOCK_RTL/"videogen.v"),
            str(STOCK_RTL/"lpm_mult_8x5_9.v"),
            str(STOCK_RTL/"lpm_mult_sl.v"),
            str(ROOT/"tests/video_rtl/lpm_mult_model.sv"),
            *(ram_sources if linebuf else [str(folder/"linebuf_stub.sv")]),
            driver
        ]
        result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              text=True,check=False,timeout=240)
        if diagnostic_dir is not None:
            (diagnostic_dir/"verilator_build.log").write_text(
                result.stdout,encoding="utf-8")
        if result.returncode:
            print(result.stdout)
            raise SystemExit(result.returncode)
        warns=Counter(re.findall(r"%Warning-([A-Z0-9_]+)",result.stdout))
        print("Compiled connected stock 1.12 RTL (" + ("real linebuf wrapper / TEST-only RAM" if linebuf else "stubbed RAM") + "); warnings:",
              dict(warns),flush=True)
        # Build the pinned RTL ONCE. Every phase gets an independently
        # checked process exit code; any failure aborts the whole stage.
        phases=(1,50,100,199,200,300,399) if phase_sweep else (phase_units,)
        for phase in phases:
            executable=[str(folder/"obj/Vneoossc_rtl_video_link")]
            if dual_clock:
                executable.append(f"--phase-units={phase}")
            if clock_slip:
                executable.append("--slip")
            if diagnostic_dir is not None:
                executable.append("--diagnostic")
            print(f"VIDEO_CLOCK_PHASE_TEST phase={phase} clock_slip={clock_slip}",
                  flush=True)
            if diagnostic_dir is None:
                subprocess.run(executable,check=True,timeout=90)
            else:
                report=diagnostic_dir/f"phase_{phase:03d}.log"
                try:
                    proc=subprocess.run(executable,stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT,text=True,
                                        check=False,timeout=90)
                except subprocess.TimeoutExpired as exc:
                    raw=exc.stdout or b""
                    text=raw.decode("utf-8",errors="replace") if isinstance(raw,bytes) else raw
                    report.write_text(text+"\n# blocked_timeout_seconds=90\n",encoding="utf-8")
                    raise
                report.write_text(proc.stdout,encoding="utf-8")
                print(f"VIDEO_CLOCK_TRACE phase={phase} returncode={proc.returncode}"
                      f" file={report}",flush=True)
                if proc.returncode:
                    print(proc.stdout[-6000:])
                    raise SystemExit(proc.returncode)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--linebuf",action="store_true",
                   help="Use real stock linebuf.v RTL with TEST-ONLY RAM model")
    p.add_argument("--gradient", action="store_true",
                   help="Coordinate-coded RGB and diversity check; requires --linebuf")
    p.add_argument("--spatial", action="store_true",
                   help="Invertible RGB(x,y) and spatial linebuffer alignment; requires --linebuf")
    p.add_argument("--dual-clock",action="store_true",
                   help="Independent capture/output clocks with quarter-cycle phase")
    p.add_argument("--clock-slip",action="store_true",
                   help="Diagnostic unequal clock periods (requires --dual-clock)")
    p.add_argument("--phase-units",type=int,default=100,
                   help="Output clock offset 1..399 ticks (requires --dual-clock for non-default)")
    p.add_argument("--phase-sweep",action="store_true",
                   help="Run seven independent output phases on one Verilator build")
    p.add_argument("--diagnostic-dir",type=Path,
                   help="New directory for persistent per-phase RGB/sync/RAM traces")
    a=p.parse_args()
    if (a.gradient or a.spatial or a.dual_clock) and not a.linebuf:
        p.error("--gradient/--spatial/--dual-clock requires --linebuf")
    if sum(bool(x) for x in (a.gradient,a.spatial,a.dual_clock))>1:
        p.error("--gradient, --spatial and --dual-clock are mutually exclusive")
    if a.clock_slip and not a.dual_clock:
        p.error("--clock-slip requires --dual-clock")
    if a.diagnostic_dir is not None and not a.dual_clock:
        p.error("--diagnostic-dir requires --dual-clock")
    if a.phase_sweep and not a.dual_clock:
        p.error("--phase-sweep requires --dual-clock")
    if a.phase_units != 100 and not a.dual_clock:
        p.error("--phase-units requires --dual-clock")
    if not 1 <= a.phase_units < 400:
        p.error("--phase-units must be between 1 and 399")
    run(linebuf=a.linebuf, gradient=a.gradient, spatial=a.spatial,
        dual_clock=a.dual_clock, clock_slip=a.clock_slip,
        phase_units=a.phase_units, phase_sweep=a.phase_sweep,
        diagnostic_dir=a.diagnostic_dir)
