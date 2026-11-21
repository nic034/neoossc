# NeoOSSC v0.62 — symlink candidate hardening and verification limits

Starting main: `db9f4ae75741b97e95f0cc6823e98b2b9b00677d`.

## Changes
- `tools/m9k_oracle_audit.py`: reject symlink candidates explicitly before reading bytes; `Path.is_file()` follows symlinks and previously allowed such candidates.
- `tools/test_m9k_oracle_audit.py`: one regression case creates an 8192-byte **synthetic** target and a symlink to it; expects a `ValueError`.
- `.github/workflows/capture-native-regression.yml`: expect **9** M9K unit tests, rather than 8.

## Actual execution
Local Python 3.13.5 isolated reproduction of the symlink path guard: PASS; symlink path was rejected. This was **not** a run of the full checked-out repository or of the 9-test suite. No Git blob provenance has been verified for the locally executed isolated check.

## Existing tools and blockers
- `g++` available locally; `verilator` and `iverilog` absent from PATH at this check.
- GitHub Actions runner admission remains unconfirmed; issue https://github.com/nic034/neoossc/issues/2 remains the blocker. No new runner logs/RTL simulation were obtained.
- Official upstream sources: https://github.com/marqs85/ossc ; historical v1.12 sources and generated CPU memory build must be checked against an independently authenticated image.
- No authentic 8192-byte M9K data recovered for either `0x12000` or `0x14000`. No bytes reconstructed, padded or invented.

## Follow-up
1. Run exact GitHub blobs in a verified checkout, including all 9 Python tests and native C++ capture regression; archive provenance.
2. Obtain a real GitHub Actions runner with executed steps, diagnose annotations, run actual Verilator stock RTL with CAP/OUT dual PCLK and seven phase offsets, then linebuffer CDC witnesses.
3. Locate independent authentic CPU memory references and compare hashes/content without assuming equivalence.
4. Qualify ADC TVP7002, FPGA, IT6613, and Bitfunx OSSC 1.8 hardware before any flashing.

## Qualification
- Native synthetic: isolated Python symlink guard **PASS**; full 9-test suite **NOT EXECUTED**.
- Real RTL: **NOT EXECUTED**.
- Physical hardware: **NOT QUALIFIED**.
- **NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false**.
