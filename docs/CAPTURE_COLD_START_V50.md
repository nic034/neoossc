# NeoOSSC v0.50 — cold-start capture edge guard (2026-11-20)

## Confirmed code defect
In v0.49, `CaptureInputSetup::prime(0)` accepted the first `capture_rise(0, t)` at any nonnegative timestamp. Unlike later rising edges, the first edge had no time-zero check. A delayed initial edge could therefore be silently accepted as a valid test stimulus.

## Patch on main
- `capture_input_setup.h`: require `time == 0` for the first rising edge.
- `test_capture_input_setup.cpp`: negative regression `capture_rise(0,1)` must throw, followed by the valid `capture_rise(0,0)`.
- No production OSSC RTL, firmware bytes or M9K bank content changed.

## Evidence classification
- **Code review / regression authored:** yes, commits `7d1daac4` and `b96dbea6`.
- **Native C++ synthetic regression executed for v0.50:** **NO** (no locally materialized full repository in this run). Previous v0.49 6993-sample PASS is historical and does not validate this patch.
- **Real Verilator OSSC RTL two-clock/linebuffer simulation:** **NO**.
- **Bitfunx 1.8 hardware qualification:** **NO**.

## Next actions / roadmap
1. Run `g++ -std=c++17 -O2 -Wall -Wextra -Werror -Itests/video_integrated_rtl tests/video_integrated_rtl/test_capture_input_setup.cpp -o /tmp/neoossc_capture_setup && /tmp/neoossc_capture_setup` on exact main sources, archive log and Git blob hashes.
2. Inspect GitHub Actions runner allocation (issue #2); only after runner is assigned, execute `python tests/video_integrated_rtl/run_tests.py --linebuf --dual-clock --phase-sweep` under actual Verilator and preserve build/output logs.
3. Validate two independent PCLKs and bounded `altsyncram` model without mistaking digital test RAM for Intel silicon timing.
4. Reconstruct CPU M9K regions `0x12000` and `0x14000` exclusively from independently authenticated firmware/CPU artifacts; never fill unknown bytes.
5. Require independent ADC/HDMI and physical Bitfunx validation before granting flash.

**Safety gate: NOT_QUALIFIED; FW112_BOOTED=false; flash_permission=false.**
