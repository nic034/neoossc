// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vvideo_bridge.h"
#include "verilated.h"
#include "../video_integrated_rtl/coordinate_oracle.h"
#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <string_view>
#include <vector>

namespace {
constexpr int64_t columns = 384, rows = 264, oversample = 4;
constexpr int64_t samples_per_line = columns * oversample;
constexpr int64_t samples_per_frame = samples_per_line * rows;
constexpr unsigned output_width = 640, output_height = 448;
constexpr unsigned output_lines = 528;

struct Clock {
    uint64_t next, half_period;
    bool high = false;
    bool toggle(uint64_t now)
    {
        if (next != now) return false;
        next += half_period;
        return high = !high;
    }
};

struct Pattern {
    const char* name;
    int v_even, v_odd;
    int sog_phase = 0, odd_sog_shift = 0, odd_echo = -1;
    bool skip_odd_sog = false;
};

void drive_pixel(Vvideo_bridge& dut, int64_t sample, const Pattern& pattern)
{
    const int64_t frame = sample / samples_per_frame;
    const unsigned y = (sample / samples_per_line) % rows;
    const int x = (sample / oversample) % columns;
    const auto v_pulse = [&](int64_t field) {
        const int phase = (field & 1) ? pattern.v_odd : pattern.v_even;
        const int64_t v = field * samples_per_frame + phase * oversample;
        return sample >= v && sample < v + 3 * samples_per_line;
    };
    dut.tvp_vs = !(v_pulse(frame - 1) || v_pulse(frame) || v_pulse(frame + 1));
    dut.tvp_hs = x >= 28;
    const bool disturbed = (frame & 1) && y == 0;
    const int start = pattern.sog_phase + (disturbed ? pattern.odd_sog_shift : 0);
    const int phase = (x + columns - start) % columns;
    const bool echo = disturbed && pattern.odd_echo >= 0 &&
                      x >= pattern.odd_echo && x < pattern.odd_echo + 8;
    dut.tvp_sog = !echo && (phase >= 28 || (disturbed && pattern.skip_odd_sog));
    dut.tvp_rgb = neoossc::encode_position(x, y);
}

uint8_t decode_symbol(uint16_t word)
{
    const uint8_t q = (word & 0x200) ? (word ^ 255) : word;
    return (q ^ (q << 1)) ^ ((word & 0x100) ? 0 : 254);
}

struct Output {
    unsigned height;
    std::vector<uint32_t> current, first;
    unsigned complete = 0, raster_errors = 0, shifted = 0, tmds_errors = 0;
    uint64_t decoded = 0, active_lines = 0, horizontal_edges = 0;
    unsigned line_pixels = 0;
    bool armed = false;
    bool have_previous = false;
    bool old_vs = true, old_hs = true, old_de = false;
    uint32_t old_rgb = 0;

    void observe(const Vvideo_bridge& dut)
    {
        // Observation can start in the middle of VSYNC. Only a sampled
        // high-to-low transition is the beginning of a complete frame.
        if (!have_previous) {
            old_vs = dut.vs;
            old_hs = dut.hs;
            have_previous = true;
        }
        if (armed && old_de) {
            const unsigned rgb = (unsigned(decode_symbol(dut.tmds >> 20)) << 16) |
                                 (unsigned(decode_symbol((dut.tmds >> 10) & 1023)) << 8) |
                                  unsigned(decode_symbol(dut.tmds & 1023));
            tmds_errors += rgb != old_rgb;
            ++decoded;
        }
        if (old_vs && !dut.vs) {
            if (armed) {
                ++complete;
                raster_errors += current.size() != output_width * height ||
                                 active_lines != height || horizontal_edges != output_lines;
                if (first.empty()) first = current;
                else shifted += current != first;
            }
            armed = true;
            current.clear();
            active_lines = horizontal_edges = 0;
        }
        if (armed) {
            horizontal_edges += old_hs && !dut.hs;
            if (dut.de) {
                ++line_pixels;
                current.push_back(dut.rgb);
            } else if (old_de && line_pixels) {
                raster_errors += line_pixels != output_width;
                ++active_lines;
                line_pixels = 0;
            }
        }
        old_vs = dut.vs;
        old_hs = dut.hs;
        old_de = dut.de;
        old_rgb = dut.rgb;
    }
};

struct Trial {
    std::vector<uint32_t> image;
    unsigned capture_intervals = 0, bad_intervals = 0, output_frames = 0;
    unsigned bad_rasters = 0, image_changes = 0, resyncs = 0, symbol_mismatches = 0;
    uint64_t symbols = 0;
    bool lock_lost = false;
};

bool has_line2x_coordinates(const std::vector<uint32_t>& image)
{
    if (image.size() != output_width * output_height) return false;
    const auto at = [&](unsigned x, unsigned y, neoossc::Position& source) {
        return neoossc::decode_position(image[y * output_width + x], source);
    };
    // Ignore the outermost two pixel/line pairs. In the remaining raster,
    // every displacement of two output samples must advance one source sample.
    for (unsigned y = 4; y < output_height - 4; ++y) {
        for (unsigned x = 4; x < output_width - 4; ++x) {
            neoossc::Position source, right, below;
            if (!at(x, y, source) || !at(x+2, y, right) || !at(x, y+2, below) ||
                right.x != source.x+1 || right.y != source.y ||
                below.x != source.x || below.y != source.y+1)
                return false;
        }
    }
    return true;
}

struct Framing {
    int x, y;
    unsigned left, right, top, bottom;
};

Trial run(const Pattern& pattern, unsigned clock_hz, unsigned output_phase, bool wide,
          const Framing* frame = nullptr)
{
    Vvideo_bridge dut;
    // Neo Geo Line2x configuration recorded by the 1.22-class CPU bench
    // for the 384 x 264 RGBS raster. Four ADC samples per source pixel.
    dut.h_in = 471073152;
    dut.v_in = 234881052;
    dut.ext_in = 587456771;
    dut.h_out = 942146304;
    dut.v_out = 470032440;
    dut.ext_out = 518;
    dut.xy = 1835648;
    dut.crop = 285212672;
    dut.misc = 196616;
    dut.sl = 2147483648u;
    dut.sl2 = 0;
    dut.sl3 = 2359296;
    if (frame) {
        const int offset = frame->x + frame->left;
        const unsigned skip = (frame->left + std::max(-offset, 0)) / 2;
        const int start = (int(output_lines) + frame->y - 16) % output_lines;
        dut.v_out = (dut.v_out & ~(511u | (2047u << 20))) | 56u | (480u << 20);
        dut.ext_out = 6u | (16u << 4) | (unsigned(start) << 13);
        dut.xy = (output_width - frame->left - frame->right) |
                 ((output_height - frame->top - frame->bottom) << 12) |
                 ((unsigned(frame->y + frame->top) & 511u) << 23);
        dut.crop |= (unsigned(offset) & 1023u) | (skip << 10);
        dut.misc |= (unsigned(frame->y) & 255u) << 7;
    }
    dut.pclk_in = dut.pclk_out = dut.clk27 = 0;
    dut.aes_wide = wide;
    dut.reset_n = 0;
    drive_pixel(dut, 0, pattern);
    dut.eval();

    // Read clock is frequency-locked 1:1 to the ADC clock in this fixture.
    // The model supplies separate edges, with no phase drift or analog PLL.
    const uint64_t half = (500'000'000'000ull + clock_hz / 2) / clock_hz;
    Clock capture{317, half}, output{317 + half * output_phase / 8, half}, measure{29, 18519};
    int64_t n = 0;
    bool previous_frame = false, previous_h = true, previous_resync = false;
    bool capture_started = false;
    unsigned capture_lines = 0;
    Trial result;
    Output observed{frame ? 480u : output_height};
    while (n < 13 * samples_per_frame) {
        const uint64_t time = std::min({capture.next, output.next, measure.next});
        dut.reset_n = time > 1'000'000;
        const bool capture_edge = time == capture.next;
        const bool sample_rise = capture.toggle(time);
        const bool output_rise = output.toggle(time);
        measure.toggle(time);
        if (capture_edge && !sample_rise)
            drive_pixel(dut, n, pattern);
        dut.pclk_in = capture.high;
        dut.pclk_out = output.high;
        dut.clk27 = measure.high;
        dut.eval();

        if (n >= 7 * samples_per_frame) {
            result.lock_lost |= wide && (!dut.wide_locked || dut.interlaced || dut.input_lines != rows);
            if (sample_rise) {
                capture_lines += previous_h && !dut.cap_hs;
                if (!previous_frame && dut.frame_change) {
                    if (capture_started) {
                        ++result.capture_intervals;
                        result.bad_intervals += capture_lines != rows;
                    }
                    capture_started = true;
                    capture_lines = 0;
                }
                previous_h = dut.cap_hs;
                previous_frame = dut.frame_change;
            }
            if (output_rise) {
                result.resyncs += !previous_resync && dut.resync;
                previous_resync = dut.resync;
                observed.observe(dut);
            }
        }
        n += sample_rise;
    }
    result.image = std::move(observed.first);
    result.output_frames = observed.complete;
    result.bad_rasters = observed.raster_errors;
    result.image_changes = observed.shifted;
    result.symbol_mismatches = observed.tmds_errors;
    result.symbols = observed.decoded;
    return result;
}

bool check_framing(const Pattern& clean)
{
    const auto reference = run(clean, 24'000'000, 4, true);
    if (!has_line2x_coordinates(reference.image)) return false;
    bool passed = true;
    for (const Framing cfg : {Framing{0,16,0,0,0,0}, {0,8,0,0,0,0}, {0,0,0,0,0,0},
                              {-12,22,4,8,6,10}, {14,-10,8,6,4,12}, {0,40,0,0,0,0}}) {
        const auto result = run(clean, 24'000'000, 4, true, &cfg);
        unsigned differences = 0;
        if (result.image.size() != output_width * 480) return false;
        for (int y = 0; y < 480; ++y) {
            for (int x = 0; x < int(output_width); ++x) {
                const int sx = x - cfg.x, sy = y - cfg.y;
                const bool visible = sx >= int(cfg.left) && sx < int(output_width - cfg.right) &&
                                     sy >= int(cfg.top) && sy < int(output_height - cfg.bottom);
                const auto expected = visible ? reference.image[sy*output_width + sx] : 0;
                differences += expected != result.image[y*output_width + x];
            }
        }
        std::cout << "480p framing x=" << cfg.x << " y=" << cfg.y
                  << " different_pixels=" << differences << " raster_errors=" << result.bad_rasters
                  << " changed_images=" << result.image_changes << " resyncs=" << result.resyncs
                  << " TMDS_errors=" << result.symbol_mismatches << std::endl;
        passed &= !differences && !result.bad_rasters && !result.image_changes && !result.symbol_mismatches;
    }
    return passed;
}
}

int main(int argc, char** argv)
{
    Verilated::commandArgs(argc, argv);
    const bool diagnostic = argc > 1 && std::string_view(argv[1]) == "--diagnostic";
    const std::array<Pattern, 7> patterns{{
        {"clean", 220, 220},
        {"SOG echo", 220, 220, 0, 0, 160},
        {"SOG shift near V", 220, 220, 86, 20},
        {"missing SOG pulse", 220, 220, 118, 0, -1, true},
        {"V across H", -8, 8},
        {"V just across H", -1, 0},
        {"V in last part of H", -32, -16}
    }};
    bool passed = check_framing(patterns.front());
    if (argc > 1 && std::string_view(argv[1]) == "--framing") return passed ? 0 : 1;
    for (const unsigned frequency : {24'000'000u, 24'167'828u}) {
        for (const unsigned phase : {4u, 12u}) {
            std::vector<uint32_t> reference;
            for (const auto& pattern : patterns) {
                const auto r = run(pattern, frequency, phase, true);
                if (reference.empty()) reference = r.image;
                const bool same_image = r.image == reference;
                const bool coordinates = has_line2x_coordinates(r.image);
                std::cout << frequency << " Hz phase=" << phase << "/16 " << pattern.name
                          << " cap_intervals=" << r.capture_intervals
                          << " cap_errors=" << r.bad_intervals
                          << " output_frames=" << r.output_frames
                          << " raster_errors=" << r.bad_rasters
                          << " changed_images=" << r.image_changes
                          << " clean_match=" << same_image
                          << " source_coordinates=" << coordinates
                          << " resync=" << r.resyncs
                          << " lock_lost=" << r.lock_lost
                          << " TMDS_pixels=" << r.symbols
                          << " TMDS_errors=" << r.symbol_mismatches << std::endl;
                passed &= r.capture_intervals >= 5 && !r.bad_intervals && r.output_frames >= 4 &&
                          !r.bad_rasters && !r.image_changes && same_image && coordinates && !r.resyncs &&
                          !r.lock_lost && r.symbols >= 4 * output_width * output_height && !r.symbol_mismatches;
            }
        }
    }
    return passed || diagnostic ? 0 : 1;
}
