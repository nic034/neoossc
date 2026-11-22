# Runner evidence guard and firmware-target separation — 2026-11-22

## Repository baseline
Started from `8528bf0bb5d2480aaada7eed34013760211240a4`. The three preceding commits introduced a **separate OSSC 1.22-aud** Ibex/RTL co-simulation and Windows launcher. This must not be conflated with the original **1.12-aud** CPU M9K reconstruction objective or Bitfunx 1.8 hardware qualification. Existing 1.22 evidence is recorded in `validation/v122/` and `docs/ROADMAP_BANC_OSSC_18_FW122.md`; this lot does not independently rerun those HDL tests.

## Executed native test
Added `tools/ci_runner_evidence.py` and `tools/test_ci_runner_evidence.py`. Executed an identical local copy with Python 3.13.5:

```
python -m unittest -v
Ran 4 tests in 0.000s
OK
```

Cases cover empty steps on failed jobs, queued jobs with null steps, successful jobs whose steps do not establish RTL execution, and malformed payloads. The classifier intentionally always reports `rtl_executed=false` and `NOT_QUALIFIED`; a separate trace/provenance verifier is required to assert real HDL execution.

## Tool and runner limits
Direct `git ls-remote https://github.com/nic034/neoossc.git HEAD` failed with `Could not resolve host: github.com`. The GitHub connector was used for repository reads and commits. Neither `verilator` nor `iverilog` is installed locally. No new RTL simulation or hardware capture was run.

## Next gates
1. Diagnose GitHub runner admission from job/check annotations and organization/repository settings, without asserting an unproven root cause.
2. On an HDL-capable runner, reproduce `tests/ossc122/run_cosim.py` and the existing 1.12 dual-PCLK/linebuffer harness with tool versions and full traces.
3. Compare authentic 1.12-aud CPU M9K banks at `0x12000` and `0x14000` only against independent authenticated sources. No inferred or padded bytes.
4. Keep v1.22 functional co-simulation evidence separate from v1.12 boot claims and from physical Bitfunx qualification.

**NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false.**
