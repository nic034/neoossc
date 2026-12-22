# NeoOSSC 1.22-n4sync • Neo Auto Tune LAB

For OSSC Classic PCB 1.8, Cyclone IV E EP4CE15E22C8. The reference board
uses an ISSI IS25LP016D. This is a laboratory build. Cold boot, analog
acquisition, HDMI video and audio, and return to 1.22-aud on hardware
are still unqualified. The binary is separate from the public source tree.

## Identify the local candidate

- File `NeoOSSC_1.22-n4sync_PCB18_LAB.bin`, 398,520 bytes including the OSSC header.
- SHA-256 `512a2ce4db7737f24603eb51b5fc72df00a3712b1ffbc559da18788f87f55a62`
- Primary slot, header CRC32 `7ab66ce8`, payload CRC32 `15f760cc`.
- Quartus Prime Lite 24.1, seed 11. The fitter used 14,349 of 15,408 LEs and
  53 of 56 M9Ks. Worst setup +0.252 ns and hold +0.101 ns.
- [Fit](ossc.fit.summary) · [Timing](ossc.sta.summary) · [Container and resources](qualification.json) · [Build guide](../../BUILD.md)

## Bench observations

Use **RGBS settings → Neo Auto Tune** with a detailed, paused scene in
320- or 384-column progressive mode. Only sampling phase changes. Rate
and framing stay manual. Interlaced input displays **Progressive only**.
[Measurement, decision rules and reproducible commands](../../../../docs/NEO_AUTO_TUNE.md)

The Breakers Revenge regression used three 320×224 windows from MAME 0.276.
On held frames 87 of 96 searches changed phase, all to the exact injected
value. Nine starts were already within one step. All 96 moving searches
declined a change. The RISC-V menu test started at 16, selected 11 for
a simulated optimum of 11, and kept 16 on motion, timeout or cancellation.
The injected phase is a test parameter. Do not copy it to a console.

The digital RGBS bridge passed two Neo Geo cases, PAL, slow PAL and CPS2
timing cases. It used a reference TMDS encoder. The physical HDMI transmitter
and analog signal were outside that test. The JTAG RC6 host model checked
seven 64 KiB sectors and the complete readback. The 1.22-aud → LAB →
1.22-aud simulation restored the entire modeled 2 MiB image, including the
profile area. The mock ISSI protected-write path was also checked at 0x5C.
Physical operation on a protected ISSI device is still unverified.

[Per-trial results and test scope](bench.json) · [Qualification requirements](../../../../docs/OSSC18_FW122_QUALIFICATION.md)

## Replay the RISC-V menu test

From the repository root, use Python 3.12 and a local copy of the exact
seed 11 image listed above. The runner checks its SHA-256 before execution.

```sh
python3 -m pip install unicorn==2.1.4
python3 tests/neo_tune/replay_n4sync.py /path/to/NeoOSSC_1.22-n4sync_PCB18_LAB.bin
```

[Recorded measurements](../../../../tests/neo_tune/breakrev-2700.txt) contain
only eight 22-bit sums per row from the Breakers Revenge window at count
2700. Each of the 26 successive captures has 32 rows in phase order 0–31.
The paused case uses the first capture throughout. The moving case advances
one capture per measurement. No game files, MAME, FPGA tools or JTAG cable
are needed for this replay.

Expect four PASS lines. The guest applies phase 11 from 16 for the paused
scene and keeps 16 on timeout, cancellation and motion. The test exercises
the compiled menu and modeled register writes. Analog sampling quality
and cold boot still require board tests.
