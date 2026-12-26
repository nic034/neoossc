#!/usr/bin/env python3
"""Host checks of production C and menu actions; not an FPGA simulation."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "software/sys_controller"
CC = os.environ.get("CC", "gcc")
INCLUDES = [APP / "inc", APP / "config", APP / "ic_drivers/it6613",
            ROOT / "software/sys_controller_bsp/HAL/inc"]
FLAGS = ["-std=gnu11", "-fshort-enums", "-Wall", "-Wextra", "-Werror",
         "-Wno-unused-function", "-Wno-unused-variable"]
SOURCES = [ROOT / "tests/neogeo_crt/test_presets.c",
           APP / "src/neogeo_presets.c", APP / "src/neogeo_menu.c"]


def run():
    print(subprocess.check_output([CC, "--version"], text=True).splitlines()[0],
          flush=True)
    with tempfile.TemporaryDirectory(prefix="ossc-neogeo-tests-") as tmp:
        for name, opts in [("debug-sanitized", ["-O0", "-g",
                              "-fsanitize=address,undefined", "-fno-pie", "-no-pie"]),
                           ("release", ["-Os"])]:
            output = str(Path(tmp) / name)
            command = [CC, *FLAGS, *opts]
            command += ["-I" + str(p) for p in INCLUDES]
            command += [str(p) for p in SOURCES] + ["-o", output]
            subprocess.run(command, check=True)
            print("BUILD:", name, flush=True)
            env = os.environ.copy()
            # This harness allocates no heap memory. LeakSanitizer cannot run
            # under some managed/ptraced hosts; retain ASan and UBSan checks.
            env["ASAN_OPTIONS"] = "detect_leaks=0"
            env["UBSAN_OPTIONS"] = "halt_on_error=1"
            subprocess.run([output], check=True, env=env)

            header_output = str(Path(tmp) / (name + "-userdata-header"))
            header_command = [CC, *FLAGS, *opts]
            header_command += ["-I" + str(p) for p in INCLUDES]
            header_command += [str(ROOT / "tests/neogeo_crt/test_userdata_header.c"),
                               "-o", header_output]
            subprocess.run(header_command, check=True)
            subprocess.run([header_output], check=True, env=env)

            saver_output = str(Path(tmp) / (name + "-screensaver"))
            saver_command = [CC, *FLAGS, *opts, "-I" + str(APP / "inc"),
                             str(ROOT / "tests/neogeo_crt/test_screensaver.c"),
                             str(APP / "src/neo_screensaver.c"), "-o", saver_output]
            subprocess.run(saver_command, check=True)
            subprocess.run([saver_output], check=True, env=env)

    # Guard the integration contracts, not just the standalone preset helper.
    menu = (APP / "src/menu.c").read_text()
    main_menu = menu.split("MENU(menu_n3_look,", 1)[1].split("// Five levels", 1)[0]
    assert main_menu.count("&menu_neogeo_crt") == 1 and "&menu_n3_look" in main_menu
    assert '#include "neogeo_menu.h"' in menu
    makefile = (APP / "Makefile").read_text()
    for source in ("neogeo_presets", "neogeo_menu"):
        assert f"C_SRCS += src/{source}.c" in makefile
    userdata = (APP / "src/userdata.c").read_text()
    presets = (APP / "src/neogeo_presets.c").read_text()
    fields = set(re.findall(r"config->(\w+)\s*=", presets))
    for field in fields:
        assert re.search(r"UDE_ITEM\(\d+,\s*\d+,\s*tc\." + field + r"\)", userdata)
    print("PASS: root menu, firmware source list and existing profile field mapping")
    print("NOT RUN: full RISC-V link, Quartus synthesis/timing, board and display tests")


if __name__ == "__main__":
    run()
