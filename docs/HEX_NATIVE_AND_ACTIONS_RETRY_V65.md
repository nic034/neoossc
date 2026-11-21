# Native HEX regression and GitHub Actions retry — 2026-11-21

## Actual execution
Executed a local copy of `tools/verify_ossc_hex.py` and `tools/test_verify_ossc_hex.py` retrieved from `main` through the authenticated GitHub connector. Command:

```sh
python -m unittest discover -s tools -p 'test_verify_ossc_hex.py' -v
```

Observed **7 tests passed in 0.002 s**, including malformed checksum, duplicate/missing EOF, word-address gap, extended-address record rejection and two-word roundtrip. This was a **synthetic Python test**, not authentic firmware, Verilator, or physical OSSC validation.

## Actions retry
Called GitHub Actions `rerun_failed_workflow_run_jobs` for run `44878740634`: API returned `success=true`. Initial query: all six jobs were **queued**. Follow-up query: five jobs **completed/failure**, one **completed/cancelled**, **all six with zero steps**. No runner-side execution established. Run: https://github.com/nic034/neoossc/actions/runs/44878740634

The container cannot resolve `github.com` through git, and `verilator` and `iverilog` are absent. **No real RTL simulation was executed.**

## Remaining P0 gates
1. Wait for actual runner allocation and inspect job steps/logs; if `runner_id=0` persists, obtain GitHub admission/runner diagnostics (issue #2).
2. Run genuine Verilator RTL simulation for independent input/output PCLK and linebuffer, archive waveforms, first differences RGB/HS/VS/RAM and exact RTL revision.
3. Recover missing `0x12000..0x13fff` and `0x14000..0x15fff` CPU data exclusively from authenticated physical JIC mapping and independent oracle; do not synthesize bytes.
4. Only after authentic CPU boot and physical validation consider hardware qualification.

**NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false.**
