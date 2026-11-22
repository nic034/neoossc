#!/usr/bin/env python3
"""Probe the stock OSSC 1.22 post-ADC FPGA frontend with irregular sync."""

import argparse
from hashlib import sha1
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
TVP_FRONTEND_BLOB = "0261ce7f92b6ad32ee2670f6fbc24681ffe61014"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path, help="OSSC v1.22 checkout")
    args = parser.parse_args()
    source = (args.upstream / "rtl/tvp7002_frontend.v").read_bytes()
    if sha1(f"blob {len(source)}\0".encode() + source).hexdigest() != TVP_FRONTEND_BLOB:
        raise ValueError("Expected the OSSC v1.22 tvp7002_frontend.v Git blob")
    with tempfile.TemporaryDirectory(prefix="neoossc-sync-") as folder:
        stage = Path(folder)
        rtl = stage / "tvp7002_frontend.v"
        rtl.write_bytes(source.replace(b"wire [2:0] LC_SAMPLES;", b"reg [2:0] LC_SAMPLES;"))
        obj = stage / "obj"
        verilator = shlex.split(os.environ.get("VERILATOR", "verilator"))
        build = subprocess.run([*verilator, "--cc", "--exe", "--build", "-j", "2", "-Wno-fatal",
                                "--top-module", "tvp7002_frontend", "--Mdir", str(obj),
                                "-CFLAGS", "-std=c++17", str(rtl), str(HERE / "mesure_synchro.cpp")],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
        if build.returncode:
            raise RuntimeError(build.stdout)
        print("stimulus,frames_sampled,interlaced_frames,unlocked_frames,lines:frames", flush=True)
        subprocess.run([str(obj / "Vtvp7002_frontend")], check=True, timeout=60)


if __name__ == "__main__":
    main()
