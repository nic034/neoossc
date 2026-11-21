#!/usr/bin/env python3
"""Read-only verifier for OSSC upstream bin2hex 4 output (Intel HEX word addressing)."""
import argparse
import hashlib
from pathlib import Path

def decode(text):
    result = bytearray()
    expected_word = 0
    eof = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.startswith(':'):
            raise ValueError(f'line {lineno}: missing colon')
        try:
            rec = bytes.fromhex(line[1:])
        except ValueError as exc:
            raise ValueError(f'line {lineno}: invalid hex') from exc
        if len(rec) < 5 or len(rec) != rec[0] + 5 or sum(rec) % 256:
            raise ValueError(f'line {lineno}: bad length/checksum')
        count, hi, lo, kind = rec[:4]
        address = (hi << 8) | lo
        if eof:
            raise ValueError('records after EOF')
        if kind == 1:
            if rec != bytes.fromhex('00000001ff'):
                raise ValueError('malformed EOF')
            eof = True
            continue
        if kind != 0 or count != 4 or expected_word >= 65536 or address != expected_word:
            raise ValueError(f'line {lineno}: unexpected record type/word address')
        result.extend(rec[4:8][::-1])
        expected_word += 1
    if not eof:
        raise ValueError('missing EOF')
    if not result:
        raise ValueError('empty firmware image')
    return bytes(result)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('hex_file', type=Path)
    ap.add_argument('--compare-bin', type=Path)
    args = ap.parse_args()
    data = decode(args.hex_file.read_text(encoding='ascii'))
    print('bytes:', len(data), 'sha256:', hashlib.sha256(data).hexdigest())
    if args.compare_bin:
        reference = args.compare_bin.read_bytes()
        if data != reference:
            raise SystemExit('FAIL: decoded HEX differs from reference BIN')
        print('PASS: byte-for-byte BIN roundtrip')
    print('NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false')

if __name__ == '__main__':
    main()
