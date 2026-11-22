"""Run stock OSSC 1.22 Ibex and video RTL together under one Verilator scheduler."""

import argparse
from collections import Counter
import csv
import hashlib
from itertools import groupby
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import subprocess
import sys
import tempfile
from time import monotonic

from run_ibex_boot_probe import ROOT, read_fileset
from compare_board import decode_active_word, read_reference_line
from scart_mire import BARS, HEIGHT, PIXEL_PS, WIDTH, source_raster
from scart_mire import INJECTION_RGB

HERE = Path(__file__).resolve().parent
SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
sys.path.insert(0, str(HERE.parent / "video_integrated_rtl"))
from run_stock122 import prepare_rtl_inputs, verified_rtl

SC_BLOB = "fdaa776dc60b63ecbf6037f15627334dc7ff7866"
OSD_BLOB = "6058777bf664c41593c0741d2be2cea48a27a299"
FONT_BLOB = "1dda32417f486969f8a89bdd266104df76d6377d"
RESULT_FIELDS = ("reset_fetch", "cpu_cycles", "video_register_writes", "frontend_status_reads",
                 "line_buffer_writes", "active_parallel_pixels", "parallel_rgb_hash",
                 "frontend_status", "frontend_status2", "hv_in", "hv_out", "hv_out2",
                 "sys_ctrl", "last_output_pclk_period_ps", "last_tvp_dataclk_period_ps",
                 "tvp_samples_per_line", "av1_parallel_pixels", "av1_parallel_nonzero_pixels",
                 "wall_elapsed_us")


def verilator_command():
    msys2 = os.environ.get("NEOOSSC_MSYS2_ROOT")
    if os.name == "nt" and msys2:
        root = Path(msys2)
        perl = root / "usr/bin/perl.exe"
        verilator = root / "ucrt64/bin/verilator"
        if not perl.is_file() or not verilator.is_file():
            raise FileNotFoundError(f"Perl or UCRT64 Verilator is missing under {root}")
        return [str(perl), verilator.as_posix()]
    configured = os.environ.get("VERILATOR", "verilator")
    return [configured] if Path(configured).is_file() else shlex.split(configured)


def verified_blob(path, expected):
    data = path.read_bytes()
    if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != expected:
        raise ValueError(f"Unexpected stock source {path.name}")
    return data


def prepare_font(source, destination):
    records = verified_blob(source, FONT_BLOB).splitlines()
    glyphs = []
    for address, line in enumerate(records[:-1]):
        data = bytes.fromhex(line[1:].decode("ascii"))
        if (line[:1] != b":" or len(data) != 13 or data[0] != 8 or data[3] != 0
                or int.from_bytes(data[1:3], "big") != address or sum(data) % 256):
            raise ValueError("Invalid word-addressed OSSC OSD font")
        glyphs.append(data[4:-1].hex())
    if len(glyphs) != 256 or records[-1].upper() != b":00000001FF":
        raise ValueError("Unexpected OSSC OSD font length")
    destination.write_text("\n".join(glyphs) + "\n", encoding="ascii")


def peripheral_access(bus, cycle, address, byte_enable, operation, value):
    if not 1 <= byte_enable <= 15 or operation not in ("R", "W"):
        raise ValueError("Invalid Avalon transfer")
    offset = (byte_enable & -byte_enable).bit_length() - 1
    size = byte_enable.bit_count()
    if size not in (1, 2, 4) or offset % size or byte_enable != ((1 << size) - 1) << offset:
        raise ValueError(f"Unsupported Avalon byte enables 0x{byte_enable:x} at 0x{address:08x}")
    bus.timer.ticks = cycle
    mask = (1 << (8 * size)) - 1
    if operation == "W":
        bus.write(address + offset, size, (value >> (8 * offset)) & mask)
        return 0
    return (bus.read(address + offset, size) & mask) << (8 * offset)


def it6613_clock_registers(bus):
    registers = bus.chips["IT6613"].registers
    ctrl = registers.get((0, 0x59))
    avi = registers.get((1, 0x5c))
    code = None
    if ctrl is not None:
        code = (ctrl >> 6) & 3 if ctrl & 0x10 else None if avi is None else avi & 0xf
    return {"clock_control": ctrl, "avi_data_byte_5": avi,
            "pixel_repetition": {0: 1, 1: 2, 3: 4}.get(code)}


def stable_window(directory, totals):
    if not totals:
        return None
    with (directory / "video_avalon.csv").open(newline="") as stream:
        writes = (int(row["time_ps"]) for row in csv.DictReader(stream)
                  if row["operation"] == "write" and 0x2200c <= int(row["address"], 16) < 0x2203c)
        start = max(writes, default=0) + 2 * WIDTH * HEIGHT * PIXEL_PS
    stop = (totals["cpu_cycles"] - 1) * 37037
    return [start, stop] if start < stop else None


def simulate(executable, flash_file, raster_file, bus, directory, cycles, mode, live):
    # SOG status belongs to the post-ADC test stimulus, not to an analog
    # reconstruction of the TVP7002. AV1 uses SOG2 in the stock driver.
    bus.chips["TVP7002"].registers[0, 0x14] = 0x02 if mode == "av1" else 0
    # TI SLES206C Table 11, Video Bandwidth Control reset value.
    tvp_regs = bus.chips["TVP7002"].registers
    tvp_regs[0, 0x3f] = 0
    transactions = Counter()
    result = None
    fault = None
    with (directory / "simulation.log").open("w", encoding="utf-8") as log:
        execution = "batch" if live is None else "live" if live.pace else "unpaced"
        font = executable.parents[1] / "osd_font.mem"
        process = subprocess.Popen([str(executable), str(flash_file), str(directory), str(cycles), mode,
                                    str(raster_file), execution, f"+neoossc_osd_font={font.as_posix()}"],
                                   text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                   creationflags=SUBPROCESS_FLAGS)
        try:
            for line in process.stdout:
                marker, *args = line.split()
                if marker == "RESULT":
                    result = dict(zip(RESULT_FIELDS, map(int, args), strict=True))
                    log.write(line)
                elif marker == "LIVE" and live is not None:
                    cycle, remote_ready = map(int, args)
                    command = live.poll(bus, cycle, remote_ready, log)
                    color = INJECTION_RGB[live.signal_color] if live.signal_color is not None else 0
                    process.stdin.write(f"{command} {color}\n")
                    process.stdin.flush()
                elif marker == "FRAME" and live is not None:
                    width, height, overlay_pixels = map(int, args)
                    live.frame((directory / "preview.ppm").read_bytes(), width, height, overlay_pixels)
                    process.stdin.write("0\n")
                    process.stdin.flush()
                elif marker == "MMIO":
                    if live is not None:
                        live.exchange()
                    cycle, address, mask = map(int, args[:3])
                    operation, value = args[3], int(args[4])
                    try:
                        reply = peripheral_access(bus, cycle, address, mask, operation, value)
                    except (ValueError, RuntimeError) as exc:
                        fault = f"CPU cycle {cycle}, Avalon {operation} 0x{address:08x}: {exc}"
                        log.write(fault + "\n")
                        process.stdin.close()
                        break
                    transactions[f"{operation} 0x{address:08x}"] += 1
                    divider = (tvp_regs.get((0, 1), 0) << 4) | (tvp_regs.get((0, 2), 0) >> 4)
                    process.stdin.write(f"{reply} {divider if divider >= 128 else 0}\n")
                    process.stdin.flush()
                else:
                    raise ValueError(f"Unexpected simulator output: {line.strip()}")
        finally:
            process.stdout.close()
            process.stdin.close()
            status = process.wait(timeout=10)
    return result, status, fault, dict(sorted(transactions.items()))


def make_objects(output):
    return set(re.findall(rb"update target '([^'\r\n]+\.o)'", output))


def compile_model(command, obj, log, jobs, progress):
    deadline = monotonic() + 240
    make = ["make", "-C", obj.as_posix(), "-f", "Vossc122_cosim.mk"]
    # Keep GNU Make's trace format stable across host locales.
    env = {**os.environ, "LC_ALL": "C"}
    with log.open("w", encoding="utf-8") as compile_log:
        def record(args):
            compile_log.write((subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)) + "\n")
            compile_log.flush()

        progress(2, "Génération du modèle C++ par Verilator")
        record(command)
        subprocess.run(command, check=True, stdout=compile_log, stderr=subprocess.STDOUT,
                       timeout=240, creationflags=SUBPROCESS_FLAGS)

        progress(3, "Inventaire des objets C++ à compiler")
        plan = subprocess.run([*make, "--dry-run", "--trace"], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, env=env, timeout=max(0, deadline - monotonic()),
                              creationflags=SUBPROCESS_FLAGS)
        objects = make_objects(plan.stdout) if plan.returncode == 0 else set()
        build = [*make, "-j", jobs, "--trace", "--output-sync=target"]
        record(build)
        trace_start = compile_log.tell()
        finished = set()
        progress(3, f"Compilation C++ (0/{len(objects)} objets)" if objects else "Compilation C++",
                 0 if objects else None)

        with (log.open("rb") as trace,
              subprocess.Popen(build, stdout=compile_log, stderr=subprocess.STDOUT, env=env,
                               creationflags=SUBPROCESS_FLAGS) as process):
            trace.seek(trace_start)
            try:
                while True:
                    status = process.poll()
                    if status:
                        raise subprocess.CalledProcessError(status, build)
                    position = trace.tell()
                    output = trace.read()
                    # Read only complete lines while Make is still writing the log.
                    if status is None:
                        output = output[:output.rfind(b"\n") + 1]
                        trace.seek(position + len(output))
                    new = {name for name in (make_objects(output) & objects) - finished
                           if (obj / os.fsdecode(name)).is_file()}
                    if new:
                        finished.update(new)
                        count, total = len(finished), len(objects)
                        if count < total:
                            progress(3, f"Compilation C++ ({count}/{total} objets)", count * 100 // total)
                        else:
                            progress(3, f"Compilation C++ ({count}/{total} objets)", 100)
                            progress(4, "Archivage et édition des liens")
                    if status is not None:
                        break
                    try:
                        process.wait(timeout=min(0.15, max(0, deadline - monotonic())))
                    except subprocess.TimeoutExpired:
                        if monotonic() >= deadline:
                            raise subprocess.TimeoutExpired(build, 240) from None
            finally:
                if process.poll() is None:
                    process.kill()


def build_model(upstream, build, log, *, progress=None):
    if progress is not None:
        progress(1, "Vérification et préparation des sources RTL")
    rtl = verified_rtl(upstream)
    qsys, cpu_inputs = read_fileset(upstream)
    config = upstream / "ip/sc_config/sc_config_top.sv"
    osd_source = upstream / "ip/osd_generator/osd_generator_top.sv"
    osd = build / osd_source.name
    verified_blob(config, SC_BLOB)
    osd_code = verified_blob(osd_source, OSD_BLOB)
    declaration = b"output [31:0] avalon_s_readdata,"
    if osd_code.count(declaration) != 1:
        raise ValueError("Unexpected OSSC OSD Avalon declaration")
    # Quartus accepts an implicit wire assigned in always @(*). Verilator needs a variable.
    osd.write_bytes(osd_code.replace(declaration, b"output reg [31:0] avalon_s_readdata,"))
    prepare_font(osd_source.parent / "bin/char_rom.hex", build / "osd_font.mem")
    command = verilator_command()
    jobs = str(min(4, os.cpu_count() or 1))
    cflags = "-O3 -march=native -DVL_TIME_CONTEXT"
    # GCC UCRT64 16 can emit an unresolved std::string constructor in C++20.
    # The RTL model uses neither C++20 features nor Verilator's timing coroutines.
    build_flags = (["-CFLAGS", f"{cflags} -std=gnu++17 -fno-lto"] if os.name == "nt"
                   else ["-CFLAGS", f"{cflags} -flto=auto", "-LDFLAGS", "-flto=auto"])
    command.extend(["--cc", "--exe", "-O3", "+define+GENERIC_RAM",
                    "--language", "1800-2017", "+1800-2017ext+v",
                    "--top-module", "ossc122_cosim", "--Mdir", (build / "obj").as_posix(),
                    "-j", jobs, "-Wno-fatal",
                    *build_flags,
                    "-I" + (qsys / "rtl_extra").as_posix(), "-I" + rtl.as_posix(),
                    *(Path(path).as_posix() for path in cpu_inputs),
                    *(Path(path).as_posix() for path in prepare_rtl_inputs(rtl, build)), config.as_posix(),
                    osd.as_posix(), (HERE / "osd_memory.sv").as_posix(),
                    (HERE.parent / "video_rtl/lpm_mult_model.sv").as_posix(),
                    (HERE.parent / "video_integrated_rtl/altsyncram_linebuf_behavior.sv").as_posix(),
                    (HERE / "hdl_util_hdmi/tmds_channel.sv").as_posix(), (HERE / "ossc122_cosim.sv").as_posix(),
                    (HERE / "ossc122_cosim.cpp").as_posix()])
    obj = build / "obj"
    if progress is None:
        command.append("--build")
        with log.open("w", encoding="utf-8") as compile_log:
            compile_log.write((subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)) + "\n")
            compile_log.flush()
            subprocess.run(command, check=True, stdout=compile_log, stderr=subprocess.STDOUT, timeout=240,
                           creationflags=SUBPROCESS_FLAGS)
    else:
        compile_model(command, obj, log, jobs, progress)
    binary = obj / ("Vossc122_cosim.exe" if os.name == "nt" else "Vossc122_cosim")
    if not binary.is_file():
        raise FileNotFoundError(f"Verilator build produced no simulator at {binary}")
    return binary


def run_scenario(executable, firmware, directory, cycles, mode, vs_offset, live=None):
    bench = runpy.run_path(str(ROOT / "tools/neoossc_riscv_bench.pyw"))
    cpu = bench["load_ossc122_cpu"](firmware)
    if cpu.image_info.get("simulation_only"):
        raise ValueError("Ce BIN de simulation NeoOSSC se lance avec le moteur rapide.")
    raster, _ = source_raster(vs_offset)
    with tempfile.TemporaryDirectory(prefix="input-", dir=directory.parent) as temp:
        flash = Path(temp) / "factory_flash.bin"
        flash.write_bytes(cpu.bus.flash)
        raster_file = Path(temp) / "source_rgbs.bin"
        raster_file.write_bytes(raster)
        result, status, fault, transactions = simulate(executable, flash, raster_file,
                                                       cpu.bus, directory, cycles, mode, live)
    totals = result or {}
    booted = cpu.bus.boot_screen_seen
    setup_done = bool(totals.get("hv_out", 0) and totals.get("hv_out2", 0))
    av1_locked = bool(totals.get("sys_ctrl", 0) & 2 and totals.get("frontend_status", 0) & 0x1000
                      and totals.get("line_buffer_writes", 0) and totals.get("frontend_status_reads", 0)
                      and totals.get("av1_parallel_nonzero_pixels", 0))
    no_sync = (mode == "no-sync" and not totals.get("sys_ctrl", 0) & 2
               and not totals.get("line_buffer_writes", 0) and "NO SYNC" in cpu.bus.lcd.lines()[1])
    symbols = read_reference_line(directory / "tmds_reference_line.csv")
    rgb = (sum(decode_active_word(word) << (8*i) for i, word in enumerate(lanes))
           for lanes in symbols.values())
    runs = [(color, sum(1 for _ in run)) for color, run in groupby(rgb)]
    bands = [color for color, width in runs if width >= 8]
    # Leading or trailing black can extend into the overscan region.
    ordered_bars = tuple(bands[-len(BARS):]) == BARS
    expected_width = (totals.get("hv_out", 0) >> 12) & 4095
    passed = status == 0 and fault is None and booted and setup_done and (
        live is not None or mode == "pattern" or
        av1_locked and len(symbols) == expected_width and ordered_bars or no_sync
    )
    wall_us = totals.get("wall_elapsed_us", 0)
    ratio = totals["cpu_cycles"] * 37037 / (wall_us * 1_000_000) if wall_us else None
    report = {
        "mode": mode, "firmware_sha256": cpu.image_info["app_sha256"], "firmware_boot_lcd_seen": booted,
        "asset_sha256": cpu.image_info["sha256"], "tvp_vsync_offset_source_pixels": vs_offset,
        "source_raster_sha256": hashlib.sha256(raster).hexdigest() if mode != "no-sync" else None,
        "lcd": cpu.bus.lcd.lines(), "simulator_exit": status, "fault": fault, "totals": totals,
        "peripheral_transactions": transactions, "av1_digital_lock": av1_locked,
        "av1_no_sync": no_sync, "stable_window_ps": stable_window(directory, totals),
        "it6613_register_model": it6613_clock_registers(cpu.bus),
        "tmds_reference_active_symbols_per_lane": len(symbols),
        "tmds_reference_rgb_runs": [[f"#{color:06X}", width] for color, width in runs],
        "tmds_reference_eight_color_bars_in_order": ordered_bars,
        "interactive": live is not None, "simulated_seconds_per_wall_second": ratio,
        "preview_frames": live.frames if live is not None else 0,
        "preview_frames_with_osd": live.overlay_frames if live is not None else 0,
        "model_scope": "RTL Ibex + video; digital TVP pins; nominal clocks; parallel output before OSD/IT6613",
        "board_validated": False, "pass": passed,
    }
    (directory / "cosim.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def run(upstream, firmware, directory, cycles, mode, vs_offset, live=None):
    directory.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="neoossc-cosim-122-") as temp:
        executable = build_model(upstream, Path(temp), directory / "build.log")
        report = run_scenario(executable, firmware, directory, cycles, mode, vs_offset, live)
    if sys.stdout is not None:
        print(json.dumps({k: v for k, v in report.items() if k != "peripheral_transactions"}, indent=2), flush=True)
    return 0 if report["pass"] else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path, help="Exact OSSC v1.22 checkout with nested Ibex submodules")
    parser.add_argument("firmware", type=Path, help="Official v1.22-aud BIN or JIC")
    parser.add_argument("directory", type=Path, help="New directory for logs and traces")
    parser.add_argument("--cycles", type=int, help="Cycle budget. Default 34000000 in batch, unlimited live")
    parser.add_argument("--mode", choices=("pattern", "av1", "no-sync"), default="av1")
    parser.add_argument("--live", action="store_true", help="Interact with the stock guest menu in a Tk window")
    parser.add_argument("--vs-offset", type=int, choices=range(WIDTH), default=1,
                        metavar="PIXELS", help="VS offset relative to HS at the synthetic TVP pins")
    args = parser.parse_args()
    if args.cycles is not None and not 100_000 <= args.cycles <= 100_000_000:
        parser.error("--cycles must be between 100000 and 100000000")
    paths = args.upstream.resolve(), args.firmware.resolve(), args.directory.resolve()
    if args.live:
        from live_menu import launch

        raise SystemExit(launch(run, *paths, args.cycles or 0, args.mode, args.vs_offset))
    raise SystemExit(run(*paths, args.cycles or 34_000_000, args.mode, args.vs_offset))
