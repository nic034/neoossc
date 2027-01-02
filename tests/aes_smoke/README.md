# AES 240p smoke bench

The following smoke workflow was originally documented for n3aes. For the latest n4hdr3 exact-BIN tests and scope, see [the current build report](../../firmware/n4hdr3-evidence/README.md). Historical test results do not establish n4hdr3 hardware qualification.

Run against a newly built `n3aes` update image. This checks native framing and
menu callbacks in production C, the scanconverter and sync frontend in digital
RTL simulation, CPU boot, English menu navigation, the TVP7002 wide tolerance
register and the LCD BGR mask in the fast peripheral model. It also injects
**digital ADC codes only** into the model to check the temporary RGB voltage
estimate, raw ADC readout, edge marker and automatic status timeout. It saves logs, a JSON report and a
modeled video preview.
The status checks verify the RGB estimates and raw ADC values, HSYNC pulse
width, the sync status text and its opaque background flag. The startup
status overlay is hidden while the FPGA renders the test card. Wide sync
selection must set both the ADC tolerance and the FPGA recovery enable bit.

```sh
VERILATOR='python3 -m verilator' python3 tests/aes_smoke/run.py \
  /path/to/NeoOSSC_1.22n3aes_PCB18_candidat.bin \
  --output /path/to/aes-smoke-report
```

Verilator must be installed and importable by the selected Python. The emulator
prepares its Unicorn dependency in the output cache. A passing result does not
measure analog AES acquisition, physical HDMI output, profile migration or safe
recovery from 1.12. The candidate must not be flashed on the Bitfunx board
until those hardware checks are completed.

The separate stock 1.12 legacy-sector guard check runs the same built CPU
through the menu's Save profile action with synthetic legacy headers. It
expects `Failed (-3)` before any modeled flash write:

```sh
python3 tests/aes_smoke/legacy_save_guard.py /path/to/candidate.bin \
  --cache /path/to/emulator-cache --output /path/to/legacy-guard-report
```
