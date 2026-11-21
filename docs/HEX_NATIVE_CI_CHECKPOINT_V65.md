# NeoOSSC checkpoint — 2026-11-21: HEX native regression and CI

## Source verification
- Current `main` was inspected before edits; the latest observed commit was `536a6559bfb1a17212ace4d87c9006340b8e18af`.
- Existing `tools/verify_ossc_hex.py` and `tools/test_verify_ossc_hex.py` were reused, not rewritten.
- Existing `.github/workflows/capture-native-regression.yml` was inspected; it ran native C++ capture and M9K negative tests, but did not run the OSSC HEX verifier.
- The upstream v1.12 `software/sys_controller/Makefile` and `tools/bin2hex.c` were already checked and pinned in `docs/UPSTREAM_HEX_RECIPE_V64.md`.

## Changes
- Commit `c4e7326b4cea54fdd24e0e03ba913bd2e222ea02` adds `tools/verify_ossc_hex.py` and `tools/test_verify_ossc_hex.py` to the workflow path filter and adds an explicit test step with retained `hex_synthetic_tests.txt` evidence. The job now requires `Ran 7 tests` and `OK` before passing this step.

## Actually executed
- **Native synthetic Python**: seven tests run locally against an exact manually reconstructed copy of the GitHub decoder/test sources; `Ran 7 tests in 0.000s`, `OK`. This is not a GitHub Actions execution, and is not an authentic firmware test.
- **Verilator RTL**: NOT RUN. `command -v verilator` returned no executable.
- **GitHub Actions**: workflow committed, no job execution or logs confirmed during this checkpoint. Existing issue #2 still describes pre-runner failures (`runner_id=0`, `steps=[]`).
- **Physical hardware**: NOT TESTED.
- **16 KiB CPU M9K**: no bytes reconstructed; authentic JIC/oracle requirement unchanged.

## Next work
1. Observe the new workflow run; if no runner is allocated, inspect GitHub UI admission annotations rather than misdiagnose RTL failures.
2. Obtain Verilator in a working runner; execute both PCLK domains, linebuffer, and all seven phases, retaining actual RGB/HS/VS/DE/RAM first-difference traces.
3. Build a candidate `sys_onchip_memory2_0.hex` only from a real ELF, compare all three known M9K regions before considering the missing 0x12000/0x14000 windows. Do not fill unknown bytes.

**NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false.**
