# CI evidence integrity — 2026-11-22

## Scope and provenance

Base main: `e04d38d9ab580d512c763398212fbc68b2ef8a0d`. Reviewed existing `tools/ci_runner_evidence.py` and README before changing code. The previous classifier accepted malformed statuses and a completed job without a conclusion; those ambiguous inputs are now rejected. This does not change any OSSC RTL, firmware, or CPU memory.

## Executed tests

Executed `python -m unittest -v test_ci_runner_evidence_strict` against a locally reconstructed copy of the proposed classifier and test suite before publishing. **12/12 native Python tests passed**; unittest reported `Ran 12 tests in 0.001s` (test-framework timing, not a hardware speed benchmark). The committed regression test uses the repository import path `tools.ci_runner_evidence`. CI execution of the committed files is not yet established.

## Evidence boundaries

- Native synthetic test: **12/12 PASS locally**, tests only the job-metadata classifier.
- Verilator stock OSSC RTL two-PCLK/linebuffer: **NOT EXECUTED in this lot**. No waveform or RGB/HS/VS/linebuffer measurement.
- Bitfunx Classic 1.8 hardware: **NOT QUALIFIED**. No board measurement.
- M9K CPU unknown regions at 0x12000 and 0x14000: **NOT reconstructed**. No invented data or new oracle.

## Roadmap

1. Investigate GitHub Actions runner allocation and capture actionable job annotations/logs; an empty step list must never be classified as RTL proof.
2. Run existing stock Verilator two-PCLK/linebuffer sweep; archive exact command, simulator version, logs, phase-dependent traces and divergence metrics.
3. Correlate RTL timing against actual Bitfunx 1.8 measurements only when physical capture is available.
4. Authenticate missing M9K regions only against independent sources; do not substitute synthesized bytes.
5. Keep the OSSC 1.12-aud and 1.22-aud evidence streams distinct.

**NOT_QUALIFIED · FW112_BOOTED=false · flash_permission=false**
