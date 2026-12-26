# FirstFit FPGA experiments

Use the [standard build guide](../../firmware/neoossc-v1.22/BUILD.md) to compile the complete firmware on current `main`. The proven 1.22n3r lab build fits the EP4CE15E22C8 with 962/963 LABs and positive TimeQuest margins. [Full timing record](BUILD-1.22n3r-2026-11-29.md)

FirstFit is a separate place-and-route experiment on a fixed source revision. The matrix produces fit and TimeQuest reports. Its runs stop before BIN assembly.

## Run the pinned matrix

Install Quartus Lite 24.1 with Cyclone IV, the RISC-V toolchain, Git, Verilator and a C++ compiler. The pinned revision is `0ee4cddb862c1b9c668a69cb9e2492edcf4d4bcb`. From a clone of this repository, prepare a clean worktree and initialize the recursive submodules.

```sh
git fetch origin main
git worktree add --detach "$HOME/bench/firstfit-base" 0ee4cddb862c1b9c668a69cb9e2492edcf4d4bcb
git -C "$HOME/bench/firstfit-base" -c url.https://github.com/marqs85/.insteadOf=git@github.com:marqs85/ submodule update --init --recursive
python3 tools/firstfit/tools/run_optimization_matrix.py \
  --repo "$HOME/bench/firstfit-base" \
  --quartus-root "$HOME/bench/tools/24.1std" \
  --output "$HOME/bench/studies/first-fit-01" --first-fit --target-labs 962
```

Use a fresh output directory outside the worktree. The runner checks the source, submodule and patch identities. `--first-fit` tries reference, gamma ROM, P4 and gamma+P4 in order. It stops at the first verified fit at or below 962 LABs with accepted timing. Omit `--first-fit --target-labs 962` to run the full matrix. The P4 variants require the HDL checks before compilation. The result is in `matrix.json`, with raw evidence in `reports/`. Return codes in first-fit mode are 0 for a selected fit, 1 for no qualifying fit and 2 for a blocking error.

## Simulate P4

[P4](P4_scanlines_masks.patch) reuses the borrow from one saturating subtraction and uses concatenation to encode the three shadow-mask gains. The arithmetic and two modeled scaler paths were exercised with Verilator 5.48.0. With Git, Verilator and a C++ compiler available:

```sh
python3 tools/firstfit/tests/run_p4_hdl.py --repo /path/to/neoossc
python3 -m unittest discover -s tools/firstfit/tests -p 'test_*.py'
```

The runner covers the reference RGB path and the P2 gamma ROM with an external input, modeled LPM and a stub line buffer. [Original FirstFit CI](https://github.com/nic034/neoossc/actions/runs/46116417663)

<a id="comparaison-des-rapports-p2"></a>

## Compare P2 reports

The historical Windows reports use the baseline and P2 gamma study from the same verified commit. Keep the same source, tool version and device for comparison. On current main the standard build applies the new timing patch, so use the unpatched baseline for an isolated P2 comparison.

```powershell
python tools/firstfit/tools/compare_p2_reports.py "C:/NeoOSSC/reports/RUN_NORMAL" "C:/NeoOSSC/reports/RUN_P2" --json comparison.json
```

The comparator consumes the complete Windows bench report directories, verifies source provenance and report hashes, and reads utilization and margins from raw evidence. It computes deltas only for two successful fits with accepted timing and confirmed resource values. Return codes are 0 for measured comparison, 1 for an incomplete measurement or failed fit and 2 for rejected inputs.

Inspect `ossc.map.rpt`, `ossc.fit.rpt` and TimeQuest if a variant fails. Keep the target part, pins and clock constraints fixed while comparing designs. [Original FirstFit research record](https://github.com/nic034/neoossc/blob/8afaeb416f4bc31df041f3977535294f972fbb86/tools/firstfit/README.md)
