"""Reconstruct *proved* EP4CE15 CPU RAM banks and inspect unmapped M9K lanes.

Read-only/offline; no Quartus, JTAG, write operation or external package needed.
Source: nic034/neoossc v0.19 calibration, actual JIC decoded configuration.

A logical CPU 8 KiB block holds 2048 32-bit words. Each logical bit plane
originates in one of 56 physical M9K banks and one of its four data bits.
Only exact oracles and unique assignments can produce an additional block.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import lzma
import math
from pathlib import Path
import struct

EXPECTED_REGION_SHA256 = "94270639adb8715d4a89f2df362947020ac6943b7cd0725c0a6bd592b7522d25"
WORDS_PER_BANK = 2048
LANES_PER_BANK = 4
NUMBER_BANKS = 56
CALIBRATED_BITS = NUMBER_BANKS * WORDS_PER_BANK * LANES_PER_BANK
BLOCK_SIZE = 8192
KNOWN = (
    (0x10000, "candidate_000.bin", "98f2e737742e46831fd9db5254612a984b49a9e8b447ce18376c334b5b770005", "candidate_results.json"),
    (0x16000, "mode_table_block.bin", "748865a589427a7620dc13ac1fe2443d2b9381664d0caf43f43c67ea38583bcd", "mode_table_block_map.json"),
    (0x18000, "menu_data_block.bin", "f0cd7997714001d624cadf38a49c29bd87482bb244721434c05a2fcbc7388208", "menu_data_block_map.json"),
)
TARGET_ADDRESS = 0x14966
TARGET_BLOCK_START = 0x14000


class EvidenceError(ValueError):
    """Evidence missing, corrupt, ambiguous or inconsistent."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_blob(path: Path, limit: int) -> bytes:
    """Bounded decompression; refuse concatenated streams and trailing garbage."""
    path = Path(path)
    if path.suffix != ".xz":
        data = path.read_bytes()
        if len(data) > limit:
            raise EvidenceError(f"Input exceeds limit {limit}: {path}")
        return data
    compressed = path.read_bytes()
    decoder = lzma.LZMADecompressor()
    try:
        data = decoder.decompress(compressed, max_length=limit + 1)
    except lzma.LZMAError as exc:
        raise EvidenceError(f"Invalid compressed file {path}: {exc}") from exc
    if len(data) > limit or not decoder.eof or decoder.unused_data:
        raise EvidenceError(f"Bound, stream end or trailing data invalid: {path}")
    return data


def get_calibration(mapping_dir: Path, region_file: Path) -> tuple[bytes, bytes, bytes, dict]:
    report = json.loads((mapping_dir / "report.json").read_text(encoding="utf-8"))
    required = dict(full_mapping=True, device="EP4CE15E22C8", mode="SP_4x2048",
                    logical_bits=CALIBRATED_BITS, missing_bits=0, ambiguous_bits=0,
                    held_out_patterns=16, region_bytes=501330)
    for k, expected in required.items():
        if report.get(k) != expected:
            raise EvidenceError(f"Calibration evidence {k}: {report.get(k)!r} != {expected!r}")

    def sample(base: str, length: int, digest: str) -> bytes:
        plain = mapping_dir / base
        source = plain if plain.is_file() else mapping_dir / (base + ".xz")
        content = load_blob(source, length)
        if len(content) != length or sha256(content) != report.get(digest):
            raise EvidenceError(f"M9K calibration integrity mismatch: {source}")
        return content

    map_bytes = sample("physical_bits.u32le", CALIBRATED_BITS * 4, "mapping_sha256")
    polarity = sample("zero_polarity.bits", CALIBRATED_BITS // 8, "polarity_sha256")
    region = load_blob(region_file, 501330)
    if len(region) != 501330 or sha256(region) != EXPECTED_REGION_SHA256:
        raise EvidenceError("Target FPGA configuration region SHA256/size invalid")
    return map_bytes, polarity, region, report


def decode_banks(map_bytes: bytes, polarity_bytes: bytes, region: bytes,
                 *, bank_count=NUMBER_BANKS, words=WORDS_PER_BANK) -> list[bytes]:
    """Physical-CRAM index + XOR polarity -> 56 banks x 2048 4-bit words.

    Returns raw unpacked logical nibbles, not CPU code. Independent of numpy.
    """
    count = bank_count * words * LANES_PER_BANK
    if len(map_bytes) != count * 4 or len(polarity_bytes) != (count + 7) // 8:
        raise EvidenceError("Calibrated logical map/polarity length invalid")
    banks = [bytearray(words) for _ in range(bank_count)]
    max_bit = len(region) * 8
    seen = set()
    for i, (physical_index,) in enumerate(struct.iter_unpack("<I", map_bytes)):
        if physical_index >= max_bit:
            raise EvidenceError("Calibration maps outside decoded FPGA region")
        if physical_index in seen:
            raise EvidenceError("Two calibrated data bits share same physical cell")
        seen.add(physical_index)
        bit = ((region[physical_index >> 3] >> (physical_index & 7)) & 1) ^ (
            (polarity_bytes[i >> 3] >> (i & 7)) & 1)
        b = i // (words * LANES_PER_BANK)
        depth = (i // LANES_PER_BANK) % words
        lane = i % LANES_PER_BANK
        banks[b][depth] |= bit << lane
    return [bytes(b) for b in banks]


def mapping_items(raw: dict, bank_count: int) -> list[tuple[int, int]]:
    if len(raw) != 32 or set(raw) != {str(i) for i in range(32)}:
        raise EvidenceError("Bitplane mapping must cover indices 0..31 once")
    out = []
    for i in range(32):
        try:
            bank, lane = raw[str(i)]
        except (TypeError, ValueError) as exc:
            raise EvidenceError("Invalid mapping entry") from exc
        if type(bank) is not int or type(lane) is not int or not (0 <= bank < bank_count) or not (0 <= lane < 4):
            raise EvidenceError("Mapping bank/lane outside geometry")
        out.append((bank, lane))
    if len(set(out)) != 32:
        raise EvidenceError("Duplicate bitplane in logical block")
    return out


def assemble_block(banks: list[bytes], mapping: list[tuple[int, int]]) -> bytes:
    """Assemble physical logical planes into little-endian RV32 words."""
    if len(mapping) != 32:
        raise EvidenceError("Unfinished bitplane mapping")
    words = len(banks[0])
    if not all(len(b) == words for b in banks):
        raise EvidenceError("Uneven bank depths")
    output = bytearray(words * 4)
    for bit, (bank, lane) in enumerate(mapping):
        mask = 1 << (bit & 7)
        dst = bit >> 3
        if not 0 <= bank < len(banks) or not 0 <= lane < 4:
            raise EvidenceError("Bitplane index out of bounds")
        for row, nibble in enumerate(banks[bank]):
            if nibble & (1 << lane):
                output[row * 4 + dst] |= mask
    return bytes(output)


def inspect_known(banks: list[bytes], validation_dir: Path) -> tuple[list[dict], set[tuple[int, int]]]:
    results, occupied = [], set()
    for base, file, expected_sha, map_file in KNOWN:
        if map_file == "candidate_results.json":
            raw = json.loads((validation_dir / map_file).read_text(encoding="utf-8"))
            matches = [c for c in raw if c.get("candidate") == "candidate_000"]
            if len(matches) != 1:
                raise EvidenceError("Missing or duplicated v0.19 candidate_000 mapping")
            desc = matches[0]["mapping"]
        else:
            desc = json.loads((validation_dir / map_file).read_text(encoding="utf-8"))
        mapping = mapping_items(desc, len(banks))
        block = assemble_block(banks, mapping)
        expected = (validation_dir / file).read_bytes()
        if len(expected) != BLOCK_SIZE or sha256(expected) != expected_sha:
            raise EvidenceError("Stored reference block checksum/length invalid: " + file)
        if block != expected:
            raise EvidenceError("Decoded physical M9K contents differ from checkpoint: " + file)
        overlap = occupied.intersection(mapping)
        if overlap:
            raise EvidenceError("Physical bitplane reused by multiple CPU blocks: " + repr(sorted(overlap)))
        occupied.update(mapping)
        results.append(dict(base=f"0x{base:05x}", length=BLOCK_SIZE, file=file,
                            sha256=sha256(block), evidence="PHYSICALLY_DECODED_MATCHES_V19_CHECKPOINT",
                            occupied_banks=sorted(set(bank for bank, _ in mapping))))
    return results, occupied


def unknown_inventory(banks: list[bytes], occupied: set[tuple[int, int]],
                      sites: list[dict] | None = None) -> list[dict]:
    inventory = []
    locations = {int(s['bank']):s['location'] for s in (sites or [])}
    for bank, sequence in enumerate(banks):
        if any((bank, lane) in occupied for lane in range(4)):
            if not all((bank, lane) in occupied for lane in range(4)):
                raise EvidenceError("A partially assigned M9K bank is unexpected: " + str(bank))
            continue
        c = Counter(sequence)
        entropy = -sum((n / len(sequence)) * math.log2(n / len(sequence)) for n in c.values())
        i = (TARGET_ADDRESS - TARGET_BLOCK_START) // 4
        inventory.append(dict(bank=bank, location=locations.get(bank,"site_not_present"),
                              sha256=sha256(sequence), unique_nibbles=len(c),
                              entropy_bits_per_nibble=round(entropy, 6),
                              target_word_index=i,
                              target_context_nibbles=sequence[max(0, i-4):i+5].hex()))
    return inventory


def candidates_from_masked_oracle(banks: list[bytes], occupied: set[tuple[int, int]],
                                  oracle: bytes, mask: bytes,
                                  *, sample_words=WORDS_PER_BANK) -> list[list[tuple[int, int]]]:
    """Find compatible bitplanes from *independent known bytes* only.

    mask bit=1 means corresponding bit is independently attested. Unknown bits
    MUST be mask=0. Return all matches for each logical bit without guessing.
    If any logical plane has >1 match, image is not reconstructed.
    """
    if len(oracle) != sample_words * 4 or len(mask) != len(oracle):
        raise EvidenceError("Oracle and bit mask must each have one word per M9K depth")
    unused = [(bank, lane) for bank in range(len(banks)) for lane in range(4)
              if (bank, lane) not in occupied]
    result = []
    for bit in range(32):
        bitmask = 1 << (bit & 7)
        byte_offset = bit >> 3
        known_rows = [row for row in range(sample_words)
                      if mask[4*row+byte_offset] & bitmask]
        # Require a substantial independently attested window before claiming
        # that any individual plane has been identified. Low-sample matching
        # could accidentally produce a unique but incorrect mapping.
        if len(known_rows) < 64:
            result.append([])
            continue
        expect = [(oracle[4*row+byte_offset] & bitmask) != 0 for row in known_rows]
        compatible = []
        for bank, lane in unused:
            if all(bool(banks[bank][row] & (1 << lane)) == val for row, val in zip(known_rows, expect)):
                compatible.append((bank, lane))
        result.append(compatible)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2],
                        help="Git checkout with validation/m9k_v19 and validation/jic_v18")
    parser.add_argument("--output", type=Path, required=True, help="Result JSON (not an FPGA bitstream)")
    parser.add_argument("--oracle", type=Path, help="Optional independent 8192-byte candidate image")
    parser.add_argument("--oracle-mask", type=Path, help="8192-byte bit mask: ones are PROVEN, zeros unknown")
    args = parser.parse_args(argv)
    validation = args.repo / "validation" / "m9k_v19"
    calibration = validation / "calibration"
    rbase = args.repo / "validation" / "jic_v18" / "extracted"
    region = rbase / "partial_configuration_crc_region.bin.xz"
    if not region.is_file():
        region = rbase / "partial_configuration_crc_region.bin"
    map_bytes, polarity, raw_region, cal_report = get_calibration(calibration, region)
    banks = decode_banks(map_bytes, polarity, raw_region)
    proof, used = inspect_known(banks, validation)
    inventory = unknown_inventory(banks, used, cal_report.get("sites"))
    result = dict(schema="NEOOSSC_EP4CE15_M9K_V21", target=f"0x{TARGET_ADDRESS:x}",
                  target_block="0x14000..0x15fff", target_word=(TARGET_ADDRESS-TARGET_BLOCK_START)//4,
                  source_region_sha256=sha256(raw_region), mapping_sha256=sha256(map_bytes),
                  polarity_sha256=sha256(polarity), verified_blocks=proof,
                  bank_total=len(banks), used_bank_count=len(used)//4,
                  unmapped_bank_count=len(inventory), unmapped_banks=inventory,
                  firmware_booted=False, reconstructed_missing_block=False,
                  provenance="STOCK_1_12_JIC_PARTIAL_CONFIG_CHECKED",
                  flash_permission=False, qualification="NOT_QUALIFIED")
    if (args.oracle is None) != (args.oracle_mask is None):
        raise EvidenceError("Provide both --oracle and --oracle-mask, never one alone")
    if args.oracle is not None:
        oracle, mask = args.oracle.read_bytes(), args.oracle_mask.read_bytes()
        matches = candidates_from_masked_oracle(banks, used, oracle, mask)
        signature = [len(v) for v in matches]
        unique = all(len(v)==1 for v in matches) and len(set(v[0] for v in matches)) == 32
        result["oracle"] = dict(image_sha256=sha256(oracle),mask_sha256=sha256(mask),
                                known_bit_count=sum(x.bit_count() for x in mask),
                                matches_per_plane=signature,
                                unambiguous_all_32=unique,
                                mapping={str(i):list(options[0]) for i,options in enumerate(matches)} if unique else None,
                                ambiguity_preserved=not unique)
        if unique:
            mapping = [options[0] for options in matches]
            reconstructed = assemble_block(banks, mapping)
            # Check every attested bit rather than blindly trusting a match.
            if any((a ^ b) & m for a,b,m in zip(reconstructed,oracle,mask)):
                raise EvidenceError("Independent oracle bits disagree with candidate")
            result["reconstructed_missing_block"] = True
            result["new_block_sha256"] = sha256(reconstructed)
            result["new_block_provenance"] = "M9K_DECODED_WITH_OPERATOR_PROVIDED_ORACLE_NOT_OFFICIALLY_ATTESTED"
            image_path = args.output.with_name(args.output.stem + "." + sha256(reconstructed)[:16] + ".block.bin")
            image_path.parent.mkdir(parents=True,exist_ok=True)
            image_path.write_bytes(reconstructed)
            result["new_block_file"] = str(image_path)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k not in ("unmapped_banks","verified_blocks")},indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())