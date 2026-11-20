# NeoOSSC v0.56 — M9K provenance hardening and runner integration

Date: 2026-11-20. Base main: 86d8ebfbd73414e628cc95887d28456f1c0fe58d.

## Changes published
- `tools/m9k_oracle_audit.py`: duplicate region rejection; HTTPS-only URL metadata; credentials forbidden; require different URL hostnames. Candidate bytes remain read-only. Both 8192-byte regions remain unfilled.
- `tools/test_m9k_oracle_audit.py`: four unittest cases, including zero-filled **synthetic test fixtures** which must never be confused with authentic CPU memory.
- `.github/workflows/capture-native-regression.yml`: runs these tests and preserves output alongside native capture test evidence.

## Evidence boundary
- GitHub connector confirmed commits and file writes.
- **The four new unittest cases have not been executed in this lot.**
- **No Verilator run was executed**; two PCLK/linebuffer behavior remains unproven.
- **No physical Bitfunx 1.8 test was executed**.
- No M9K bytes were recovered or invented.

## Upstream verification
- Official OSSC v1.12 README documents RISC-V/Picolibc, `make generate_hex`, and generated `sys_onchip_memory2_0.hex`.
- A GitHub read at the v1.12 tag returned 404 for the generated HEX. A third-party synchronized mirror confirms historical references and that generated memory artifacts are gitignored in newer sources, **not** the actual CPU bytes.
- The existence of a file name or build recipe is not an independent 1.12 image oracle.

## Next verified work
1. Get GitHub Actions job allocation working (issue #2); inspect run annotations through GitHub UI or supported API; do not infer a billing cause.
2. Execute exact repository Python and C++ suites and archive version, SHA and logs.
3. Run stock RTL through Verilator with independent CAP/OUT clocks across all seven phase offsets; collect linebuffer spatial oracle output.
4. Reconstruct missing CPU regions only from verified source builds plus independent artifact comparisons; require manual approval and hash provenance.
5. Validate TVP7002, IT6613 and real board before any flash.

NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false.
