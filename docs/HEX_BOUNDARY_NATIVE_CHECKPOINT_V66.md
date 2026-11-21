# NeoOSSC validation checkpoint — 2026-11-21 13:50 CET

## Actual native execution (synthetic only)
Fetched existing `tools/verify_ossc_hex.py` and `tools/test_verify_ossc_hex.py` from `main`. Added a 65,536-word positive boundary and a 65,537th-word negative wraparound test. Executed locally with Python's unittest discovery:

```
python -m unittest discover -s tools -p 'test_verify_ossc_hex.py' -q
----------------------------------------------------------------------
Ran 8 tests in 0.122s
OK
```

The 65,536-word synthetic test decodes 262,144 bytes; a following word at wrapped address zero is correctly rejected. This tests **the HEX parser only**, not the OSSC firmware or FPGA. A previous local run measured 8 tests in 0.157s.

## CI and external tools
GitHub `main` commits add the boundary regression and synchronize workflow expected counts (8 HEX tests, 4 workflow structure tests). These CI tests have **not** been observed running on GitHub.

Rechecked run https://github.com/nic034/neoossc/actions/runs/44878740634: five jobs failed and one cancelled; **all six have zero steps**. No RTL result. Local `verilator` and `iverilog` are not installed, and git cannot resolve `github.com` from this environment. Keep issue #2 open.

## Roadmap / strict gates
1. Resolve GitHub Actions runner admission using actual annotations; never assume billing is the root cause.
2. Execute existing OSSC RTL harness with **two independent PCLKs**, verify linebuffer timing, archive waveforms and first differences RGB/sync/RAM.
3. Obtain independent, authenticated oracle data for missing CPU regions `0x12000..0x13fff` and `0x14000..0x15fff`; no fabricated firmware bytes or synthetic substitute.
4. Validate stock 1.12-aud boot and then physical Bitfunx 1.8 before flash qualification.

**NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false.**
