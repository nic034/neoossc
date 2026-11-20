# NeoOSSC v0.54 — simultaneity witness must describe the current event

## Verified source / defect
Starting main at 6e16e185d0d63efd6a90de715b65f187eedcef3d, the existing `DualClockWaveform::next` assigned `ev.coincident_rises=(cap_rise==out_rise && cap_rise!=INF)` before choosing the earliest event. If both future rising edges were scheduled for t=400 but an earlier CAP falling edge was emitted at t=200, that earlier event could falsely carry `coincident_rises=true`.

## Code changes on main
- `dual_clock_waveform.h`: require `cap_rise==out_rise && cap_rise==t`, i.e. the current event timestamp.
- `test_capture_input_setup.cpp`: exercise `DualClockWaveform(3,200,200)`, require CAP fall at 200 has no coincidence flag, and actual CAP rise at 400 is marked.
- `.github/workflows/capture-native-regression.yml`: update expected synthetic marker to v0.54.

## Executed evidence, not overstated
- Host: `g++` available; `verilator` not found. HTTPS git remote lookup failed DNS (`Could not resolve host: github.com`).
- An **isolated C++ reproducer**, not the original repository test, was compiled and run with `g++ -std=c++17 -O2 -Wall -Wextra -Werror`. Result: `PASS isolated event regression: t=200 future_simultaneous_rise=400 old=1 fixed=0`. First attempt failed under `-Werror` because of an unused local variable; corrected reproducer then passed.
- **Full native v0.54 test suite: NOT EXECUTED**.
- **Authentic OSSC RTL simulation under Verilator: NOT EXECUTED**.
- **Bitfunx 1.8 hardware qualification: NOT PERFORMED**.
- Historical Actions run 44421032750 has no job steps (issue #2); new workflow run status not independently verified.

## Next roadmap
1. Execute the actual `test_capture_input_setup.cpp` on the exact GitHub main source with provenance hashes and archive stdout/stderr/exit code.
2. Diagnose Actions runner admission using run annotations and permission/billing checks; do not guess the cause. If runner becomes available, execute seven phase-sweep cases under actual Verilator, preserving each output.
3. Validate capture-domain/OUT-domain witnesses and real linebuffer RTL; separate synthetic RAM from Intel M9K vendor behavior.
4. Obtain independent authenticated 1.12 CPU artifacts for M9K regions `0x12000` and `0x14000` before attempting reconstruction. Never fabricate firmware bytes.
5. Verify TVP7002, IT6613, FPGA and physical Bitfunx 1.8 before flashing.

**NOT_QUALIFIED — FW112_BOOTED=false — flash_permission=false.**
