# Web dependency hunt — 2026-11-21

## Confirmed external resources
- OSSC upstream mirror: https://zxgit.org/RomanRom2/ossc (mirror reported synchronized 2026-11-18); upstream canonical source: https://github.com/marqs85/ossc, tag `v1.12`. Build documentation describes `make generate_hex`, output `software/sys_controller/mem_init/sys_onchip_memory2_0.hex`, and Quartus memory initialization updates. **No independently authenticated stock 1.12-aud CPU HEX has been obtained.**
- Verilator official installation: https://verilator.org/guide/latest/install.html. Ubuntu package: `apt-get install verilator`. Local execution environment: `verilator` and `iverilog` absent; git fetch from mirror failed due DNS resolution. Do not claim RTL simulation.
- Runner pre-step failures: https://github.com/orgs/community/discussions/211596 and https://github.com/orgs/community/discussions/208822 report zero-step/runner-id-zero patterns. These reports do **not** establish the cause in this repository. Need GitHub job/check-run annotations, owner billing/spending controls, or GitHub Support diagnosis.

## Actionable next steps
1. Keep GitHub issue #2 open; capture exact annotation on https://github.com/nic034/neoossc/actions/runs/44878740634 before changing billing, permissions, or visibility. Do not make private repository public automatically.
2. On a working runner install pinned Verilator, execute existing stock RTL harness with independent PCLK domains and capture waveform + first RGB/sync/linebuffer divergence.
3. Attempt upstream `v1.12` source build using actual toolchain and BSP; compare independently with known authentic JIC blocks before using any bytes as an oracle for missing CPU regions.
4. Never treat another project's Nios II `sys_onchip_memory2_0.hex` as OSSC Classic RV32EMC firmware solely because the filename matches.

## Qualification
Native synthetic tests are distinct from RTL simulation and physical hardware qualification. **NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false.**
