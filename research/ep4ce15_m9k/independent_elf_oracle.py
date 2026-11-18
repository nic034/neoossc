"""Independent ELF32 RV32E oracle candidate, pinned against the v0.19 M9K controls.

Use only a separately sourced official v1.12 build artifact. Exact matching
to *two* known physical blocks can corroborate build identity, but cannot by
itself establish publisher provenance. Fail closed; never patch guest RAM.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct

try:
    from . import solve_missing as m9k
except ImportError:
    import solve_missing as m9k

RAM_START = 0x10000
RAM_END = 0x1A400
RAM_SIZE = RAM_END - RAM_START
TARGETS = (0x12000, 0x14000)
EM_RISCV = 243


def read_elf32_loads(data: bytes) -> tuple[bytes, bytes, list[dict]]:
    """Read file-backed PT_LOAD bytes; BSS is unknown, not a zero-bit oracle."""
    if len(data) > 8 * 1024 * 1024 or len(data) < 52:
        raise m9k.EvidenceError("ELF size invalid")
    if data[:4] != b"\x7fELF" or data[4:6] != b"\x01\x01":
        raise m9k.EvidenceError("Require 32-bit little-endian ELF")
    if struct.unpack_from("<H", data, 18)[0] != EM_RISCV:
        raise m9k.EvidenceError("Not an ELF32 RISC-V CPU image")
    phoff = struct.unpack_from("<I", data, 28)[0]
    entsize, count = struct.unpack_from("<HH", data, 42)
    if entsize < 32 or not 1 <= count <= 64 or phoff + entsize * count > len(data):
        raise m9k.EvidenceError("Invalid ELF program headers")
    ram = bytearray(RAM_SIZE)
    mask = bytearray(RAM_SIZE)
    segments = []
    for i in range(count):
        typ, offset, vaddr, paddr, filesz, memsz, flags, align = struct.unpack_from(
            "<IIIIIIII", data, phoff + i * entsize)
        if typ != 1 or not filesz:
            continue
        if filesz > memsz or offset + filesz > len(data):
            raise m9k.EvidenceError("Malformed ELF PT_LOAD segment")
        addr = paddr if RAM_START <= paddr < RAM_END else vaddr
        # Ignore flash/IO segments entirely outside CPU RAM.
        if addr + filesz <= RAM_START or addr >= RAM_END:
            continue
        if addr < RAM_START or addr + filesz > RAM_END:
            raise m9k.EvidenceError("ELF segment crosses verified RAM boundary")
        base = addr - RAM_START
        for n, val in enumerate(data[offset:offset + filesz]):
            at = base + n
            if mask[at] and ram[at] != val:
                raise m9k.EvidenceError("Conflicting overlapping ELF loads")
            ram[at], mask[at] = val, 0xff
        segments.append({"physical_start":f"0x{addr:05x}",
                         "file_backed_bytes":filesz, "flags":flags})
    if not segments:
        raise m9k.EvidenceError("ELF contains no file-backed target RAM")
    return bytes(ram), bytes(mask), segments


def read_stock_ossc_word_hex(data: bytes) -> tuple[bytes, bytes, list[dict]]:
    """Decode the EXACT official OSSC v1.12 bin2hex.c (width 4) output.

    marqs85/ossc @ 429b0f7: Makefile uses objcopy -O binary
    --change-addresses -0x10000 --gap-fill 0, then tools/bin2hex 4.
    Its :04AAAA00XXXXXXXXCC Intel-HEX rows use WORD addresses; the four
    emitted data bytes are reverse order of the original little-endian
    RV32 program word. A normal Intel HEX byte-address loader is WRONG.
    This is strict, file-backed only, and not a publisher attestation.
    """
    if not data or len(data) > 320_000 or bytes((0,)) in data:
        raise m9k.EvidenceError("OSSC width-4 HEX input invalid or oversized")
    try:
        lines = data.decode("ascii").splitlines()
    except UnicodeDecodeError as exc:
        raise m9k.EvidenceError("OSSC HEX must contain only ASCII text") from exc
    if not 2 <= len(lines) <= RAM_SIZE//4 + 1:
        raise m9k.EvidenceError("Unexpected OSSC word HEX record count")
    ram = bytearray(RAM_SIZE)
    mask = bytearray(RAM_SIZE)
    expected = 0
    for position, line in enumerate(lines):
        if line == ":00000001FF":
            if position != len(lines)-1 or expected == 0:
                raise m9k.EvidenceError("Early/duplicate/missing HEX EOF")
            return bytes(ram), bytes(mask), [
                {"source": "OSSC_ORIGINAL_TOOLS_BIN2HEX_WIDTH4",
                 "origin": "0x10000", "file_backed_bytes": expected * 4,
                 "word_addressed": True, "wire_data_reversed": True}]
        if not (len(line) == 19 and line[0] == ":"):
            raise m9k.EvidenceError("Not an official width-4 Intel HEX record")
        try:
            row = bytes.fromhex(line[1:])
        except ValueError as exc:
            raise m9k.EvidenceError("Malformed Intel HEX field") from exc
        if (len(row) != 9 or row[0] != 4 or row[3] != 0 or
                sum(row) & 0xff):
            raise m9k.EvidenceError("Word HEX byte count/type/checksum invalid")
        address = (row[1] << 8) | row[2]  # word address, NOT byte address
        if address != expected or address * 4 + 4 > RAM_SIZE:
            raise m9k.EvidenceError("Noncontiguous/overflow OSSC word HEX")
        offset = address * 4
        ram[offset:offset+4] = row[4:8][::-1]  # official bin2hex reverses each word
        mask[offset:offset+4] = bytes((255,)) * 4
        expected += 1
    raise m9k.EvidenceError("Missing official Intel HEX EOF record")


def compare_known(ram: bytes, mask: bytes, reference: dict[int, bytes],
                  *, min_each=1024, min_total=4096) -> dict:
    """A build can be accepted as an oracle candidate only with 2 distant anchors."""
    if len(ram) != RAM_SIZE or len(mask) != RAM_SIZE:
        raise m9k.EvidenceError("RAM projection geometry mismatch")
    matched = []
    total = 0
    for base, expected in sorted(reference.items()):
        if base not in (0x10000, 0x16000, 0x18000) or len(expected) != 8192:
            raise m9k.EvidenceError("Invalid known M9K control")
        off = base - RAM_START
        known = sum(b == 0xff for b in mask[off:off+8192])
        if any(mask[off+j] and ram[off+j] != expected[j] for j in range(8192)):
            raise m9k.EvidenceError("ELF differs from physical M9K at 0x%x" % base)
        matched.append({"block":f"0x{base:05x}", "matching_file_bytes":known})
        if known >= min_each:
            total += known
    strong = [v for v in matched if v["matching_file_bytes"] >= min_each]
    if len(strong) < 2 or total < min_total:
        raise m9k.EvidenceError("No two independent RAM anchors with sufficient exact matches")
    return {"corroborated_known_blocks": strong,
            "matched_known_bytes": total,
            "same_build_proven": False,
            "publisher_origin_proven": False,
            "classification": "CANDIDATE_ELF_CORROBORATED_NOT_OFFICIALLY_ATTESTED"}


def analyze(elf: bytes, reference: dict[int, bytes]) -> tuple[dict, dict[int, tuple[bytes, bytes]]]:
    ram, mask, segments = read_elf32_loads(elf)
    anchors = compare_known(ram, mask, reference)
    evidence = {base: (ram[base-RAM_START:base-RAM_START+8192],
                       mask[base-RAM_START:base-RAM_START+8192]) for base in TARGETS}
    return ({
        "schema":"NEOOSSC_V34_INDEPENDENT_RISCV_ELF_ORACLE",
        "source_elf_sha256":hashlib.sha256(elf).hexdigest(),
        "segments":segments,
        "anchors":anchors,
        "target_coverage":{f"0x{b:05x}":sum(x == 0xff for x in evidence[b][1])
                           for b in TARGETS},
        "oracle_provenance_verified":False,
        "firmware_booted":False,
        "flash_permission":False,
        "qualification":"NOT_QUALIFIED"
    }, evidence)


def analyze_stock_hex(blob: bytes, reference: dict[int, bytes]):
    ram, mask, segments = read_stock_ossc_word_hex(blob)
    anchors = compare_known(ram, mask, reference)
    anchors["classification"] = "STOCK_WORD_HEX_CANDIDATE_NOT_PUBLISHER_ATTESTED"
    evidence = {base: (ram[base-RAM_START:base-RAM_START+8192],
                       mask[base-RAM_START:base-RAM_START+8192]) for base in TARGETS}
    return ({
        "schema": "NEOOSSC_V37_OFFICIAL_BIN2HEX_WIDTH4_CANDIDATE_ORACLE",
        "source_format": "OSSC_STOCK_WORD_ADDRESSED_REVERSE_BYTES_INTEL_HEX",
        "source_hex_sha256": hashlib.sha256(blob).hexdigest(),
        "segments": segments, "anchors": anchors,
        "target_coverage": {f"0x{base:05x}": sum(v == 0xff for v in evidence[base][1])
                            for base in TARGETS},
        "source_build_provenance_verified": False,
        "firmware_booted": False, "flash_permission": False,
        "qualification": "NOT_QUALIFIED"
    }, evidence)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",type=Path,default=Path(__file__).resolve().parents[2])
    sources = p.add_mutually_exclusive_group(required=True)
    sources.add_argument("--elf",type=Path,
                         help="Separately sourced v1.12 RV32E ELF build")
    sources.add_argument("--hex",type=Path,
                         help="Official Makefile generated sys_onchip_memory2_0.hex")
    p.add_argument("--outdir",type=Path,required=True)
    args = p.parse_args(argv)
    v = args.repo / "validation" / "m9k_v19"
    reference = {}
    for address, filename, sha, _ in m9k.KNOWN:
        blob = (v / filename).read_bytes()
        if len(blob) != 8192 or hashlib.sha256(blob).hexdigest() != sha:
            raise m9k.EvidenceError("Corrupted known physical block at 0x%x" % address)
        reference[address] = blob
    if args.elf:
        report, evidence = analyze(args.elf.read_bytes(), reference)
    else:
        report, evidence = analyze_stock_hex(args.hex.read_bytes(), reference)
    args.outdir.mkdir(parents=True,exist_ok=True)
    if any((args.outdir / x).exists() for x in
           ["report.json","oracle_12000.bin","oracle_12000.mask.bin",
            "oracle_14000.bin","oracle_14000.mask.bin"]):
        raise m9k.EvidenceError("Do not overwrite prior oracle evidence")
    for base in TARGETS:
        (args.outdir / f"oracle_{base:05x}.bin").write_bytes(evidence[base][0])
        (args.outdir / f"oracle_{base:05x}.mask.bin").write_bytes(evidence[base][1])
    (args.outdir / "report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
