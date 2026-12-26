# NeoOSSC 1.22-n4syncu LAB candidate, 2026-12-26

Target: OSSC Classic PCB 1.8, Cyclone IV EP4CE15E22C8, official 1.22-aud
baseline. This is a LAB candidate for board testing, not a qualified release.

The [BIN](20261226-182133Z_NeoOSSC_1.22-n4syncu_PCB18_candidat.bin)
contains the Delta Island idle saver (on by default after 60 seconds without
signal or on the idle test pattern), HDMI/EDID diagnostic page, Arcade beam
look, and SCART field-count/LPF guards. The existing PQ signal test is not a
complete HDR10 output mode.

SHA-256: `3e31bed9d3a8b3b4e7b2a19d761eeea6bdfaf681ca2d809b46825bce0f8d4884`.
File size: 422,848 bytes, including the 512-byte update header. The
read-only update-image check accepted the 1.22 primary-slot container.

Quartus Lite 24.1, seed 17: 14,906/15,408 logic elements, 53/56 M9Ks,
setup slack +0.068 ns, hold slack +0.101 ns. The linked RISC-V boot/menu
simulation, pixel-level video RTL tests, OSD alert/logo tests and EDID parser
tests passed. See [build.json](build.json), [fit summary](ossc.fit.summary),
and [TimeQuest summary](ossc.sta.summary).

Cold boot, analog SCART acquisition, HDMI output, profile migration and return
to the official 1.22-aud image still require qualification on the actual board.
Keep the tested backup and official image available. Use HDMI RGB444 for color
checks: YCbCr444 HD output still selects the BT.601 matrix. On CPS2, select
Arcade RGBS before judging the sampling and framing.
