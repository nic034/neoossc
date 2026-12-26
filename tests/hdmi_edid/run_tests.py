#!/usr/bin/env python3
"""Compile the production EDID parser and exercise valid and corrupt blocks."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory(prefix="neoossc-edid-") as temp:
    for kind, flags in (("debug", ["-O0", "-g", "-fsanitize=address,undefined"]),
                        ("release", ["-O2"])):
        exe = Path(temp) / kind
        cmd = ["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", *flags,
               "-I" + str(root / "software/sys_controller/inc"),
               str(root / "software/sys_controller/src/hdmi_edid_summary.c"),
               str(root / "tests/hdmi_edid/test_summary.c"), "-o", str(exe)]
        subprocess.run(cmd, check=True)
        subprocess.run([str(exe)], check=True)
