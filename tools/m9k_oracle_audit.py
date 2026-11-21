#!/usr/bin/env python3
"""Read-only inventory of independently sourced CPU memory candidates.

This tool never reconstructs, patches, pads or exports firmware bytes.
A hash match alone is not proof that a candidate is OSSC 1.12 CPU memory.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

REGIONS = {"0x12000": 8192, "0x14000": 8192}


def audit(manifest):
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be an object")
    entries = manifest.get("candidates", [])
    if not isinstance(entries, list):
        raise ValueError("candidates must be an array")
    out = []
    seen_regions = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("candidate must be an object")
        region = entry.get("region")
        if region not in REGIONS:
            raise ValueError("unknown CPU M9K region")
        if region in seen_regions:
            raise ValueError("duplicate CPU M9K region")
        seen_regions.add(region)
        raw_path = entry.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("candidate path must be a nonempty string")
        path = Path(raw_path)
        if path.is_symlink() or not path.is_file():
            raise ValueError("candidate path must be a regular non-symlink file")
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        expected = entry.get("sha256", "")
        expected_valid = isinstance(expected, str) and re.fullmatch(r"[0-9a-fA-F]{64}", expected) is not None
        source = entry.get("source_url", "")
        independent = entry.get("independent_oracle_url", "")
        def trusted_reference(value):
            if not isinstance(value, str):
                return False
            try:
                parsed = urlsplit(value)
                return (parsed.scheme == "https" and bool(parsed.hostname)
                        and parsed.username is None and parsed.password is None)
            except ValueError:
                return False
        # Fail closed: no inference from file name, size or a single source.
        eligible = (len(data) == REGIONS[region] and expected_valid
                    and digest == expected.lower() and trusted_reference(source)
                    and trusted_reference(independent)
                    and urlsplit(source).hostname != urlsplit(independent).hostname)
        out.append({"region": region, "path": str(path), "bytes": len(data),
                    "sha256": digest, "eligible_for_manual_review": eligible,
                    "authenticated": False})
    return {"status": "NOT_QUALIFIED", "FW112_BOOTED": False,
            "flash_permission": False, "candidates": out}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    args = p.parse_args()
    result = audit(json.loads(args.manifest.read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
