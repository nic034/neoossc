# NeoOSSC 1.22-n4syncm LAB

OSSC Classic PCB 1.8, Cyclone IV E EP4CE15E22C8, reference flash ISSI IS25LP016D.
This build is for laboratory evaluation. Physical cold boot, analog acquisition,
HDMI video and audio, profile migration and return to stock 1.22-aud remain
unqualified for this image. The binary is separate from the public source tree.

## Signal Check

Select **Menu → Diagnostics**, choose **5, 30 or 60 seconds** with Left and
Right, then press OK. Keep playing. The status page opens automatically
when the timer expires. Right repeats the test and Back exits. OK displays
the N2 QR code for the same capture. The duration, local ratings and phase
are only on the status page. Keep a photo for those details.

[Criteria, timing references and limitations](../../../../docs/SYNC_DIAGNOSTICS.md)

**AES Wide Sync** and **Neo Auto Tune** are on the home screen. Auto Tune
shows help for the selected option and requires a separate confirmation
after pausing the game. AES and CPS2 rates use specific presets.
[Phase checks and supported modes](../../../../docs/NEO_AUTO_TUNE.md)

## Candidate identification

- File `NeoOSSC_1.22-n4syncm_PCB18_LAB.bin`, 407,812 bytes including the header.
- SHA-256 `1beb8d348a1d3fc0f5197c81a12b8a736e8da0ecd4910ee844803f3daec5838d`
- Primary slot, header CRC32 `760539c4`, payload CRC32 `7bca012b`.
- 79,620 bytes of RISC-V code and data at payload offset `0x50000`.
  This menu build reuses the FPGA region of the previous local n4syncx LAB
  image. There was no new Quartus fit for the menu. The RTL changes since
  the published n4sync source include passive phase measurements.
- [Container check](qualification.json) · [CPU and video bench](bench.json) · [Build guide](../../BUILD.md)

## Simulation coverage

- The controller displayed the summary after 303, 1,803 and 3,602 simulated
  frames respectively at 60 Hz, including display latency. The 5 s repeat
  also took 303 frames. The bench exercised cancellation and the three selectors.
- The OSD and LCD bench checked steady sync, loss, reacquisition and absent
  sync. All four QR codes rendered through the RTL decoded successfully.
- The offline JTAG simulation erased seven virtual sectors and compared
  1,792 pages. The separate boot model preserved the profile region and
  restored the full reference flash byte for byte. It rejected an empty
  secondary slot. These checks do not qualify physical flash writes or
  guarantee automatic rollback.
