# NeoOSSC v0.57 — malformed candidate metadata fail-closed

## Base and changes
Base main: `5cadd4692a0d8b4b8290195e3975ff271dbeb73f`.

- `tools/m9k_oracle_audit.py`: an invalid IPv6 literal such as `https://[broken/a` can raise `ValueError` in `urllib.parse.urlsplit`. The provenance check now rejects it rather than raising unexpectedly.
- A candidate's `sha256` manifest property can be null, numeric, or a list. The previous `expected.lower()` raised `AttributeError` for some 64-character-equivalent nonstring inputs; it now checks `isinstance(expected, str)` first.
- `tools/test_m9k_oracle_audit.py`: new malformed-URL and nonstring-digest cases.
- No firmware data changed; 0x12000 and 0x14000 remain unfilled.

## Execution evidence
- Changes published on GitHub main and read from existing sources.
- **New repository Python tests NOT EXECUTED** in this lot; CI status remains unconfirmed.
- **Stock Verilator RTL NOT EXECUTED**; dual PCLK/linebuffer still not qualified.
- **Hardware NOT TESTED**.
- On this local host `python3` and `g++` are installed; `verilator` was not found on PATH.
- Historical GitHub Actions issue #2 still documents jobs without allocated execution steps; a new workflow being present does not prove the runner problem resolved.

## Upstream research
The official OSSC project uses Quartus Cyclone IV, PULPino RISC-V and a generated software memory HEX. The source schematic identifies EP4CE15E22; source README references `generate_hex`. Neither proves the authenticity of the 16 KiB currently absent in the reconstructed image. No filler data may be used.

## Next
1. Run `python3 -m unittest discover -s tools -p 'test_m9k_oracle_audit.py' -v` on an exact repository checkout, archive logs.
2. Diagnose GitHub Actions runner admission from annotations, permissions and billing; do not speculate about the root cause.
3. Execute stock RTL through Verilator with independent CAP/OUT PCLK and spatial oracle on seven phase offsets.
4. Acquire CPU memory only with independent provenance and byte-level verification.
5. Qualify ADC, HDMI and Bitfunx 1.8 hardware before flash.

**NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false.**
