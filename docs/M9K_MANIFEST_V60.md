# NeoOSSC v0.60 — manifest validation and independent-source status

Base main `3d06cbfe61b68110c2592a9f67ea63ab9ac46644`.

## Published changes
- `tools/m9k_oracle_audit.py`: reject non-object manifests, non-object candidate records, and 64-character strings that are not hexadecimal SHA-256 digests.
- `tools/test_m9k_oracle_audit.py`: add two regression cases; suite now has seven test methods.
- `.github/workflows/capture-native-regression.yml`: update expected test count from 5 to 7, preventing stale CI assertions.

## Actual test evidence
Local Python 3.13.5, **manually transcribed equivalent audit implementation and independent seven-case synthetic test harness**, not a hash-verified checkout: `Ran 7 tests in 0.006s — OK`. This exercises empty manifest, invalid shape, invalid region, duplicate region, nonhex digest, malformed/non-independent URLs, and the distinction between review eligibility and authentication. It does **not** prove the exact GitHub suite passes. Exact GitHub checkout failed DNS (`Could not resolve host: github.com`). `g++` present; `verilator` not on PATH. No RTL was executed.

## Upstream checks
- GitHub connector fetched `marqs85/ossc` README at `v1.12`, confirming the official RISC-V/PULPino/Qsys build instructions.
- A direct GitHub connector request using ref `v1.12-aud` returned **404 / No commit found for the ref**. Treat `1.12-aud` as a possible firmware build label, **not** as a confirmed upstream Git tag. Do not silently substitute source tags as proof of binary identity.
- `software/sys_controller/mem_init/sys_onchip_memory2_0.hex` was referenced by official build documentation but could not be fetched at the `v1.12` ref.
- No authenticated 0x12000/0x14000 CPU bank bytes were retrieved or generated.

## Blockers and next steps
1. GitHub Actions issue #2 remains open. Read check-run annotations and confirm a runner has nonempty steps; no root cause established.
2. Run the exact seven Python tests and C++ capture regression on a hash-verified checkout.
3. Obtain real Verilator execution of stock 1.12 RTL with independent CAP/OUT clocks, linebuffer and seven phase offsets, preserving waveforms and failures.
4. Recover CPU memory only through independently authenticated artifacts or reproducible official builds, with bytewise comparisons.
5. Qualify TVP7002, IT6613, PULPino boot and Bitfunx 1.8 hardware before flash.

**Native synthetic local: PASS (equivalent transcription, not exact checkout). RTL simulation: NOT EXECUTED. Hardware: NOT QUALIFIED.**
**NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false.**
