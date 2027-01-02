# NeoOSSC

## Project goal

NeoOSSC is a firmware for **OSSC Classic PCB 1.8.x**, targeting the Cyclone IV
EP4CE15E22C8 on the reference Bitfunx board. It focuses on stable acquisition of
progressive Neo Geo AES, MVS and arcade signals, with pixel-aligned capture,
CRT-style rendering and diagnostics that help locate sync problems.
**1.22-n4hdr3** is the latest published firmware on `main` (2027-01-02).
The full Cyclone IV FPGA and RISC-V build and digital regression tests passed.
Physical cold boot, analog lock, HDMI playback, profile migration and return to
stock 1.22-aud still require board qualification.

## Latest firmware — 1.22-n4hdr3

**[Download the PCB 1.8 BIN](firmware/2027-01-02_NeoOSSC_1.22-n4hdr3_PCB18.bin?raw=1)** ·
[SHA-256](firmware/2027-01-02_NeoOSSC_1.22-n4hdr3_PCB18.bin.sha256) ·
[Build and regression evidence](firmware/n4hdr3-evidence/README.md) ·
[All firmware versions](firmware/README.md) ·
[Documentation](docs/README.md)

The BIN is 432,932 bytes; the exact previously tested candidate was promoted
without altering its contents. Quartus Fitter: 14,835 / 15,408 LEs (96.28%),
53 / 56 M9Ks, worst setup/hold slack +0.117 / +0.101 ns. No compilation
errors (332 warnings). HLG/PQ/SDR signaling, manual HDMI/ADC compatibility
options, Generic 4:3 AES Line3x, a single N4 diagnostic QR and the enlarged
Delta Island screensaver are included. This is the latest published
laboratory build, **not a hardware-qualified stable release**.
[Stock OSSC v1.22](https://github.com/marqs85/ossc/tree/v1.22) ·
[Physical qualification](docs/OSSC18_FW122_QUALIFICATION.md)


## Credits and licensing

NeoOSSC builds on the original OSSC firmware by marqs and the upstream
contributors. The project uses the **GNU General Public License v3.0 (GPL-3.0)**.
The license text is identical to the one in OSSC v1.22.
[NeoOSSC license](LICENSE) · [OSSC v1.22 license](https://github.com/marqs85/ossc/blob/v1.22/LICENSE)

The design of input sync and sampling features in NeoOSSC drew inspiration
from the behavior of the RetroTINK-4K and RetroTINK-4K CE, including wide sync
tolerance and gradual lock acquisition. Thanks to Mike Chi for creating
RetroTINK and advancing retro video processing.
[RetroTINK-4K](https://www.retrotink.com/product-page/retrotink-4k) · [RetroTINK-4K CE](https://www.retrotink.com/product-page/retrotink-4k-ce) · [About Mike Chi](https://www.retrotink.com/about)

NeoOSSC is an independent project. The RetroTINK name and product marks
belong to their respective owners. Third-party components retain the license
terms and copyright notices included with their sources.

## New features and technical impact vs. stock v1.22

### Input acquisition

| Signal or setting | Stock OSSC v1.22 | NeoOSSC 1.22-n4hdr3 | In practice |
|---|---|---|---|
| **Neo Geo AES NTSC and MVS** | Standard sync detector and timing presets, with manual sampling controls. | **AES wide sync** is the fresh-profile default on AV1 SCART and AV3 RGBS. The optimized Neo Geo mode uses a 384-pixel line total before ADC oversampling and captures 320 × 224 active pixels. Default Line2x produces 640 × 448 at the source rate, about **59.60 Hz** for the modeled AES NTSC and **59.19 Hz** for the modeled MVS. | More tolerant of irregular sync, with Neo Geo sampling set automatically. |
| **Neo Wide Sync** | Standard sync detection with manual H-sync tolerance. |  Filters spurious sync pulses and can bridge one missing H-sync pulse. | Helps AES and MVS stay locked through brief sync disturbances. |
| **PAL 288p / 312 total lines** | Standard PAL timing and scaling. | **AES PAL wide** explicitly selects the 312-line reference. Generic PAL retains the 720 × 576 Line2x raster verified against stock. | A dedicated sync preset for 312-line PAL sources. |
| **Other progressive arcade RGBS** | General-purpose sync detector and mode selection. | **Arcade RGBS** selects stock sync tolerance and coast and bypasses the Neo Geo sampling override. This avoids applying 320-column sampling to nearby cadences such as 262-line CPS2. | Use normal arcade sampling even when the signal timing is close to Neo Geo. |
| **YPbPr and sync-on-green** | YPbPr on AV1, AV2 and AV3, with selectable Rec.601, Rec.709 or Auto. RGsB on all three inputs. | Progressive YPbPr remains available on all three inputs, with **Auto** as the fresh-profile matrix setting. Progressive RGsB is available on AV2. These routes use the ordinary detector and bypass RGBS-specific digital recovery and tuning. | Component color conversion is selected automatically on fresh profiles. |
| **Interlaced and additional RGB routes** | Interlaced input processing and separate RGBHV on AV3. | Confirmed 480i, 576i and HD interlaced signals return to the test pattern with **Progressive only**. AV3 RGBHV and AV1/AV3 RGsB are outside the current input set. | A clear warning when the source switches to interlaced video. |

Stock starts at **6 / 1 / 0** for TVP7002 H-sync tolerance, pre-coast and
post-coast. **Arcade RGBS** uses those values, **AES standard** uses **65 / 3 / 3**
with ordinary detection, and the two **Wide** presets start at **96 / 3 / 3**.
The FPGA qualifies the selected cadence against 27 MHz, rejects early sync
edges and can bridge one missing H pulse during qualified capture. The ordinary
detector continues in parallel and the selected analog settings apply to the
profile. **Fixed** holds the configured tolerance.
**Adaptive** can step to 104 and 112 on qualifying signals and step back in
quiet lock. **Slow + adaptive** waits for five vertical periods instead of two.
Manual tolerance and coast settings take priority over automatic changes.
[Wide Sync](docs/AES_WIDE_SYNC.md) · [Arcade presets](docs/NEO_ARCADE.md)

The controller rejects incomplete field measurements before configuring the
sampling clock and filters brief false interlace indications on an established
progressive input. The inherited mode table can still select unsuitable geometry
for an unusual source. A modeled Midway T-Unit at **54.71 Hz and 289 total lines**
acquires input timing, then selects the generic 288p Line2x geometry, which can
truncate the picture. The display also needs to accept the source cadence.
[Mode selector](software/sys_controller/src/video_modes.c) · [T-Unit reference timing](https://github.com/mamedev/mame/blob/master/src/mame/williams/midtunit.cpp#L606-L630)

### Sampling, HDMI and picture

| Feature | Technical difference from stock | In practice |
|---|---|---|
| **Neo Auto Tune** | Adds measured phase selection to the manual phase and timing controls. A passive check compares nearby RGB samples while holding the displayed phase fixed. A confirmed manual scan uses a still, detailed scene and can update the phase in RAM. The optional **AES 384+Phase** and **CPS2 512+Phase** actions also stage the corresponding horizontal sampling total. These change where pixels are sampled, with acceptance and profile saving controlled by the user. | Let the OSSC measure and suggest a sharper sampling phase. It never enables, tests or recommends HPLL2x. |
| **Gen Lock Line2x** | Stock line multiplication already follows the input and resynchronizes outside its frame window. NeoOSSC adds an opt-in phase trim under **Advanced → HDMI output** for **240p/288p RGBS Line2x** with sufficient blanking. Consistent small errors can shorten or lengthen the last blank line by eight pixel clocks using the existing two line buffers. It preserves the active raster, nominal refresh rate and input lock settings. Large errors still use the standard resync. | Can reduce HDMI dropouts caused by small timing shifts. |
| **Resolution and framing** | Adds five-second **Resolution** trials on the **LM** key, with rollback on timeout, cancellation or loss of input. The 320/304-pixel visible area, 480p screen fit, position, edge crop and alignment grid control which captured pixels are shown. The 480p layout can place all 448 doubled game lines inside a 480-line raster. Live crop and position changes within that raster preserve pixel scale and ADC settings. | Try output modes with automatic rollback, then position or crop the picture. |
| **CRT rendering and color** | Builds on stock scanlines and masks with Neo Geo layout and quick-look presets, arcade beam, grille, slot and shadow masks, RGB/BGR stripes, mask A/B, gamma, digital levels and horizontal softening. These change the rendered pixels after capture. Gain, clamp and analog filters operate on the input side. | Change the look of the picture without retuning the source. |
| **HDMI signaling** | **HDMI HDR flag** offers Off (SDR), HLG (HDR compat, default, stock 1.22 flag) or PQ compat (HDR); the selection is saved in a new profile item. HLG and PQ only signal the display: the picture remains SDR and the InfoFrame uses zeroed mastering fields. HDMI stays at the source-locked rate. **Full TX setup** and **Allow TVP HPLL2x** are optional compatibility settings, both Off by default; their previous profile values are retained. The firmware also offers **YCbCr matrix** Auto/BT.601/BT.709 under **Advanced → HDMI output**, aligning the IT6613 matrix with its AVI InfoFrame. | Choose HDR signaling and output colorimetry; test compatibility settings independently. |

The compact player drops stock Lumacode, reverse LPF, black-frame insertion,
alternating scanlines, latency testing and Panasonic Hack. [Sampling and framing](docs/NEO_AUTO_TUNE.md) · [Gen Lock and other changes](docs/NEO_SYNCU_LAB.md#other-changes-relative-to-stock)

### Diagnostics, audio and maintenance

| Feature | Technical difference from stock | In practice |
|---|---|---|
| **Acquisition overlay** | Fresh settings select AV1 SCART and show the FPGA test pattern until lock. The input panel estimates RGB swing from the active pixels and reports sync lock and pulse width. A passive phase warning can appear once per boot. | See when the signal locks and get a quick estimate of RGB levels. |
| **Diagnostics** | **Signal Check** observes live video for 5, 30 or 60 seconds and distinguishes input loss from a Wide Sync recovery. Its single N4 QR includes input counters, settings, output timings, HDR and HPLL2x parameters and HDMI/TV EDID fields with a five-page LCD fallback; the offline decoder still reads N2 and N3. **Infos** under **Diagnostics** has five pages for AV1/SCART, sync quality, HDMI/EDID, system/audio and credits. It separates live measurements, configured output settings and display-advertised capabilities. **System / Audio** shows Quartus-derived free logic elements as a count and percentage. | Compare input sync with the output mode and capabilities advertised by the TV. The QR does not measure a TV-side HDMI interruption. |
| **Audio and interface** | Adds an optional relative L/R level overlay for AV1 using an **AV1 OUT → AV3 IN** patch on the supported wiring. It samples before HDMI audio processing. The English Delta Island menu, LCD identity and idle saver are presentation changes. The saver draws over the test pattern without changing its timing. | See whether both audio channels are active and navigate the grouped settings. |
| **Profiles and firmware updates** | Adds **Boot last save**, on by default, plus flash/SD profile validation and per-mode phase confirmation. Identical internal saves can skip an erase. The SD updater checks the whole image and slot before confirmation, shows erase/write/verify progress, and requires a matching flash readback CRC before rebooting. | Start with your last saved settings and verify updates before rebooting. |

[Signal Check](docs/SYNC_DIAGNOSTICS.md) · [Acquisition meter](docs/AES_ACQUISITION_METER.md) · [SD update checks](docs/SD_UPDATE_SAFETY.md)

## Display and HDMI compatibility

- **Picture → Screen size → Line multiply → Line3x sampling**: AES optimized (default) keeps the 320-column AES sampling; Generic 4:3 uses the stock 1.22 generic Line3x path. Other multipliers and arcade modes are unchanged. Changing this option while using Line3x starts a timed output trial; confirm with OK or it restores the prior selection.
- **Advanced → HDMI output**: RGB/YCbCr444/DVI, YCbCr matrix Auto/BT.601/BT.709, HLG HDR flag by default (SDR and PQ alternatives), Full TX setup Off by default.
- **Advanced → Sync filters → Allow TVP HPLL2x**: Off by default, manually selectable; Neo Auto Tune does not test or recommend it.
- The moving Delta Island screensaver logo is now 96×96 at 480p and 192×192 at 720p and above. Its delay remains 60 seconds; the main-menu badge is unchanged.

See [firmware build and qualification status](firmware/README.md), the [n4hdr3 build and test report](firmware/n4hdr3-evidence/README.md), and [actual emulated menus](docs/images/n4hdr3/). For the reported Philips 50PUS8545/12, see the [stock 1.22 settings comparison and HDMI test procedure](docs/HDMI_COMPATIBILITY.md).

## Changelog

| Firmware | Additions and fixes |
|---|---|
| **1.22-n4hdr3** | Adds three-times-larger moving Delta Island idle logo, preserving movement boundaries and preventing a timer-wrap interruption. Includes n4hdr2. Build/hardware qualification status is tracked in the firmware folder. |
| **1.22-n4hdr2** | Adds **Picture → Screen size → Line multiply → Line3x sampling**: AES optimized (default) or Generic 4:3, with a timed rollback. Applies only to AES Line3x. |
| **1.22-n4hdr1** | HLG HDR signaling by default, optional PQ or SDR, manual Full TX setup and TVP HPLL2x (both default Off), single enhanced N4 QR, I2C/EDID guards. |
| **1.22-n4syncv** | Test candidate: combines the YCbCr BT.601/BT.709 matrix correction with an N3 diagnostic QR, EDID YCbCr444/422 indicators, offline decoder and scan procedure. |
| **1.22-n4syncu** | Added the Delta Island interface, phase reminder, progressive component and AV2 RGsB routes, AV1 audio meter, last-save startup and 480p framing. Fixed vertical crop/placement and invalid SCART timing. Added SD preflight and flash readback checks, five **Infos** pages, fitter headroom and **Gen Lock Line2x**. |
| **1.22-n4synct** | Added RGB contrast measurement and the five-second **LM / Resolution** trial. |
| **1.22-n4syncm** | Put Wide Sync and Auto Tune on the home menu. Added 5/30/60-second Signal Check with a summary and QR/LCD export, plus explicit AES and CPS2 tuning presets. |
| **1.22-n4syncp** | Added the passive adjacent-sample phase check to the acquisition panel. |
| **1.22-n4sync** | Added the manual Neo Auto Tune phase scan and compact progressive arcade support. Established the **Progressive only** fallback. |
| **1.22n3aesw** | Enabled digital AES cadence recovery by default, added the 480p acquisition card and guided QR diagnostics, and corrected PAL/525i field tracking in that revision. |
| **1.22n3aes** | Added the optimized 384-sample Neo Geo timing, AES input controls and temporary RGB acquisition readout. |
| **1.22n3r** | Restored the Neo Geo CRT controls and RGB ADC measurement. Pipelined CRT effects and aligned pixel, sync and data-enable timing for the FPGA fit. |
| **1.22n3** | Added AV1 startup, the English menu, the retro acquisition OSD and an SD image compatibility check in the bench. |
