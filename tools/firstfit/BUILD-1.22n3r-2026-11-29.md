# NeoOSSC 1.22n3r timing build on OSSC Classic 1.8

Quartus completed the original build of `a77fdf3c40c75a97721c0609a9dff94078f57ddf`, but TimeQuest reported a worst setup margin of −20.680 ns. The failing path ran from the line buffer through the CRT color mapping and horizontal filter.

The [timing patch](neoossc-1.22n3r-crt-timing.patch) combines the original level and gamma functions in a 4,096-entry ROM, distributes the horizontal filter across clock cycles, and keeps sync, positions and shadow-mask gains aligned with the extra five pixel clocks. It incorporates the P4 arithmetic simplifications and selects speed optimization and standard fitter effort. The SDC constraints are identical to the baseline.

| Check | Result |
|---|---|
| Tool and target | Quartus Prime Lite 24.1std.0 build 1077, EP4CE15E22C8 |
| Logic and RAM | 15,124/15,408 logic elements, 962/963 LABs, 55/56 M9K blocks |
| TimeQuest | Setup +0.162 ns, hold +0.101 ns |
| External RGB RTL simulation | 131,072 filter pixels, 8,192 color pixels, 1,024 changing shadow-mask coefficients |
| Full BIN | 390,292 bytes, with FPGA bitstream and RISC-V software |
| CPU simulation | Boot and Neo Geo menu passed |

The co-simulation used modeled LPM blocks and an external RGB source. It covers filter and mask alignment. Physical capture, line-buffer behavior and HDMI remain in the hardware qualification record.

Build the current checkout with the [standard tools](../../firmware/neoossc-v1.22/BUILD.md), which apply the bundled patch. To recreate the original source inputs, select the historical base above with its recursive submodules and pass this patch explicitly to its build tool using `--patch`. [Published candidate, hashes and reports](https://github.com/nic034/neoossc/blob/5f0be06af479d5e778d791e61e0a58c962c9dba2/firmware/neoossc-v1.22/candidates/1.22n3r/README.md)
