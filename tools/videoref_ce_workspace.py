#!/usr/bin/env python3
"""Rebuild the user-supplied VIDEOREF CE 1.9.6 export and audit a newer CE RBF.

This is static analysis. It never executes the target firmware or copies its
large extracted files into the source repository.
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile


ARCHIVE_SHA256 = "98bb3f9fdd71b48b13a2b33999e27d70d41e332bc0ff45259e353e796adcebc0"
BT_SHA256 = "bc9580c9b123013537fded3f5f36ad55969d69ad275e8998529097cce673cf3f"
RBF_SHA256 = "6cbfc2814343f9b8fbc7ba3b0a308dff37b366313f54f081c4af076c52b8925a"
RTL_SHA256 = "62aef2f84b43a2acb8211f1446a8fef6efc31d27e1ed274ddce515a7a5b7837a"
MEMBERS = ("ce.bt", "ce_netlist.hpp", "ce_netlist.cpp", "ce_trace.cpp", "ce_rtl.v", "ce_rtl_unmodelled.json")
SITE_RE = re.compile(r"([A-Z]*LAB)_(\d{3})_(\d{3})")
ENDPOINT_RE = re.compile(r"^((?:M|)LAB\.\d{3}\.\d{3}):")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(*args, cwd=None):
    return subprocess.run([str(x) for x in args], cwd=cwd, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=True).stdout.strip()


def extract_ce(archive, target):
    if sha256(archive) != ARCHIVE_SHA256:
        raise ValueError("CE source archive SHA-256 differs from the analyzed upload")
    target.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive) as source:
        for name in MEMBERS:
            with source.open(f"videoref_ce_cpp/{name}") as incoming, (target / name).open("wb") as out:
                shutil.copyfileobj(incoming, out)
    if sha256(target / "ce.bt") != BT_SHA256:
        raise ValueError("CE 1.9.6 textual netlist hash mismatch")
    if sha256(target / "ce_rtl.v") != RTL_SHA256:
        raise ValueError("CE 1.9.6 partial RTL hash mismatch")


def parse_selected(bt, sites):
    settings, routes = {}, set()
    with bt.open(encoding="utf-8") as source:
        for line in source:
            if line.startswith("s "):
                owner_field, value = line[2:].split(" ", 1)
                owner, field = owner_field.split(":", 1)
                if owner in sites:
                    settings[(owner, field)] = value.split(" ; ", 1)[0].strip()
            elif line.startswith("r "):
                src, dst = line[2:].split(" ", 1)
                dst = dst.split(" ; ", 1)[0].strip()
                src_site, dst_site = ENDPOINT_RE.match(src), ENDPOINT_RE.match(dst)
                if ((src_site and src_site.group(1) in sites)
                        or (dst_site and dst_site.group(1) in sites)):
                    routes.add((src, dst))
    return settings, routes


def compare_slice(old_bt, new_bt, bench_archive):
    with ZipFile(bench_archive) as source:
        data = source.read("results/routes.json")
    inventory = json.loads(data)
    sites = {f"{kind}.{x}.{y}" for kind, x, y in SITE_RE.findall(data.decode("utf-8"))}
    if inventory.get("rtl_sha256") != RTL_SHA256:
        raise ValueError("Sync/phase slice belongs to a different CE export")
    old_settings, old_routes = parse_selected(old_bt, sites)
    new_settings, new_routes = parse_selected(new_bt, sites)
    return {
        "slice_site_count": len(sites),
        "old_settings": len(old_settings), "new_settings": len(new_settings),
        "common_setting_keys": len(old_settings.keys() & new_settings.keys()),
        "equal_settings_at_same_site": sum(new_settings.get(key) == value for key, value in old_settings.items()),
        "old_routes_touching_sites": len(old_routes), "new_routes_touching_sites": len(new_routes),
        "equal_route_pairs_at_same_site": len(old_routes & new_routes),
        "interpretation": "Physical-site overlap only; it does not identify equivalent logic after refitting.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path, help="User-supplied videoref_ce_cpp_source.zip")
    parser.add_argument("--mistral", required=True, type=Path, help="Pinned mistral-cv binary")
    parser.add_argument("--workdir", required=True, type=Path, help="Scratch directory, preferably on a roomy filesystem")
    parser.add_argument("--newer-rbf", type=Path, help="Optional newer CE RBF for a structural comparison")
    parser.add_argument("--bench-archive", type=Path, help="Optional phase/sync slice archive, requires --newer-rbf")
    args = parser.parse_args()
    if bool(args.newer_rbf) != bool(args.bench_archive):
        parser.error("--newer-rbf and --bench-archive must be supplied together")
    for path in (args.archive, args.mistral, args.newer_rbf, args.bench_archive):
        if path is not None and not path.is_file():
            parser.error(f"file missing: {path}")
    compiler = shutil.which("g++")
    if not compiler:
        parser.error("g++ with C++17 support is required")
    work = args.workdir.resolve()
    work.mkdir(parents=True, exist_ok=True)
    source = work / "ce196_source"
    extract_ce(args.archive, source)
    trace = work / "ce_trace"
    run(compiler, "-std=c++17", "-O0", source / "ce_netlist.cpp", source / "ce_trace.cpp", "-o", trace)
    summary = run(trace, "summary")
    emitted_bt = work / "ce196.cpp-rebuilt.bt"
    run(trace, "emit-bt", emitted_bt)
    if sha256(emitted_bt) != BT_SHA256:
        raise ValueError("C++ to textual netlist is not byte-exact")
    rebuilt = work / "ce196.rebuilt.rbf"
    run(args.mistral, "comp", emitted_bt, rebuilt)
    if sha256(rebuilt) != RBF_SHA256:
        raise ValueError("Mistral CE 1.9.6 round-trip is not byte-exact")
    report = {"ce196_archive_sha256": ARCHIVE_SHA256, "ce196_bt_sha256": BT_SHA256,
              "ce196_rbf_sha256": RBF_SHA256, "ce196_cpp_summary": summary,
              "ce196_roundtrip_byte_exact": True, "target_execution": False}
    if args.newer_rbf:
        newer_bt = work / "newer-ce.bt"
        run(args.mistral, "decomp", "5CEFA5F23C8", args.newer_rbf, newer_bt)
        newer_rebuilt = work / "newer-ce.rebuilt.rbf"
        run(args.mistral, "comp", newer_bt, newer_rebuilt)
        newer_cycle = work / "newer-ce.cycle.rbf"
        run(args.mistral, "cycle", "5CEFA5F23C8", args.newer_rbf, newer_cycle)
        report["newer"] = {"input_sha256": sha256(args.newer_rbf),
                           "input_bytes": args.newer_rbf.stat().st_size,
                           "decompiled_bt_sha256": sha256(newer_bt),
                           "roundtrip_sha256": sha256(newer_rebuilt),
                           "roundtrip_bytes": newer_rebuilt.stat().st_size,
                           "roundtrip_byte_exact": sha256(args.newer_rbf) == sha256(newer_rebuilt),
                           "direct_cycle_sha256": sha256(newer_cycle),
                           "direct_cycle_byte_exact": sha256(args.newer_rbf) == sha256(newer_cycle),
                           "slice_comparison": compare_slice(source / "ce.bt", newer_bt, args.bench_archive)}
    output = work / "report.json"
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(output)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
