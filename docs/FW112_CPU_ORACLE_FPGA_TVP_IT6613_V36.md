# NeoOSSC v0.34–v0.36 — CPU 1.12 independent evidence and RGB digital video bridge

Date: 2026-11-18. Target: OSSC Classic PCB 1.8 (Bitfunx), stock 1.12-aud.
Status: **NOT_QUALIFIED**; **FW112_BOOTED=false**; **flash_permission=false**.

## 1. Independent source / ELF oracle for 16 KiB M9K

### Verified source inventory

- Official source pinned to [marqs85/ossc @ 429b0f720178f98e96b7ab63ff79934ed6026536](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536).
- Official `software/sys_controller/Makefile` sets `ELF := sys_controller.elf` and `APP_CFLAGS_OPTIMIZATION := -Os`; RISC-V toolchain, Picolibc, BSP link and generated RAM HEX are required.
- Official README documents `make generate_hex` and generated `software/sys_controller/mem_init/sys_onchip_memory2_0.hex`.
- **Neither a compiled stock 1.12 `sys_controller.elf` nor its generated on-chip RAM `sys_onchip_memory2_0.hex` is committed in the pinned official tree.** The tiny `mem_init/epcq_controller_0.hex` is **not** the missing CPU image.
- Do not use the checked-in legacy `software/sys_controller_bsp/linker.x` header naming `nios2_qsys_0` as proof of the live 1.12 CPU architecture. The v1.12 QSYS is RISC-V PULPino/zero-riscy.
- Public searches did not identify a separately authenticated binary built from exactly this 1.12 source. Any independently compiled image must still be cross-checked against authentic stock M9K controls.

### New admission tool

`research/ep4ce15_m9k/independent_elf_oracle.py` (Python standard library):

1. Reads **ELF32 little-endian RISC-V** `PT_LOAD` file-backed RAM bytes; uninitialized BSS never becomes an assumed zero.
2. Fails on bad ELF bounds, wrong machine, overlapping contradictory bytes or unknown RAM range.
3. Checks all available known physical block bytes, with **two separate M9K control anchors** (at least 1,024 file-backed bytes per anchor and 4,096 in total).
4. Produces only *candidate* 8 KiB oracles/masks for `0x12000` and `0x14000`; records SHA256 and provenance limitation.
5. Requires an external source chain of custody: source commit, compiler/linker build, tool versions, config, `sha256sum`, and comparison to v0.19 references. Passing the anchors is necessary, **not sufficient** to prove the official image.

Commands, only **after** obtaining an independent ELF:

```sh
python research/ep4ce15_m9k/independent_elf_oracle.py \
  --repo . --elf /independent/build/sys_controller.elf \
  --outdir validation/m9k_v34/independent_oracle

python research/ep4ce15_m9k/dual_oracle.py --repo . \
  --oracle-12000 validation/m9k_v34/independent_oracle/oracle_12000.bin \
  --mask-12000 validation/m9k_v34/independent_oracle/oracle_12000.mask.bin \
  --oracle-14000 validation/m9k_v34/independent_oracle/oracle_14000.bin \
  --mask-14000 validation/m9k_v34/independent_oracle/oracle_14000.mask.bin \
  --output validation/m9k_v34/dual_evidence.json
```

**No exact independent ELF was available/executed in this task.** No new 8 KiB image was authenticated; the only real guest checkpoint is still **PC=0x14966**, 1,958 retired instructions on the previous 24 KiB snapshot.

## 2. FPGA: original RTL boundaries and partial digital witness

Reuse the existing real source modules rather than fabricating a pixel pipeline:
- `rtl/tvp7002_frontend.v`, `rtl/scanconverter.v`, `rtl/linebuf_top.v`,
  `rtl/neogeo_pixel.v`, `rtl/ossc.v` and `ip/sc_config/sc_config_top.sv`.
- Newly wired `Ossc112VideoPinBridge` in the Windows monofile
  `tools/neoossc_riscv_bench.pyw`, directly referencing **Avalon configuration writes** at `0x22018..` (indices 6–14).
- Decodes output H/V totals, sync widths, back porches, active rectangle from actual `scanconverter.v` packed register fields.
- Advances digital output clocks and produces parallel **R/G/B/HS/VS/DE**, with output register delay and simple rectangle mask/OSD override. No byte/bit values are silently assigned to unknown FPGA RAM.
- **Important**: this is **not** executing the full scanconverter Verilog; there is no cycle-accurate line buffer/EMIF/PLL/scanning/CRT effect emulation. Interlaced output and configured scanlines/shadow mask are rejected rather than fabricated.
- Added an `iverilog` CI smoke which instantiates **the real `tvp7002_frontend.v` module** in `validation/rtl_frontend/tvp_frontend_rtl_smoke.sv` to test RGB/data-valid/DE on synthetic digital pins. A running HDL simulator is required; this has **not yet run successfully**.

## 3. ADC TVP7002: Neo Geo AES RGBS stimulus, digital not analog

`bus.feed_tvp_parallel(rgb,hs,vs,de)` accepts externally sampled **8-bit parallel digital pins**, records HS/VS falling-edge periods and line pixels, then exposes only demonstrable status fields to the guest. The timer measuring 27 MHz `CLK_MEAS` is **not** invented.

`bus.inject_neogeo_aes_digital(master_clock_hz=24167829, frames=2)`
generates a **digital** Neo Geo 384×264, 320×224 raster stimulus. The old
24 MHz source is a distinct supported test option. Back/sync/front boundaries
follow the NeoGeoDev display timing reference:
- horizontal 28 sync + 28 back + 320 active + 8 front = 384;
- vertical 8 sync + 16 back + 224 active + 16 bottom = 264;
- digital pixel clock = master / 4.

This does **not** emulate analog RGBS voltage levels, SOG separator, input
sampling PLL phase, jitter, metastability, TVP7002 gain/clamp, input LPF,
or authentic CSYNC polarity detection. Live Neo Geo AES compatibility is
therefore unqualified.

## 4. IT6613: parallel pins, derived timing, not HDMI link

`bus.clock_hdmi_parallel()` returns the **pre-transmitter digital**
`R/G/B/HS/VS/DE` values derived from the configured RTL output geometry;
OSD overlay is derived from `rtl/ossc.v`.

`bus.analyze_hdmi_parallel_timing(pixel_clock_hz)` gives theoretical
output H/V rates only when the pixel clock is explicitly supplied. It never
claims that the Quartus PLL physically attained that clock or that IT6613
was correctly configured for input format, EDID, hot-plug, colorimetry, or
TMDS serialization.

No HDMI receiver capture, signal integrity test, or certified physical
HDMI timing test has been executed.

## Source-first actual RTL validation chain (existing code reused)

The repo **already contains actual production-RTL Verilator test runners**:
- `tests/sync_rtl/run_tests.py`: compiles and executes `rtl/tvp7002_frontend.v` with AES NTSC/PAL digital fixture. Tests nominal lock, injected glitches and signal loss/reacquisition. This runs genuine frontend logic; it still does **not** simulate analog TVP7002 ADC.
- `tests/video_rtl/run_tests.py`: compiles and executes `rtl/scanconverter.v`, `rtl/neogeo_pixel.v`, `rtl/videogen.v` and the production multiplier wrappers. It tests integrated CRT/scanline arithmetic. Its `linebuf_top` input is deliberately **stubbed to zero**; `ext_sync_mode=1` supplies pixels instead.
- Added `tools/validate_video_chain_v36.py` to run these two existing Verilator suites, then the new Avalon/TVP digital/IT6613 parallel pin tests in sequence, and emit a JSON with individually recorded `PASS`, `FAIL` or `BLOCKED`. It **never** marks physical HDMI, ADC analog, full FPGA, or flash qualification true.

```sh
# In a clone with Verilator + C++ toolchain installed:
python tools/validate_video_chain_v36.py --output validation/video_chain_v36/report.json
# Or if installed via Python package:
VERILATOR='python -m verilator' python tools/validate_video_chain_v36.py \
  --output validation/video_chain_v36/report.json
```

This is a cross-stage **validation runner**, **not** a single shared cycle-
accurate co-simulation. The genuine RTL execution and Python digital bridge
still use independent synthetic fixtures. Bridging pin traces through real
frontend + scanconverter and through genuine IT6613 transmitter operations
remains an open task.

## 5. Validation and blockers

Added synthetic tests:
- `python -m unittest discover -s tests/m9k_independent_elf -v`
- `python -m unittest discover -s tests/video_pin_bridge -v`
- HDL `iverilog -g2012 -s tb_tvp_frontend_rtl -o /tmp/tvp.vvp validation/rtl_frontend/tvp_frontend_rtl_smoke.sv rtl/tvp7002_frontend.v && vvp /tmp/tvp.vvp`.

They are committed to GitHub Actions for Linux/Windows and a separate
Ubuntu HDL job. **These suites have not yet been executed** in this session:
no local full private clone/HDL toolchain is mounted; GitHub Actions run
`44374432003` failed **before assigning any runner** for all five jobs
(`runner_id=0`, `steps=[]`). Do not interpret that as a passing or failing
test.

Next engineering gates, in order:
1. Obtain **independently compiled** stock 1.12 RV32EMC ELF or published
   official RAM HEX with build provenance and check two physical M9K anchors.
2. Pass all 64 M9K bitplanes, decode two authentic 8KiB blocks, replay guest
   beyond PC=0x14966 and fix authentic MMIO failures.
3. Run full `tvp7002_frontend` + `scanconverter` + linebuffer simulations
   with supported vendor primitive models; compare captured digital waveforms.
4. Inject authentic Neo Geo AES analog RGBS and study TVP PLL, SOG, sync
   tolerances by measured/reference waveforms.
5. Validate physical IT6613 I2C config, pixel clock, EDID, TMDS transitions,
   frame and output timing against a receiver or scope.
6. After full firmware boot and hardware evidence, re-evaluate flash
   qualification; until then always **flash_permission=false**.

**Never flash images resulting from these research tools.**
