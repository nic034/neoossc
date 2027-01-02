#!/usr/bin/env python3
"""Exercise the production HDMI transmitter setup with mocked IT6613 calls."""

from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
CONTROLLER = ROOT / "software/sys_controller/av_controller.c"
HERE = Path(__file__).resolve().parent


def function(source: str, signature: str) -> str:
    begin = source.index(signature)
    brace = source.index("{", begin)
    depth = 0
    for pos in range(brace, len(source)):
        if source[pos] == "{":
            depth += 1
        elif source[pos] == "}":
            depth -= 1
            if depth == 0:
                return source[begin:pos + 1]
    raise ValueError(f"Unterminated production function: {signature}")


source = CONTROLLER.read_text(encoding="utf-8")
production = "\n\n".join(
    function(source, signature) for signature in (
        "static bool hdmi_output_bt709(tx_mode_t mode)",
        "unsigned char hdmi_hdr_applied(void)",
        "static void refresh_hdr(tx_mode_t mode)",
        "inline void TX_enable(tx_mode_t mode)",
    )
)
# The firmware exports this inline symbol; the isolated host fixture does not.
production = production.replace("inline void TX_enable", "static inline void TX_enable")
fixture = (HERE / "test_tx_enable.c").read_text(encoding="utf-8")
fixture = fixture.replace("/* INSERT_PRODUCTION_TX */", production)

with tempfile.TemporaryDirectory(prefix="neoossc-hdmi-csc-") as temp:
    source_path = Path(temp) / "tx.c"
    exe = Path(temp) / "tx"
    source_path.write_text(fixture, encoding="utf-8")
    subprocess.run([
        "gcc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
        "-I" + str(ROOT / "software/sys_controller/inc"),
        str(source_path), "-o", str(exe),
    ], check=True)
    subprocess.run([str(exe)], check=True)
