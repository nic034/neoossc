# GitHub Actions runner diagnostic — 2026-11-21

## Observed evidence

Workflow run: https://github.com/nic034/neoossc/actions/runs/44878740634

A rerun of failed jobs was accepted by the GitHub API (`success=true`). On the subsequent inspection, the six jobs were completed:

| Job | Conclusion |
| --- | --- |
| test | failure |
| m9k-solver (ubuntu-latest) | failure |
| m9k-solver (windows-latest) | cancelled |
| rtl-tvp-digital-smoke | failure |
| spatial-native | failure |
| riscv-windows | failure |

The GitHub API returned `steps=[]` for jobs `test` (136917468686) and `rtl-tvp-digital-smoke` (136917468807). Attempts to fetch their logs returned HTTP 404 with `BlobNotFound`. These observations do **not** establish the root cause of the runner failure and do **not** demonstrate any RTL execution.

## Next diagnostic steps

1. Check repository Actions policy and runner availability, billing/usage limits, and organization restrictions in GitHub settings (requires appropriate admin access).
2. Inspect the workflow run's check annotations and GitHub status page; obtain a nonempty job log or GitHub support diagnostic before attributing failure to RTL or Python code.
3. Once runners execute steps, run existing native tests, then the existing Verilator two-PCLK/linebuffer phase sweep; preserve exact tool versions, commands, return codes, and traces.
4. Keep native synthetic tests, real RTL simulation, and hardware qualification in separate evidence classes.
5. Do not fill unknown CPU M9K addresses 0x12000 and 0x14000 with guessed bytes. Require authentic independent oracles.

## Qualification gates

`NOT_QUALIFIED` / `FW112_BOOTED=false` / `flash_permission=false`.

No new native test, Verilator simulation, or hardware test was executed as part of this diagnostic note.
