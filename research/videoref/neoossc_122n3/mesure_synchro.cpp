// SPDX-License-Identifier: GPL-3.0-or-later
// Stimuli at the FPGA input, after the TVP7002. All edges are synthetic.
#include "Vtvp7002_frontend.h"
#include <array>
#include <cstdint>
#include <cstdio>
#include <map>

constexpr int pixels_per_line = 384;
constexpr int lines_per_frame = 264;
constexpr int frame_pixels = pixels_per_line * lines_per_frame;
constexpr int pixel_period_ps = 165509;
constexpr int measure_half_ps = 18518;
constexpr int first_observed_frame = 10;
constexpr int observed_frames = 12;

static bool horizontal_sync(int pattern, int line, int x) {
    if (pattern == 2 && line == 3) return true;
    if (pattern == 3 && line == 60) return true;
    if (pattern == 4 && line == 60 && 308 <= x && x < 311) return false;
    if (pattern == 5 && line == 3 && 308 <= x && x < 311) return false;
    return x >= 28;
}

int main() {
    constexpr std::array<const char*, 6> names = {
        "clean", "vsync_phase_90px", "missing_hsync_vblank", "missing_hsync_active",
        "late_hsync_glitch_active", "late_hsync_glitch_vblank",
    };
    for (int test = 0; test < int(names.size()); ++test) {
        Vtvp7002_frontend dut;
        dut.reset_n = 0;
        dut.PCLK_i = dut.CLK_MEAS_i = 0;
        dut.R_i = dut.G_i = dut.B_i = dut.lumacode_data = dut.misc_config = 0;
        dut.HS_i = dut.VS_i = dut.HSYNC_i = dut.VSYNC_i = 1;
        dut.DE_i = dut.FID_i = dut.sogref_update_i = 0;
        dut.vsync_i_type = 0;
        dut.hv_in_config = (28u << 24) | (320u << 12) | 384u;
        dut.hv_in_config2 = (224u << 20) | (264u << 9) | 28u;
        dut.hv_in_config3 = (36u << 13) | (16u << 4) | 8u;
        dut.eval();
        uint64_t next_pixel = 0;
        uint64_t next_measure = 9000;
        std::map<unsigned, unsigned> line_counts;
        int pixel = -1;
        int interlaced = 0, unlocked = 0, sampled = 0;
        while (pixel < (first_observed_frame + observed_frames) * frame_pixels) {
            if (next_pixel <= next_measure) {
                const bool rise = !dut.PCLK_i;
                dut.PCLK_i = rise;
                if (rise) {
                    ++pixel;
                    const int pos = pixel % frame_pixels;
                    const int line = pos / pixels_per_line;
                    const int x = pos % pixels_per_line;
                    const bool hs = horizontal_sync(test, line, x);
                    const int vs_phase = test == 1 ? 90 : 1;
                    const bool vs = (pos + frame_pixels - vs_phase) % frame_pixels >= 8 * pixels_per_line;
                    dut.sogref_update_i = dut.HS_i && !hs;
                    dut.HS_i = dut.HSYNC_i = hs;
                    dut.VS_i = dut.VSYNC_i = vs;
                    if (pixel >= 32) dut.reset_n = 1;
                    if (pixel >= first_observed_frame * frame_pixels &&
                        pixel < (first_observed_frame + observed_frames) * frame_pixels &&
                        pos == 132 * pixels_per_line) {
                        ++line_counts[dut.vtotal];
                        interlaced += dut.interlace_flag;
                        unlocked += !dut.sync_active;
                        ++sampled;
                    }
                }
                next_pixel += rise ? pixel_period_ps / 2 : (pixel_period_ps + 1) / 2;
            } else {
                dut.CLK_MEAS_i = !dut.CLK_MEAS_i;
                next_measure += measure_half_ps;
            }
            dut.eval();
        }
        if (sampled != observed_frames) return 2;
        std::printf("%s,%d,%d,%d", names[test], sampled, interlaced, unlocked);
        for (auto [lines, count] : line_counts) std::printf(",%u:%u", lines, count);
        std::printf("\n");
        if (test == 0 && (line_counts.size() != 1 || !line_counts.count(264) || interlaced || unlocked))
            return 3;
        dut.final();
    }
}
