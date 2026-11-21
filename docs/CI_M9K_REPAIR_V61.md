# NeoOSSC v0.61 — M9K path validation and native CI repair

Date: 2026-11-21. Starting main: `e20457b51ceb8616180f7c07964d700b3b9608a7`.

## Changes
- `tools/m9k_oracle_audit.py`: reject missing, nonstring, blank, directory and nonexistent candidate paths with a deterministic `ValueError`, rather than allowing `KeyError`, `TypeError`, `IsADirectoryError` or `FileNotFoundError`.
- `tools/test_m9k_oracle_audit.py`: eighth unittest case with six path variants. Fixture files remain synthetic and are never exported as firmware.
- `.github/workflows/capture-native-regression.yml`: **important newly discovered defect**: connector inspection showed the previous workflow had a truncated `grep -q '^OK` line followed by duplicated YAML steps. Replaced with a clean complete workflow, preserving provenance, native C++ regression, eight Python cases, and artifact upload on failure.

## Evidence boundary
- GitHub connector confirmed four file commits and fetched the malformed workflow contents.
- GitHub workflow-run lookup for the new CI commit `caf55898734c47098930f8370a7b83aa9cb3cb73` returned `workflow_runs=[]` at query time. This does not establish whether a later run will start.
- Host Git HTTPS lookup failed DNS; `verilator` not found in PATH.
- **No exact-checkout native suite executed in this lot.**
- **No stock RTL Verilator simulation executed.**
- **No Bitfunx OSSC 1.8 hardware qualified.**
- **No CPU M9K bytes sourced, invented, zero-filled, or modified** at 0x12000 / 0x14000.

## Immediate next
1. Re-query workflow runs for `caf55898`, inspect job allocation and annotations; issue #2 remains open.
2. Run exact Git blobs of Python and C++ tests and archive hashes, logs and tool versions.
3. Obtain Verilator and stock v1.12 RTL dependencies, then execute two independent PCLK and linebuffer on seven phases; do not substitute synthetic timing.
4. Locate 16 KiB of authentic RISC-V CPU M9K memory only through independently verifiable build artifacts/oracles.
5. Validate TVP7002, IT6613 and physical board before any flash.

**NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false.**
