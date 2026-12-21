#!/usr/bin/env python3
"""Read-only inventory of VIDEOREF update archives around Wide Tolerance releases.

This does not decode encrypted/compressed code or assign FPGA logic functions.
Run with the official 1.0.6, 1.0.8, 1.0.9, 1.9.9.5, 1.9.9.6 and 1.99.30
ZIPs as positional arguments. No firmware data is written to the repository.
"""
import argparse
import collections
import hashlib
import json
import math
import re
import zipfile
import zlib
from pathlib import Path

MAX_MEMBER = 16 * 1024 * 1024
TERMS = re.compile(rb"(?i)wide|tolerance|slow[ _-]?lock|sync|neo[ _-]?geo|field")
PUBLISHED_SHA256 = {
    "videoref_106.zip": "101f04d990ed526e213dbdcc4e69219213db1033513afee79062b58da8721c25",
    "videoref_108.zip": "2b0acf9ffef00cacca9d20ee4563302cac7a983f3612a9edfe0e899d9ec71b50",
    "videoref_109.zip": "b0f43eec664228ae38ee33244414fa821225244ca949f76779d6a953a7f537b7",
    "videoref_1995.zip": "e9e96ead6384a0c3a687a9f06a800ec334649e9b0c2f5750c1e0408f8c164d4c",
    "videoref_1996.zip": "02c8ed818ce793b6fa6eb7165fc22bb4b41fb7e5018944d3c78dc01df2f3e5fc",
    "videoref_199300.zip": "27598f08fdaba9cd871aa45b2a1b9fbfb8ff1d86a010e2cb0801b79f9be0be60",
}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def entropy(data):
    counts = collections.Counter(data)
    return round(-sum((n / len(data)) * math.log2(n / len(data))
                      for n in counts.values()), 6) if data else 0


def valid_zlib_streams(data):
    matches = []
    for offset in range(len(data) - 2):
        cmf, flg = data[offset:offset + 2]
        if cmf != 0x78 or (cmf * 256 + flg) % 31:
            continue
        try:
            stream = zlib.decompressobj()
            output = stream.decompress(data[offset:], MAX_MEMBER)
            if stream.eof:
                matches.append({"offset": offset, "bytes": len(output)})
        except zlib.error:
            pass
    return matches


def archive_report(path):
    raw = path.read_bytes()
    digest = sha256(raw)
    expected = PUBLISHED_SHA256.get(path.name)
    report = {"archive": path.name, "sha256": digest,
              "published_sha256_match": digest == expected if expected else None,
              "members": []}
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            if info.file_size > MAX_MEMBER:
                raise ValueError(f"oversized member: {info.filename}")
            data = archive.read(info)
            member = {"name": info.filename, "bytes": len(data),
                      "sha256": sha256(data)}
            if info.filename == "videorefup.bin":
                payload = data[0x100:]
                terms = [m.group().decode("ascii") for m in TERMS.finditer(payload)]
                member.update({
                    "header": data[:17].decode("ascii", errors="replace"),
                    "version": data[0x40:0x50].split(b"\0")[0].decode("ascii", errors="replace"),
                    "payload_start": 256,
                    "payload_entropy_bits_per_byte": entropy(payload),
                    "literal_term_hits": terms[:20],
                    "literal_term_hit_count": len(terms),
                    "elf_offset": payload.find(b"\x7fELF"),
                    "complete_zlib_streams": valid_zlib_streams(payload),
                })
            elif info.filename.lower().endswith(".rbf"):
                member["literal_term_hits"] = [m.group().decode("ascii")
                                               for m in TERMS.finditer(data)][:20]
            report["members"].append(member)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = {"scope": "read-only container and literal-byte inventory",
              "archives": [archive_report(p) for p in args.archives]}
    result = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(result)
    else:
        print(result, end="")


if __name__ == "__main__":
    main()
