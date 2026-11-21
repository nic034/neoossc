# NeoOSSC M9K guardrail lot — 2026-11-21

## Source checkpoint and provenance
At start of this lot the newest visible `main` commit was `a2d102a5b85facd5d8ac8c2f4ebd9f262684eead` (a RetroTINK-related commit in the same repository). Existing OSSC scripts were read directly from `main` before modification: `tools/m9k_oracle_audit.py`, `tools/test_m9k_oracle_audit.py`, and `.github/workflows/capture-native-regression.yml`. No existing emulator was replaced.

## Changes
- Added a negative regression for an unsupported M9K region (`0x16000`).
- Added a negative regression for a candidate with 8191 bytes instead of 8192, despite syntactically valid, independent HTTPS metadata and a matching SHA-256.
- Updated CI's expected M9K negative-test count from 9 to 11. These tests use synthetic fixtures only; no authentic firmware bytes were synthesized or inserted.

## Execution evidence and limitations
No Python unit-test run of the modified repository files was executed in this lot. The host has Python 3.13.5 and g++, but neither `verilator` nor `iverilog` is installed. A `git ls-remote https://github.com/marqs85/ossc.git HEAD` attempt failed with DNS resolution error `Could not resolve host: github.com`. This is not a Verilator run, nor a validation of stock 1.12-aud. GitHub Actions runner admission remains unresolved.

## Roadmap
1. Run `python3 -m unittest discover -s tools -p 'test_m9k_oracle_audit.py' -v` in an actual runner and archive the full output. CI now requires 11 tests.
2. Obtain real GitHub runner allocation and step logs before diagnosing RTL from CI status.
3. Execute the existing Verilator dual-PCLK/linebuffer phase sweep against authentic stock RTL, archive traces, compare RGB/HS/VS/RAM.
4. Recover the missing 8 KiB at `0x12000` and 8 KiB at `0x14000` solely from independently authenticated sources. Do not infer firmware from synthetic fixtures, hashes, or same-named unrelated HEX files.
5. Hardware qualification remains separate and blocked.

`NOT_QUALIFIED` · `FW112_BOOTED=false` · `flash_permission=false`.
