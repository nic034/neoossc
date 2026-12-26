#!/usr/bin/env python3
"""Check the byte-wide update CRC peripheral against known zlib vectors."""

import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
VERILATOR = os.environ.get("VERILATOR") or shutil.which("verilator")
if not VERILATOR:
    raise SystemExit("Verilator is required (or set VERILATOR).")

with tempfile.TemporaryDirectory(prefix="neo-crc-") as temp:
    build = Path(temp)
    subprocess.run(
        [*shlex.split(VERILATOR), "--binary", "--timing", "-Wno-fatal", "-CFLAGS", "-std=c++20",
         "--top-module", "crcbyte_tb", "--Mdir", str(build),
         str(ROOT / "tests/hw_crc32/test_crc_byte.sv"),
         str(ROOT / "ip/hw_crc32_qsys/CRC_Component.v")],
        check=True, stdout=subprocess.DEVNULL,
    )
    subprocess.run([str(build / "Vcrcbyte_tb")], check=True)
