# NeoOSSC v0.33 — dual M9K oracle gate

Date: 2026-11-18. Board: Bitfunx OSSC 1.8, stock 1.12-aud.

## Scope

Continue the real 16 KiB missing M9K reconstruction at 0x12000..0x15FFF.
Reuse the existing calibrated 56-bank SP4x2048 EP4CE15 decoder and known
24 KiB controls. Do not invent unknown firmware bytes.

New code: `research/ep4ce15_m9k/dual_oracle.py`.

- Requires independent 8192-byte image + bitmask evidence for **both** blocks.
- Validates all 64 logical bitplanes with the existing masked-oracle matching.
- Refuses ambiguous planes, partial physical banks, bank reuse within a block,
  or cross-block reuse of physical cells.
- Verifies every attested oracle bit against reconstructed physical RAM.
- Only after both blocks pass does it write two *research* block images plus a
  JSON provenance report. These are not FPGA flash images.
- The program cannot independently authenticate the provenance of a user
  supplied oracle; this must be reviewed separately.

## Command after independent oracle data is obtained

```sh
python research/ep4ce15_m9k/dual_oracle.py --repo . \
  --oracle-12000 /path/oracle_12000.bin --mask-12000 /path/oracle_12000.mask.bin \
  --oracle-14000 /path/oracle_14000.bin --mask-14000 /path/oracle_14000.mask.bin \
  --output validation/m9k_v33/dual_evidence.json
python -m unittest discover -s tests/m9k_dual_oracle -v
```

The oracle must come from a separate stock 1.12 reference build, physical
RAM measurement, or another independently justified source. Do not derive it
from the same candidate being verified.

## Current status

The code and five synthetic tests were added to main; the dual-oracle test
suite was added to the M9K CI matrix. Actual EP4CE15 16 KiB reconstruction
has **not** been achieved, because independent per-bit oracles for both
missing blocks are not yet available. No full firmware boot, native mrve32
qualification, or hardware FPGA/ADC/HDMI emulation is claimed.

Next: obtain an independent source-build oracle for 0x14000 and 0x12000,
compare against the physical-bank hypotheses, then load only independently
validated RAM in the guest and resume the PC=0x14966 trace. After CPU boot,
validate TVP7002 acquisition, FPGA scanconverter RTL and IT6613 HDMI path
against known signals and physical hardware.

`FW112_BOOTED=false`; `FULL_FPGA_ADC_HDMI=false`;
`flash_permission=false`; `NOT_QUALIFIED`.
