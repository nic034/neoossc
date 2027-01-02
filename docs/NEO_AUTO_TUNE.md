# Neo Auto Tune • NeoOSSC 1.22-n4hdr3

Current firmware and evidence: [n4hdr3](../firmware/README.md). Neo Auto Tune does not test, change or recommend **Allow TVP HPLL2x**. For AES Line3x phase measurement, use **AES optimized**; **Generic 4:3** uses stock timing and does not provide the required optimized sampling.

## First use

On a fresh system the Neo Geo 320 × 224 mode starts at phase **16/31**
(the inherited DEF_PHASE). The sample position wraps from 31 to 0.
No one index is known to suit most consoles. Keep existing saved phases.
Calibrate once with the console, cable, input and sampling mode you intend
to use. Repeat after changing the video chain or if fine edges look soft.

Pause the game on detailed, static graphics. Press **0** outside the menu
or open **Neo Auto Tune → Phase only**. Press OK to show the pause reminder,
then press OK again to measure. A good result can be saved using
**Profiles → Save profile**. Choose the correct slot and confirm.
An unsuccessful scan does not replace the saved phase.

## Understanding the passive check

The input panel checks the current phase without changing the displayed
sample. **Line2x** doubles output lines. The number of ADC clocks per
input pixel depends on timing and the sampling PLL. For example, the
default simulated 264p Neo Geo Line2x preset has four clocks per pixel.

* **Local peak** means the center beat both neighboring samples by a
  repeatable margin and the neighbors were balanced. A better phase
  could exist between or beyond those samples.
* **Limited (2x)** means there were just two ADC clocks per pixel. The
  earlier and later samples represent the same alternative phase on
  adjacent pixels. Even a strong center cannot identify a peak here.
* **Inconclusive**, **Low detail** and **Image moving** give no phase
  recommendation. Try a paused screen with fine edges for a full scan.
* **Phase offset?** suggests running Neo Auto Tune. **Check H. rate**
  indicates conflicting evidence between halves. Check the input preset.
  The passive check does not change phase, timing or the saved profile.

On a stable RGBS signal, Diagnostics → Signal Check shows a dash for
passive or inconclusive evidence and an exclamation mark for a suggested
check. **Scan passed** with a heart means a full scan applied or kept a
phase on this acquisition. A provisional rate change must be accepted.
This is session evidence. A profile can suppress the startup reminder
without having passed a new scan.

## Quick resolution trial

Press **LM** outside the menu or select **Resolution**. Use Left and Right,
then OK to try the selected output. The OSD and LCD show the programmed
dimensions and count down from 5. Release OK and press it again to keep
the change in RAM. BACK, MENU, a changed/lost input, failure to apply the
mode or expiry restores the previous settings. When the input disappears
the test pattern can appear until the signal returns. The timer begins
after the firmware programs the mode. It cannot detect when a TV locks.

These are line-multiplier outputs locked to the source. TV support for
these nonstandard timings varies. For the 264-line Neo Geo preset, 240p,
480p and 720p center all 224 source lines with padding. The 240p case uses
horizontal repetition. 1080p uses 1600 × 1080 at 5× and trims four source
lines at each edge vertically to preserve the blanking intervals. A modeled
262-line arcade input gave 1920 × 1080. The PAL list uses 288p, 576p, 864p
and cropped 1080p. A 312-line test used 1280 × 1080 at 4× with nine lines
cropped at top and bottom. Unsupported combinations are refused. No
automatic profile save occurs. The extra height override is session-only.

## 480p display position

On a 264-line Neo Geo source in Line2x, **Picture → Screen size →
480p screen fit** selects a 480-line output containing all 448 doubled game
lines. The values show the black output margin above and below the game:
**Top 16 / bot 16**, **Top 8 / bot 24**, or **Top 0 / bot 32**. The setting is
stored with a saved profile; **Native / auto** retains the original behavior.
The picture is moved upward by either 8 or 16 output lines without scaling
or cutting source lines. Changing the option uses the five-second output
confirmation; timeout, BACK or signal loss restores the previous position.
The [simulation](images/480p-screen-fit.png) illustrates a *hypothetical*
TV crop of 24 bottom lines, which the OSSC cannot measure. A TV's
Screen Fit/Just Scan setting should be checked first. If it also cuts the
top, moving the game upward may exchange one clipped edge for another.

**Picture → Screen size → Frame adjust** adds a live alignment grid. The
outer output edge is red, the picture window is yellow, and quarter markers
are cyan. The grid switch lasts until changed or rebooted and is not saved
in a profile. Horizontal and vertical position use two-output-pixel steps
within ±32 pixels. Left/right edges trim independently by up to 32 output
pixels; top/bottom by up to 16. **Reset framing** clears the moves and trims.
The six values are saved with a profile as items 78–83. Their effect is
restricted to a 224-line source in Line2x with 480 active output lines.
Changing a setting from a 448-line output first invokes the same five-second
480p confirmation. Later position and trim changes keep the HDMI raster and
apply immediately. The crop controls can shrink the visible source window
and expand it back to its original extent. They cannot reveal source pixels
outside the captured image, and moving a full-width 640-pixel image can clip
its opposite edge. No noninteger zoom or pixel stretching is performed.
The [guide preview](images/480p-frame-guide.png) is illustrative; it
does not replace checking the guide on the actual TV.
Both images can be regenerated with the scripts in `tools/`.

## RGB measurement and limits

The Cyclone IV measures absolute changes between selected neighboring RGB
pixels. Ignore the first transition of each row. Accumulate the square of
the sum of the three changes shifted right by six bits. A small lookup table
maps 0–11 to 0–121. Each half-line has four interleaved buckets, indexed by
the two low bits of x. The maximum sum per bucket is 48 × 288 × 121 =
1,672,704, inside the 22-bit interface. There is one M9K and no additional
DSP in the measurement block. Only the measurement concept draws on the
CE work. The sampling distances, scaling, thresholds and controller are
NeoOSSC experiments. No CE control algorithm was recovered.

The passive check now accepts two or more ADC clocks per source pixel.
The seven frames use center, early, late, center, late, early, center.
The sum of absolute differences per half for each repeated position must
stay within 1% of the current half score. All three center pairs count.
On each half both readings of a candidate must beat the highest center
by over 1/16. A local peak requires both neighbors to fall more than 1/16
below the lowest center on each half, in both passes. Their scores must
also differ by at most 1/16 of that minimum in each pass. At two clocks
per pixel the balance check also applies to an offset recommendation,
and a better center yields limited evidence only. These thresholds are
NeoOSSC engineering choices, not statistical probabilities.
Opposing evidence can show **Check H. rate**. The frame floor is 2,048
and each center half needs at least 1,024. The passive check never sweeps
the ADC. During a manual scan, eight coarse phases are checked twice in
opposite order. Both halves must have a peak of at least 4,096 and at least
10% modulation. Seek a single contiguous arc of one to four positions within
4% of peak, including across 31/0. Each half must reach 87.5% of its own
coarse peak. Refine near the center by ±2 then ±1 with a 1% tie band.
Reject repeated-bin differences over 5% of the current total and scores
below 2,048. Require over 4% improvement in both search and final recheck.
Contradictory or ambiguous results do not trigger speculative rate changes.

## Passive confidence regression (n4syncu, simulation only)

Using the bundled 320×224 MAME chart, linear interpolation and 32 injected
offsets per sampling factor, the previous rule gave 15 positive results
at two clocks per pixel and five at four. The independent manual model
then changed phase in 12 and two of those cases respectively. The new
rule yields 15 limited results at two clocks and only one local peak at
four, at the injected center. Neither factor adds any offset warnings on
this fixture. The full search results are unchanged. Replaying the
Breakers Revenge RGB score table at four clocks per pixel also yielded
one local peak across 32 starts, with all 32 moving replays rejected.
These results do not estimate the accuracy of an analog console.

## LAB results

Quartus Prime Lite 24.1, seed 11, EP4CE15E22C8, compact player and bundled
CRT timing patch. 14,452 of 15,408 LEs, 53 of 56 M9Ks, 20 of 112 9-bit
multiplier elements. Worst reported setup +0.173 ns, hold +0.101 ns.
The RISC-V image uses 81,980 bytes. The controller was linked separately
after FPGA fitting and combined with that RBF at offset 0x50000.

MAME 0.276 Breakers Revenge used three RGB sequences starting at counts
2700, 3300 and 4100. Each contained 80 frames. At the factory phase of 16,
96 paused trials recovered the injected target exactly, including targets
4 and 6. 93 changed phase and three kept 16. All 96 moving trials declined
to apply a change. The same sweep from zero also passed. The input images
came from the game. ADC blur, noise, phase and drift were synthetic.
This cannot estimate the best phase of an actual console.

The RISC-V model loaded synthetic profiles at 4 and 6 and restored each
after a cancelled search. Resolution tests covered three signal families,
a held key, both menu paths, BACK, timeout and signal loss. The simulated
flash preserved profile bytes and the official image was restored in memory.
No physical flash, cold boot, acquisition, HDMI or recovery qualification
was performed for this build. This is a local engineering candidate only.

    python3 tests/neo_tune/game.py breakrev /path/to/roms /tmp/2700.rgb --rgb --start 2700
    python3 tests/neo_tune/run.py /tmp/2700.rgb --live --source /tmp/2700.rgb --replay /tmp/rgb.txt
    python3 tests/neo_tune/saved_phase.py /path/to/n4synct.bin /tmp/profiles
    python3 tests/neo_tune/resolution.py /path/to/n4synct.bin /tmp/resolution

The checked-in breakrev-rgb.txt is a 26 × 32 replay of eight sums per
request. The older breakrev-2700.txt belongs to the green-only firmware.

## Menu and provisional rate changes

Use **Menu > Neo Auto Tune** with a detailed, paused scene.
Press **0** outside the menu to jump to Phase only. Left and Right cycle
through the three options. The help panel explains the selected mode and
any missing prerequisites. Browsing does not arm a scan. The firmware
checks the signal again at confirmation. OK displays
**IMPORTANT: PLEASE PAUSE THE IMAGE!** on HDMI with a reminder on the LCD.
Pause the game at its source, then release and press OK again to begin.
The prompt waits indefinitely. BACK or MENU returns to the selected option.
No scan or provisional timing change starts while the prompt is visible.
The OSSC cannot pause the game. The passive phase check does not adjust the ADC.
The option is session-only and defaults to Phase only.

- **Phase only** keeps the current rate and runs the phase search.
- **AES 384+Phase** uses the Neo Geo 320-column mode and 384 clocks
  per line. Select AES standard or AES wide sync first. This operation
  requires 264 progressive lines.
- **CPS2 512+Phase** selects the optimized 384-column preset and 512
  clocks per line for the current multiplier (Line2x through Line6x).
  Select Arcade RGBS first. This operation requires 262 progressive lines.

These are profile-based rate corrections. The measured horizontal period
sets the corresponding sampling frequency through the TVP7002 PLL.
The rate gate accepts 1694–1762 reference ticks per line at 27 MHz.
It cannot identify a console or an arbitrary dot clock. The two sources
can have the same horizontal period. AES PAL/312-line timings are left
unchanged. Phase only is available for compatible optimized PAL modes.
There is no automatic horizontal framing.

If the rate or selector changes, the controller stages the edit in RAM,
allows 200 ms to settle and checks the new mode before scanning. After
a successful scan the LCD shows horizontal total H, phase P and a
12-second countdown. OK keeps the candidate in RAM. BACK or MENU
undoes it. Timeout, signal loss, unsupported timing or a failed scan
also discards the provisional edit. If the rate and selector are already
correct, the ordinary phase-only flow applies. Saving a profile remains
manual. The rate transaction is separate from firmware rollback.

## Historical n4syncm results

The ST7032 driver pads short lines and writes only the changed span
of each row. Scrolling and menu updates share a 32-byte display cache.
The phase scanner skips redundant ADC programming at repeated positions
and defers the timer restart while a measurement is active. The previous
FPGA bitstream from n4syncp is reused. The n4syncm RISC-V image uses 79,620
bytes (+5,500 compared with n4syncx). No extra FPGA resources are needed for this revision.

The firmware model passed 12 rate tests including a deliberate AES edit
from 384 to 385, restoration on BACK, an interrupted CPS2 confirmation and
the automatic timeout. CPS2 timing is synthetic with replayed contrast
samples, not a physical CPS2 capture. The 25 progress increments used
27 LCD data bytes and no clears, down from 725 bytes and 25 clears.
The earlier n4syncr game regressions used three Breakers Revenge sequences. On 96
paused searches, 87 phases changed and nine were kept. All 96 moving
searches were rejected. These runs model ADC behavior digitally.

    python3 tests/neogeo_crt/run_framing_tests.py
    python3 tests/neo_tune/menu.py /path/to/n4synct.bin /tmp/menu
    python3 tests/neo_tune/bubble.py /path/to/n4syncm.bin /tmp/bubble
    python3 tests/neo_tune/pause.py /path/to/n4syncm.bin /tmp/pause
    python3 tests/neo_tune/rate.py /path/to/n4syncm.bin /tmp/rate
    python3 tests/neo_tune/lcd_traffic.py /path/to/n4syncp.bin /path/to/n4syncm.bin /tmp/lcd

Physical qualification on OSSC Classic 1.8 is pending. No firmware
release is authorized by the bench.

## Info bubble (n4syncm)

With an active RGBS source the black input overlay includes two sections.

- **NEO AUTO TUNE** shows the current phase index (00 through 31) and a
  passive hint at acquisition. On leaving the menu after a manual scan,
  the result appears once with the phase that was retained. A rejected
  moving scene shows **Unstable measures** on two lines. The retained phase
  moves to the upper left above the input while this message is displayed.
  **Phase set OK** confirms a new phase was applied in RAM. The LCD retains
  its shorter labels and the pause or BACK instructions.
  A mode change, rate rollback or loss of signal clears the pending result.
- **AES WIDE SYNC** shows **OFF** for standard or Arcade RGBS, **ON - Armed**
  when enabled without a qualified FPGA lock, **ON - Locked** on lock, or
  **ON - Recovered** while the FPGA flags a recent recovery. The row above
  reports the configured target (264p or 312p) and strategy (Fixed, Adaptive
  or Slow lock). The measured source line count is on the left. Selecting
  Adaptive does not imply the tolerance has been widened.

Both use the existing OSD timeout. The prompt and bubble changes use
the RISC-V controller and the existing OSD registers. There are no new
FPGA blocks. The normal INFO key still opens the detailed timing display.

## Earlier passive phase check (n4syncp through n4syncm)

The upper right of the black input panel shows a local phase
estimate when a supported progressive mode is acquired or reprogrammed.
It runs once when status display is enabled and no menu is active. The
displayed sample, ADC phase, sampling rate, framing and profiles stay
unchanged. Opening a menu or losing sync releases the measurement block.
Manual Neo Auto Tune retains priority.

- **Checking phase** means the measurement is in progress.
- **Auto Tune: OK** means the current sample clearly beat both neighbors.
- **Try Auto Tune!** means the same neighbor clearly beat the current sample
  on both passes. A manual scan on a paused scene may help.
- **Auto Tune: ?** means there was no clear margin. **Image moving** and
  **Low detail** indicate unreliable measurements. **Phase: N/A** indicates
  unsupported sampling, a timeout or a measurement failure.

The extra FPGA pipeline sees only the green channel. Bits 26:25 of the
controller output select the current, previous or next ADC clock for the
meter. The selector is held before each request and through capture. The
visible path is unchanged. The check requires at least three ADC clocks per
source pixel. It shares the manual mode gates below and the same eight
measurement bins. During the check the status panel holds its RGB readings.

After 100 ms of settling the CPU requests up to seven full frames in order
C, early, late, C, late, early, C. Repeated measurements of a tap must
agree within 1% in summed absolute bin differences. The minimum score is
8192. A verdict requires a margin over 6.25% on both passes. This tests
a local contrast peak only. Low contrast, periodic animation, localized
movement, analog noise or an incorrect sampling rate can mislead it.
No background scan follows. A manual sweep is still required to compare
more distant phase positions.

The first seed 11 fit used 14,403 of 15,408 LEs (+54), 399,374 memory
bits and a 71,288-byte CPU image. Worst setup +0.144 ns, hold +0.101 ns.
Breakers Revenge at MAME counts 2700, 3060 and 4320, 32 injected offsets
each, four ADC clocks per pixel, linear interpolation and no injected noise:
15 OK, 63 Try, 18 inconclusive on still frames. All 96 moving trials
returned Image moving. These counts apply to these windows only.
Hardware validation of this revision is pending.

Run the passive and manual RTL regressions with the bundled chart and
replay six OSD outcomes with the exact local image and Unicorn:

    python3 tests/neo_tune/run.py
    python3 tests/neo_tune/status.py /path/to/1.22-n4syncp.bin /tmp/panel

For the optional MAME checks run the built Vneo_tune executable with the
raw 320×224 green sequence followed by --passive or --motion.

## Manual calibration (also available in 1.22n4sync)

**Menu > Neo Auto Tune** runs one non-blocking phase scan after confirmation.
Pause on fine text, a detailed game screen or the supplied chart. The
LCD and OSD count 26 full active frames. Back or Menu cancels. No scan is
started at power-on and no scan runs in the background after completion.
A successful result updates the RAM mode table only. Saving a profile
remains a separate manual action.

Requires AV1 or AV3 RGBS, progressive, 250–320 total lines, 320 or 384
active columns and 200–288 active lines. Use a matching optimized mode.
A 304-pixel mask inside a 320-column input is fine. Generic high-resolution
sampling presets, including PAL configurations outside those limits, are
refused. Dimensions do not identify a console or prove the sampling rate.
No automatic rate, cropping, sync tolerance, Wide Sync or slow lock changes.

## Earlier green-only implementation (through n4syncm)

The reconstructed CE 1.9.6 measurement operates on triplets four clocks
apart. Its eight buckets are spatial accumulations. No CE phase choice,
channel assignment, ADC loop or rate search was recovered. The NeoOSSC
adaptation uses the selected green samples before image processing, after
H_SAMPLE_SEL. Four valid samples can span more than four ADC clocks.
Each row discards its first eight positions, then adds

    d = abs(g[x-4] - floor((g[x-8]+g[x])/2))
    if d > 32 then bins[x mod 8] += d

The 22-bit maximum is safe even at 384 × 288 and 255 per contribution.
Coordinate continuity is checked on every accepted pixel. The existing RGB
meter remains visible when SYS_CTRL bit 31 is clear. Bit 30 arms a frame,
bits 29..27 select a bin. Returned bits 30..28 indicate armed, failed,
ready. Bits 24..22 echo the bin, bits 21..0 contain its sum. A low request
must be acknowledged before rearming. During capture no external samples
are buffered and no video latency stage is added.

The original NeoOSSC controller ranks the sum of all eight bins. It scans
eight points spaced four phase units apart, reverses direction, then
repeats probes at ±2 and ±1 around the local winner. The last two captures
recheck the starting point and the winner. The firmware programs both the
TVP7002 phase and the scan selector through the existing driver. The
readback checks the TVP register, not analog PLL settling.

Conservative lab thresholds are tunable in neo_tune.h. Reject scores below
8192, repeated-bin absolute differences over 5% of the current total, or
coarse spread below 10% of the peak. Require more than 4% improvement
in both the search and final check. These thresholds are experimental.
Weak, unstable, timed-out, cancelled and invalid scans leave the stored
preset unchanged. Restoration applies only while the same input and mode
are still active. Check ADC indicates that the register readback failed.
There is no physical guarantee of recovery from an I²C fault.

## Earlier bench commands

From the repository root, use Python 3, Verilator 5, make and a C++17
compiler. The supplied original chart was captured in MAME 0.276. Rebuilding
it also needs Pillow, MAME and GNU binutils for m68k-linux-gnu. Native
MAME captures use Lua on a little-endian host.

    python3 tests/neo_tune/capture.py
    python3 tests/neo_tune/run.py --replay /tmp/phase.txt
    python3 tests/neo_tune/game.py gridlee /path/to/roms /tmp/game.g8 --start 540
    python3 tests/neo_tune/run.py /tmp/game.g8 --source /tmp/game.g8 --replay /tmp/game.txt
    python3 tests/neo_tune/cpu.py /path/to/local/lab.bin /tmp/game.txt /tmp/guest

The last step needs the existing Unicorn-based OSSC bench. Use the archive's
build instructions for the local candidate and the bundled CRT patch with the player seed-11 override.
The guest test expects a frame with enough phase information to recover
phase 11. The LUT is generated by actual RTL simulation. The guest bench
models the ADC registers and returns a completed measurement immediately.
The separate C++ test drives the asynchronous request and response path.

The original pattern runs in MAME's Genesis driver. Gridlee is available
for non-commercial use from https://www.mamedev.org/roms/gridlee/ .
Pong requires no external ROM. The game script also accepts garou with
the user's compatible BIOS and game files. No third-party game content
is included. The bridge takes 80 consecutive frames and feeds every third
frame into the 26-capture scan. The fixed screen test reuses frame one.
Gridlee is padded from 256 columns and cropped from 240 lines. Pong's
1552 samples are box-resized to 320 and cropped. Neo Geo uses native 320×224.

The blur model linearly blends adjacent pixels according to the offset
from an injected phase. Jitter, additive noise and gain flicker are digital
stimuli. The long raster cases use 4 capture clocks per pixel, 384×264,
384×312 and 512×262 totals, plus a 512×312 stress case. These feed
coordinates at the meter input, not a physical sync separator. They
exercise geometry and decimation, not a real AES PAL or CPS2 board.
The probe cannot guarantee lock, suppress all changing scenes or identify
a wrong dot clock. Cold boot, analog quality, HDMI, profiles after a
physical update and rollback to 1.22-aud still require hardware qualification.

## Art of Fighting 2 and 3 regression

Use a fresh destination for each romcheck run. It reads only the two user
sets and compares each game chip to MAME's names, lengths, CRC and SHA1.
The provided AOF3 set has the two halves of 096-c1 through 096-c6 in
reverse order. The temporary copy is written only on an exact match.
Keep the BIOS in the ROM directory alongside the checked games. Missing
alternative BIOS revisions can make a full MAME audit fail even though the
selected system boots. All 14 AOF2 and 15 AOF3 game chips matched.

    python3 tests/neo_tune/romcheck.py /path/to/roms /tmp/aof-checked
    cp /path/to/roms/neogeo.zip /tmp/aof-checked/
    python3 tests/neo_tune/game.py aof2 /tmp/aof-checked /tmp/fight.g8 --start 4320
    python3 tests/neo_tune/run.py /tmp/fight.g8 --source /tmp/fight.g8 --replay /tmp/fixed.txt
    python3 tests/neo_tune/run.py --live --source /tmp/fight.g8 --replay /tmp/live.txt
    python3 tests/neo_tune/cpu.py /path/to/local/lab.bin /tmp/fixed.txt /tmp/still-test
    python3 tests/neo_tune/cpu.py /path/to/local/lab.bin /tmp/live.txt /tmp/live-test unstable

The eight start counts were 2040, 3540, 4140 and 4320 for AOF2 and 2040,
2460, 2880 and 3540 for AOF3. Each window uses 80 frames. Only the green
channel is used. Each of the 32 target phases is tested from starting phase
0 with deterministic ±1 code noise, once on the first frame held still
and once in motion. Phase distances wrap modulo 32. The separate guest
test starts at phase 16 with a target of 11 and zero injected noise.

There were 10,303 RTL frame measurements across 512 searches. On four
paused combat images, all 116 changes were exact, and 12 starts were
already within one step. All 128 corresponding animated trials returned
Unstable. This is a conservative static-image tool. On the AOF3 title
even a frozen image gave 8 low-confidence outcomes. A slow or localized
change can pass the repeatability test. These are digital lab figures,
not measured console ADC accuracy.

## Original n4sync Cyclone IV E fit

Quartus Prime Lite 24.1, EP4CE15E22C8. The earlier compact player used
14,120 LEs, 52 M9K and 68,244 CPU bytes. The first register-array design
used 14,527 LEs. Two M9K experiments missed setup by 0.412 and 0.165 ns
respectively. The final RTL registers the subtotal before writing it and
uses the checked local coordinate to enable the vertical counter.
The final seed 7 fit used 14,381 LEs and passed setup at +0.055 ns.
A repeat fit of the same synthesis at seed 11 used 14,349 LEs and passed
setup at +0.252 ns and hold at +0.101 ns. The default compact build
selects seed 11. No timing constraint was relaxed.

The final fitted design leaves 1,059 LEs, uses 53/56 M9Ks, 399,374 RAM
bits, 20/112 multiplier elements and one PLL. The local measurement
hierarchy accounts for 306 LEs. Total design delta is +229 after packing,
including the change of seed. CPU image is 70,328 bytes, up 2,084.
The laboratory build passes container CRC and primary slot checks.
Physical qualification is pending. The test binary is kept separate from public releases.

## Breakers Revenge regression

MAME 0.276 matched all 11 game chips under the 245 prefix by CRC and
SHA1. Use the same commands as the AOF tests with driver breakrev and
start counts 2700, 3060, 4320. The order and source data are unchanged.
The selected BIOS worked although the complete catalog of optional BIOS
revisions was absent. The three windows total 192 searches and 3,573
RTL frame measurements. For the 96 static cases, 87 corrections reached
the injected phase exactly. Nine were already within one step and held.
All 96 moving trials declined the change. The seed 11 RISC-V image also
passed the 2700 capture replay, timeout, cancellation and moving rejection.
The host framing test now checks the eighth menu entry and routes it to
a marker. The compiled RISC-V test exercises the actual callback.

The LAB candidate SHA-256 is
512a2ce4db7737f24603eb51b5fc72df00a3712b1ffbc559da18788f87f55a62.
The 398,520-byte file includes a 512-byte header. The v0.2.3 RC6 JTAG
model compared seven sectors (1,792 pages) and the original profile tail.
The board is not physically qualified. Do not equate modeled results with
a successful hardware update.
