# NeoOSSC v0.32 — MRVE32 native exception guard and CI coverage

Date: 2026-11-18. Target: Bitfunx OSSC Classic PCB 1.8, stock 1.12-aud.

## Existing code reused

- v0.31 ordered Avalon MMIO/XIP read + RAM/MMIO write audit in `tools/neoossc_riscv_bench.pyw`.
- The optional external `mrve32==0.1.1` motor, accessed via the repository's existing `new_external_machine` adapter.
- Existing synthetic `tests/mrve32_ordered_audit/test_ordered_audit.py` tests.

No independent CPU engine or hardware model was rewritten.

## Change

1. Catch unanticipated exceptions from `runner.step()` and return a `StopBeforeUnknown`-based **BLOCKED** checkpoint containing the exception type and description. Explicit `StopBeforeUnknown` / `CompatibilityError` exceptions keep their original diagnostic, preventing double-wrapping.
2. Add regression checks for a synthetic native crash, rejected MMIO read, and crash after an MMIO write. These cases must not complete an instruction or enable flash qualification.
3. Add `tests/mrve32_ordered_audit` to both the Ubuntu and Windows jobs in `.github/workflows/host-validation.yml` (it was absent after v0.31).

## Checks and qualification

The new tests exercise the **real monofile's adapter** with synthetic external CPU classes. They do *not* prove a native Rust wheel executes correctly. Local all-source integration could not be run from this connector-only checkout. Run in a clone:

```shell
python -m unittest discover -s tests/mrve32_bridge -v
python -m unittest discover -s tests/mrve32_bus_audit -v
python -m unittest discover -s tests/mrve32_ordered_audit -v
python tools/neoossc_riscv_bench.pyw --self-test
python tools/neoossc_riscv_bench.pyw --replay-m9k
```

The existing Actions jobs for v0.31 ended before allocating a runner (`runner_id=0`, `steps=[]`). No claim of CI success can be made for this new lot without a completed run.

## Required next steps

- Resolve GitHub Actions job allocation; confirm actual Linux/Windows tests on one commit.
- Run `mrve32==0.1.1` on native Windows and compare the first deterministic checkpoint against built-in RV32E, including Avalon events.
- Reconstruct and independently validate 0x12000..0x15FFF M9K before claiming a stock 1.12 boot past 0x14966.
- Co-simulate authentic FPGA/ADC/HDMI and conduct physical Bitfunx 1.8 comparison.

**Status: `FW112_BOOTED=false`, `FULL_FPGA_HDMI=false`, `NOT_QUALIFIED`, `flash_permission=false`. No flash/JTAG capability.**
