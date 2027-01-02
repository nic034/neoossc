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


# Compile the actual read loops with an I2C mock. No physical I/O.
def function(source, signature):
    start = source.index(signature)
    return source[start:source.index("\n}", start) + 2]


driver = root / "software/sys_controller/ic_drivers/it6613"
code = (driver / "it6613_drv.c").read_text(encoding="latin1")
menu = (root / "software/sys_controller/src/menu.c").read_text()
registers = "\n".join(line for line in (driver / "it6613_drv.h").read_text(
    encoding="latin1").splitlines()[:170] if line.lstrip().startswith("#define "))
production = "\n".join([
    function(code, "static void\nClearDDCFIFO()"),
    function(code, "static SYS_STATUS\nReadEDID("),
    function(code, "BOOL\nGetEDIDData("),
    function(menu, "static bool read_display_edid("),
])
fixture = (root / "tests/hdmi_edid/test_ddc.c").read_text()
with tempfile.TemporaryDirectory(prefix="neoossc-ddc-") as temp:
    src, exe = Path(temp) / "ddc.c", Path(temp) / "ddc"
    src.write_text(fixture.replace("/* REGISTERS */", registers).replace("/* PRODUCTION */", production))
    subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1",
                    "-fsanitize=address,undefined", "-I" + str(root / "software/sys_controller/inc"),
                    str(src), str(root / "software/sys_controller/src/hdmi_edid_summary.c"),
                    "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
