#!/usr/bin/env python3
"""Exercise the firmware's timing transition guard and diagnostic capture."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory(prefix="neoossc-ip-guard-") as temp:
    executable = Path(temp) / "test_sync_transition"
    compiler = [
        "cc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-O2",
        "-I", str(ROOT / "software/sys_controller/inc"),
    ]
    subprocess.run(compiler + [
        str(ROOT / "tests/sync_transition/test_sync_transition.c"),
        "-o", str(executable),
    ], check=True)
    subprocess.run([str(executable)], check=True)

    source = (ROOT / "software/sys_controller/av_controller.c").read_text()
    start = source.index("status_t get_status(")
    brace = source.index("{", start)
    depth, end = 1, brace + 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    actual_get_status = source[start:end]
    fixture = (ROOT / "tests/sync_transition/test_get_status.c").read_text()
    assert fixture.count("/* INSERT_PRODUCTION_GET_STATUS */") == 1
    integration = Path(temp) / "test_get_status.c"
    integration.write_text(fixture.replace("/* INSERT_PRODUCTION_GET_STATUS */", actual_get_status))
    integration_bin = Path(temp) / "test_get_status"
    subprocess.run(compiler + ["-Wno-unused-parameter", str(integration), "-o", str(integration_bin)], check=True)
    subprocess.run([str(integration_bin)], check=True)

    diag = Path(temp) / "test_sync_diagnostic"
    firmware = ROOT / "software/sys_controller/src"
    subprocess.run(compiler + [
        str(ROOT / "tests/sync_transition/test_sync_diagnostic.c"),
        str(firmware / "sync_diagnostic.c"),
        str(firmware / "qrcodegen.c"),
        "-o", str(diag),
    ], check=True)
    subprocess.run([str(diag)], check=True)

    menu = (firmware / "menu.c").read_text()
    start = menu.index("static void show_diag_result(void)\n{")
    production = menu[start:menu.index("\n}", start) + 2]
    fixture = (ROOT / "tests/sync_transition/test_qr_menu.c").read_text()
    src = Path(temp) / "qr_menu.c"
    src.write_text(fixture.replace("/* PRODUCTION */", production))
    exe = Path(temp) / "test_qr_menu"
    subprocess.run(compiler + ["-I", str(ROOT / "ip/osd_generator/inc"), str(src),
                               str(firmware / "sync_diagnostic.c"), str(firmware / "qrcodegen.c"),
                               "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
    print("PASS failed QR creation stays on status, retry starts at LCD page 1")
