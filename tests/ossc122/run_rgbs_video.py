#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test the OSSC 1.8 RGBS video path, with an optional exact v1.22 PAL comparison."""
import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "video_integrated_rtl"))
from run_stock122 import prepare_rtl_inputs, verified_rtl


def check_board_connections():
    # Keep the board-mode bridge consistent with the physical-path RTL.
    board = (ROOT / "rtl/ossc.v").read_text()
    connections = {
        "HS_i": "TVP_HS",
        "VS_i": "TVP_VS_sync2_reg",
        "HSYNC_i": "TVP_HSYNC_sync2_reg",
        "VSYNC_i": "TVP_VSYNC_sync2_reg",
        "hv_out_config2": "{1'b0, hv_out_config2[30:0]}",
    }
    for port, signal in connections.items():
        if not re.search(rf"\.{port}\(\s*{re.escape(signal)}\s*\)", board):
            raise ValueError(f"Board connection {port} differs from the RGBS bridge")
    if not re.search(r"NUM_LINE_BUFFERS\(2\)", board):
        raise ValueError("Board line-buffer count differs from the RGBS bridge")
    if not re.search(r"tvp_vsync_type\s*=\s*1'b0\b", board):
        raise ValueError("Board sync selector differs from the RGBS bridge")


def run_case(out, driver, *, official=None, binary_args=(), frame_reference=False):
    stock = official is not None
    label = "official_pal" if stock else driver.removeprefix("test_")
    verilator = shlex.split(os.environ.get("VERILATOR", "verilator"))
    with tempfile.TemporaryDirectory(prefix=label + "-", dir=out) as folder:
        scratch = Path(folder)
        if stock:
            rtl = verified_rtl(official.resolve())
            sources = prepare_rtl_inputs(rtl, scratch)
            flags = [
                "--language", "1800-2017", "+1800-2017ext+v",
                "+define+NEOOSSC_STOCK122", "-CFLAGS", "-DNEOOSSC_STOCK122",
            ]
        else:
            rtl = ROOT / "rtl"
            sources = [
                rtl / (name + ".v") for name in
                ("tvp7002_frontend", "scanconverter", "linebuf_top", "linebuf", "videogen", "neogeo_pixel")
            ]
            flags = []
        cmd = [
            *verilator, "--cc", "--exe", "--build", "-j", "3", "-Wno-fatal",
            "--top-module", "video_bridge", "-GBOARD_RGBS=1",
            f"-GTEST_FRAME_REFERENCE={int(frame_reference)}", "--Mdir", str(scratch / "obj"),
            f"-I{rtl}", "-CFLAGS", "-O3", *flags, *map(str, sources),
            str(HERE.parent / "video_rtl/lpm_mult_model.sv"),
            str(HERE.parent / "video_integrated_rtl/altsyncram_linebuf_behavior.sv"),
            str(HERE / "hdl_util_hdmi/tmds_channel.sv"),
            str(HERE / "video_bridge.sv"), str(HERE / (driver + ".cpp")),
        ]
        with (out / f"{label}-build.log").open("w") as log:
            log.write(shlex.join(cmd) + "\n")
            log.flush()
            subprocess.run(cmd, check=True, stdout=log, stderr=subprocess.STDOUT, timeout=240)
        binary = scratch / "obj" / ("Vvideo_bridge.exe" if os.name == "nt" else "Vvideo_bridge")
        result = subprocess.run([binary, *binary_args], text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=400)
        (out / f"{label}.log").write_text(result.stdout)
        print(result.stdout, end="", flush=True)
        result.check_returncode()
        return result.stdout


def pal_frames(log):
    return [line for line in log.splitlines() if line.startswith("AES->PAL PAL-288p input_lines")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for build and test logs")
    parser.add_argument("--official", type=Path, help="OSSC source at tag v1.22")
    parser.add_argument("--genlock", action="store_true", help="Test the opt-in frame phase correction")
    args = parser.parse_args()
    check_board_connections()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    if args.genlock:
        run_case(args.output, "test_genlock", frame_reference=True)
    else:
        run_case(args.output, "test_aes_video")
    candidate = run_case(args.output, "test_pal_video", binary_args=("--genlock",) if args.genlock else ())
    if args.official:
        stock = run_case(args.output, "test_pal_video", official=args.official)
        if not pal_frames(stock) or pal_frames(stock) != pal_frames(candidate):
            raise AssertionError("Expected the PAL 288p records to match official OSSC v1.22")
        print("PASS PAL 288p records match official v1.22", flush=True)


if __name__ == "__main__":
    main()
