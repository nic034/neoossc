// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vvideo_bridge.h"
#include "verilated.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

struct Clock {
    uint64_t next, half_period;
    uint8_t level = 0;
    void advance() { next += half_period; level ^= 1; }
};

static uint8_t decode_video_symbol(uint16_t word) {
    uint8_t q = word;
    if (word & 0x200) q ^= 0xff;
    uint8_t result = q ^ (q << 1);
    if (!(word & 0x100)) result ^= 0xfe;
    return result;
}

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    Vvideo_bridge dut;
    std::ifstream input(argv[1]);
    uint32_t lines, interlaced;
    double field_rate;
    input >> lines >> interlaced >> field_rate;
    input >> dut.h_in >> dut.v_in >> dut.ext_in >> dut.h_out >> dut.v_out >> dut.ext_out
          >> dut.xy >> dut.crop >> dut.misc >> dut.sl >> dut.sl2 >> dut.sl3;
    if (!input) return 3;
    const uint32_t h_total_in = dut.h_in & 4095;
    const uint32_t h_skip = ((dut.ext_in >> 24) & 15) + 1;
    const uint64_t samples = h_total_in * h_skip;
    const uint64_t field_samples = samples * lines / (1 + interlaced);
    const uint32_t h_total_out = dut.h_out & 4095;
    const uint32_t v_total_out = (dut.v_out >> 9) & 2047;
    const uint32_t width = (dut.h_out >> 12) & 4095;
    const uint32_t height = (dut.v_out >> 20) & 2047;
    if (!field_samples || !h_total_out || !v_total_out || !width || !height || field_rate <= 0)
        return 3;
    const uint64_t expected = width * height;
    Clock capture{0, uint64_t(std::llround(5e11 / (field_samples * field_rate)))};
    Clock output{101, uint64_t(std::llround(5e11 / (h_total_out * v_total_out * field_rate)))};
    Clock measure{209, 18519};
    const uint64_t end = uint64_t(std::llround(10e12 / field_rate));
    const std::array<unsigned, 8> colors{0xffffff,0xffff00,0x00ffff,0x00ff00,0xff00ff,0xff0000,0x0000ff,0x101010};
    dut.pclk_in = dut.pclk_out = dut.clk27 = 0;
    dut.reset_n = 0;
    dut.tvp_vs = dut.tvp_hs = 1;
    dut.tvp_rgb = 0;
    uint64_t phase_in = 0, de_pixels = 0, nonblack = 0, symbols = 0, bad_symbols = 0, complete = 0;
    bool prior_vs = true, prior_de = false;
    unsigned prior_rgb = 0;
    std::vector<char> frame, witness;
    while (true) {
        const uint64_t t = std::min({capture.next, output.next, measure.next});
        if (t >= end) break;
        dut.reset_n = t > 1'000'000;
        if (t == capture.next) {
            capture.advance();
            dut.pclk_in = capture.level;
            if (!capture.level) {
                const uint64_t x = phase_in % samples;
                dut.tvp_hs = x >= 57 * h_skip;
                dut.tvp_vs = phase_in % field_samples >= 3 * samples;
                dut.tvp_rgb = colors[std::min<uint64_t>(7, (x * 8) / samples)];
                ++phase_in;
            }
        }
        const bool output_edge = t == output.next;
        if (output_edge) {
            output.advance();
            dut.pclk_out = output.level;
        }
        if (t == measure.next) {
            measure.advance();
            dut.clk27 = measure.level;
        }
        dut.eval();
        if (!output_edge || !output.level || t < end / 2) continue;
        if (prior_de) {
            ++symbols;
            const unsigned r = decode_video_symbol((dut.tmds >> 20) & 1023);
            const unsigned g = decode_video_symbol((dut.tmds >> 10) & 1023);
            const unsigned b = decode_video_symbol(dut.tmds & 1023);
            bad_symbols += ((r << 16) | (g << 8) | b) != prior_rgb;
        }
        if (prior_vs && !dut.vs) {
            if (de_pixels == expected) {
                ++complete;
                witness = frame;
            }
            de_pixels = 0;
            frame.clear();
        }
        if (dut.de) {
            ++de_pixels;
            nonblack += dut.rgb != 0;
            frame.push_back(char(dut.rgb >> 16));
            frame.push_back(char(dut.rgb >> 8));
            frame.push_back(char(dut.rgb));
        }
        prior_de = dut.de;
        prior_rgb = dut.rgb;
        prior_vs = dut.vs;
    }
    std::cout << "sync=" << unsigned(dut.sync) << " input_lines=" << dut.input_lines
              << " interlaced=" << unsigned(dut.interlaced) << " field_clocks=" << dut.field_clocks
              << " output=" << width << 'x' << height << " complete_frames=" << complete
              << " nonblack=" << nonblack << " tmds_pixels=" << symbols << " tmds_errors=" << bad_symbols << '\n';
    if (!dut.sync || dut.input_lines != lines || dut.interlaced != interlaced ||
        !complete || !nonblack || !symbols || bad_symbols) return 1;
    std::ofstream picture(argv[2], std::ios::binary);
    picture << "P6\n" << width << ' ' << height << "\n255\n";
    picture.write(witness.data(), witness.size());
    return !picture;
}
