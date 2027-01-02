#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare packed modules against the unoptimized encoder, using an offline Git baseline."""
import ctypes as C
from pathlib import Path
import random
from statistics import median
import subprocess
import tempfile
from time import process_time_ns

ROOT = Path(__file__).resolve().parents[2]
BASELINE = "0638676af3a3a90c0378d434bdc80703977434d6"
CODE = "software/sys_controller/src/qrcodegen.c"
INC = ROOT / "software/sys_controller/inc"


def encoder(source):
    lib = source.with_suffix(".so")
    subprocess.run(["cc", "-std=c11", "-Os", "-DNDEBUG", "-shared", "-fPIC",
                    "-I", str(INC), str(source), "-o", str(lib)], check=True)
    fn = C.CDLL(str(lib)).qrcodegen_encodeText
    fn.argtypes = [C.c_char_p, C.c_void_p, C.c_void_p, C.c_int, C.c_int,
                   C.c_int, C.c_int, C.c_bool]
    fn.restype = C.c_bool
    scratch, qr = C.create_string_buffer(3918), C.create_string_buffer(3918)

    def encode(text, version=5, mask=-1, ecc=1):
        assert fn(text, scratch, qr, ecc, version, version, mask, False)
        return qr[:1 + ((4 * version + 17) ** 2 + 7) // 8]
    return encode


def compare():
    rng = random.Random(0x1AE9)
    payloads = [b"N3-" + bytes(rng.choices(b"ABCDEFGHIJKLMNOPQRSTUVWXYZ234567", k=119))
                for _ in range(1024)]
    with tempfile.TemporaryDirectory() as work:
        ref, now = Path(work) / "old.c", Path(work) / "new.c"
        ref.write_bytes(subprocess.check_output(["git", "show", f"{BASELINE}:{CODE}"], cwd=ROOT))
        now.write_bytes((ROOT / CODE).read_bytes())
        old, new = encoder(ref), encoder(now)
        count = 0
        for version in range(1, 41):
            for mask in range(-1, 8):
                for ecc in range(4):
                    case = (b"N3-QR", version, mask, ecc)
                    assert old(*case) == new(*case), case
                    count += 1
        for data in payloads:
            assert old(data) == new(data), data
        print(f"PASS {count} version/mask/ECC vectors and {len(payloads)} N3 symbols")
        timings = {old: [], new: []}
        for i in range(7):
            for fn in ((old, new) if i % 2 else (new, old)):
                start = process_time_ns()
                for token in payloads[:256]:
                    fn(token)
                timings[fn].append((process_time_ns() - start) / 256000)
        before, after = [median(timings[fn]) for fn in (old, new)]
        print(f"Host CPU (cc -Os), median of 7 x 256 symbols, us/code: "
              f"{before:.1f} -> {after:.1f} ({100 * (after / before - 1):+.1f}%)")


if __name__ == "__main__":
    compare()
