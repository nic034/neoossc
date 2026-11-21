# OSSC HEX zero-length image guard — 2026-11-21

## Defect and correction
The read-only `tools/verify_ossc_hex.py` decoder accepted the valid Intel HEX EOF record `:00000001FF` alone and returned a zero-byte image. An empty image is not a valid candidate for firmware verification. Decoder now raises `ValueError('empty firmware image')` after EOF validation. No firmware bytes were changed or created.

## Regression
Added `test_empty_eof_only_rejected` to the existing synthetic-only test suite; workflow expected count updated from 8 to 9, and its structural test updated to match.

## Evidence boundaries
The GitHub connector confirmed publication of changes to `main`. The execution host currently cannot resolve `github.com` and lacks both `verilator` and `iverilog`; thus real RTL execution and fresh GitHub Actions runner execution have **not** been established in this lot. Executed a manually reconstructed local copy of the GitHub-fetched decoder and nine regression tests with Python 3.13.5: **Ran 9 tests in 0.118s, OK**. This is a **synthetic native test on a reconstructed copy**, not a GitHub runner execution, authentic firmware oracle, or RTL simulation. The GitHub workflow itself was not run.

## Next
- Resolve GitHub Actions pre-runner admission (issue #2); require actual runner ID, executed steps and logs.
- Run existing Verilator dual-PCLK/linebuffer harness, archive waveforms and first RGB/sync/RAM mismatch.
- Preserve provenance requirements for CPU M9K missing blocks `0x12000` and `0x14000`; no fabricated data.

**NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false.**
