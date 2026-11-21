"""Run the independent-clock video test against the exact OSSC v1.22 RTL."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
OSSC_COMMIT = "e800f095dee6954a38f652b0bd08e6915eab100a"
STOCK_BLOBS = {
    "tvp7002_frontend.v": "0261ce7f92b6ad32ee2670f6fbc24681ffe61014",
    "scanconverter.v": "73e651568db3e27c800c78ef926df9eebdfaa637",
    "videogen.v": "940661e322eb151fbd6c2c0a590baccc6ea20211",
    "linebuf_top.v": "0c2ff812513744df0552cb2831ec9974bbb9de7e",
    "linebuf.v": "5980eddcabcc29f0e4c48322cf52cd030acfa489",
    "lpm_mult_sl.v": "1c3c5f3dd2097c62fc108ce648b4217ebb839138",
    "lpm_mult_8x5_9.v": "eaf896d5d89df60bbb8ad04a090fda099d750c17",
    "lat_tester_includes.v": "c0a4915149a0b21a28a1a67a9e302b15b88e7bab",
}
PHASES = (1, 50, 100, 199, 200, 300, 399)


def verified_rtl(upstream):
    rtl = upstream / "rtl"
    for name, expected in STOCK_BLOBS.items():
        data = (rtl / name).read_bytes()
        blob_id = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if blob_id != expected:
            raise ValueError(f"{name}: expected OSSC v1.22 Git blob {expected}, got {blob_id}")
    return rtl


def adapt_wrapper():
    text = (HERE / "neoossc_rtl_video_link.sv").read_text(encoding="utf-8")
    changes = {
        "// PINNED OSSC v1.12 (429b0f7)": "// PINNED OSSC v1.22 (e800f09)",
        ".hsync_width(hsync_width), .sync_active(sync_active)":
            ".hsync_width(hsync_width), .sync_active(sync_active),\n"
            "        .lumacode_data(32'd0), .lumacode_addr(), .lumacode_rden()",
        ".xpos_o(sx), .ypos_o(sy), .resync_strobe(),":
            ".xpos_o(sx), .ypos_o(sy), .resync_strobe(),\n"
            "        .x_ctr_shmask(), .y_ctr_shmask(), .shmask_data(12'd0),\n"
            "        .lt_active(1'b0), .lt_mode(2'd0),",
    }
    for anchor, replacement in changes.items():
        if text.count(anchor) != 1:
            raise ValueError(f"Ambiguous v1.12 integration anchor: {anchor}")
        text = text.replace(anchor, replacement)
    return text


def normalize_verilator_net_declarations(source):
    # Verilator 5.032 rejects unpacked wire declaration assignments. Lower
    # the two net expressions to separate, equivalent continuous assigns.
    declaration = r"^(wire \[3:0\] (SL_[LC]_STR)\[\d+:0\]) = ('\{[^\n]+\});$"
    text, count = re.subn(declaration, r"\1;\nassign \2 = \3;", source, flags=re.MULTILINE)
    if count != 2:
        raise ValueError("Expected exactly two stock scanline constant-array declarations")
    return text


def prepare_rtl_inputs(rtl, root):
    substitutions = {
        "scanconverter.v": ("wire bfi_frame;", "reg bfi_frame;"),
        "tvp7002_frontend.v": ("wire [2:0] LC_SAMPLES;", "reg [2:0] LC_SAMPLES;"),
    }
    for name, (old, new) in substitutions.items():
        source = (rtl / name).read_text(encoding="utf-8")
        # Quartus accepts an implicit procedural variable. Verilator
        # requires it to be declared as such. The always blocks stay intact.
        if source.count(old) != 1:
            raise ValueError(f"Ambiguous procedural variable in {name}")
        if name == "scanconverter.v":
            source = normalize_verilator_net_declarations(source)
        (root / name).write_text(source.replace(old, new), encoding="utf-8")
    return [str((root if name in substitutions else rtl) / name)
                  for name in STOCK_BLOBS if name != "lat_tester_includes.v"]


def record_run(command, log, timeout):
    with log.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(shlex.join(command) + "\n")
        stream.flush()
        return subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=timeout).returncode


def run(upstream, log_dir):
    rtl = verified_rtl(upstream.resolve())
    verilator = shlex.split(os.environ.get("VERILATOR", "verilator"))
    if not verilator:
        raise ValueError("VERILATOR command is empty")
    log_dir.mkdir(parents=True, exist_ok=False)
    print("Verified", len(STOCK_BLOBS), "stock v1.22 blobs at", OSSC_COMMIT, flush=True)
    with tempfile.TemporaryDirectory(prefix="neoossc-stock122-") as folder:
        root = Path(folder)
        wrapper = root / "neoossc_rtl_video_link.sv"
        wrapper.write_text(adapt_wrapper(), encoding="utf-8")
        rtl_inputs = prepare_rtl_inputs(rtl, root)
        command = [*verilator, "--cc", "--exe", "--build", "-j", "2", "-Wno-fatal",
                   "--language", "1800-2017", "+1800-2017ext+v",
                   "--top-module", "neoossc_rtl_video_link", "-GUSE_LINEBUF=1", "-GSEPARATE_CLOCKS=1",
                   "--Mdir", str(root / "obj"), "-I" + str(rtl),
                   "-CFLAGS", "-DSL_HYBRIDSTR_MAX=28 -DNEOOSSC_STOCK122",
                   str(wrapper), *rtl_inputs,
                   str(HERE.parent / "video_rtl/lpm_mult_model.sv"),
                   str(HERE / "altsyncram_linebuf_behavior.sv"), str(HERE / "test_linebuf_dualclock.cpp")]
        result = record_run(command, log_dir / "build.log", 240)
        if result:
            print(f"Verilator build failed ({result}); see {log_dir / 'build.log'}", flush=True)
            return result
        status = True
        executable = root / "obj/Vneoossc_rtl_video_link"
        for phase in PHASES:
            log = log_dir / f"phase_{phase:03d}.log"
            result = record_run([str(executable), f"--phase-units={phase}", "--diagnostic"], log, 90)
            status = status and result == 0
            print(f"phase={phase:03d} returncode={result} {log}", flush=True)
    return 0 if status else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path, help="Checkout of marqs85/ossc v1.22")
    parser.add_argument("log_dir", type=Path, help="New directory for compile and phase logs")
    args = parser.parse_args()
    raise SystemExit(run(args.upstream, args.log_dir))
