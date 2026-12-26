// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vvideo_bridge.h"
#include "verilated.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <string>
#include <string_view>

namespace {

struct Mode {
    const char* name;
    unsigned lines;
    double field_rate;
    bool interlace;
    std::array<uint32_t, 6> timing;
    uint32_t xy, crop;
};

// The six timing words and crop come from the OSSC CPU/raster qualification
// vectors. PAL 625i and NTSC 525i use the default progressive bob output.
constexpr Mode aes{"AES", 264, 6'000'000.0 / (384 * 264), false,
    {0x1c140180, 0x0e00001c, 0x2303e103, 0x38280300, 0x1c042038, 0x206},
    0x001c0280, 0x11000000};
constexpr Mode pal_progressive{"PAL-288p", 312, 50, false,
    {0x3f2d0360, 0x12000045, 0x11044133, 0x3f2d0360, 0x2404e045, 0x266},
    0x002402d0, 0x10000000};
constexpr Mode pal_interlaced{"PAL-625i", 625, 50, true,
    {0x3f2d0360, 0x92000045, 0x11044133, 0x3f2d0360, 0x2404e245, 0x266},
    0x002402d0, 0x10000000};
constexpr Mode pal_passthrough{"PAL-625i-passthrough", 625, 50, true,
    {0x3f2d0360, 0x92000045, 0x11044133, 0x7e5a06c0, 0x9204e28a, 0x133},
    0x001205a0, 0x01000000};
constexpr Mode ntsc_interlaced{"NTSC-525i", 525, 59.94, true,
    {0x3e2d035a, 0x8f000039, 0x1103c0f3, 0x3e2d035a, 0x1e041a39, 0x1e6},
    0x001e02d0, 0x10000000};

struct Clock {
    uint64_t next, half_period;
    bool high = false;
    bool advance(uint64_t at)
    {
        if (next != at) return false;
        next += half_period;
        return high = !high;
    }
};

struct Raster {
    unsigned width, height, lines, line_clocks;
    unsigned frames = 0, raster_errors = 0, no_active = 0;
    unsigned line_pixels = 0, active_lines = 0, h_edges = 0;
    unsigned h_phase = 0;
    bool old_vs = true, old_hs = true, old_de = false, begun = false;
    std::string fields;
    std::string v_phase;
    std::array<uint64_t, 2> hashes{};
    unsigned changed_field_images = 0;
    uint64_t hash = 14695981039346656037ull;
    unsigned field = 0;
    bool field_seen = false;

    void observe(const Vvideo_bridge& dut)
    {
        h_phase = old_hs && !dut.hs ? 0 : h_phase + 1;
        if (old_vs && !dut.vs) {
            if (begun) {
                ++frames;
                // The normal bob timing may resync in blanking. Compare the
                // entire active raster and tolerate up to two blank lines.
                raster_errors += std::abs(int(h_edges) - int(lines)) > 2 || active_lines != height;
                no_active += !field_seen;
                if (field_seen) {
                    fields += char('0' + field);
                    v_phase += h_phase == 0 ? 'H' : h_phase == line_clocks / 2 ? 'M' : '?';
                    if (hashes[field] && hashes[field] != hash) ++changed_field_images;
                    hashes[field] = hash;
                }
            }
            begun = true;
            h_edges = active_lines = 0;
            field_seen = false;
            hash = 14695981039346656037ull;
        }
        if (begun) {
            h_edges += old_hs && !dut.hs;
            if (dut.de) {
                if (!field_seen) {
                    field = dut.source_even;
                    field_seen = true;
                }
                raster_errors += unsigned(dut.source_even) != field;
                ++line_pixels;
                hash = (hash ^ dut.rgb) * 1099511628211ull;
            } else if (old_de && line_pixels) {
                raster_errors += line_pixels != width;
                ++active_lines;
                line_pixels = 0;
            }
        }
        old_vs = dut.vs;
        old_hs = dut.hs;
        old_de = dut.de;
    }
};

struct Bench {
    Vvideo_bridge dut;
    uint64_t time = 0;

    bool run(const Mode& mode, std::string_view sequence, bool wide, bool pal = false, bool genlock = false)
    {
        dut.h_in = mode.timing[0]; dut.v_in = mode.timing[1]; dut.ext_in = mode.timing[2];
        dut.h_out = mode.timing[3]; dut.v_out = mode.timing[4]; dut.ext_out = mode.timing[5];
        if (genlock) dut.ext_out |= 1u << 31;
        dut.xy = mode.xy; dut.crop = mode.crop;
        dut.misc = 0x30008; dut.sl = 0x80000000; dut.sl2 = 0; dut.sl3 = 0x240000;
        dut.aes_wide = wide;
        dut.aes_pal = pal;
        const unsigned columns = dut.h_in & 4095;
        const unsigned oversample = (dut.ext_in >> 24 & 15) + 1;
        const uint64_t line_samples = columns * oversample;
        const uint64_t frame_samples = line_samples * mode.lines;
        const unsigned sync_width = dut.h_in >> 24;
        const uint64_t half_period = std::llround(5e11 / (frame_samples * mode.field_rate / (1 + mode.interlace)));
        const unsigned output_line_clocks = dut.h_out & 4095;
        const unsigned output_frame_lines = dut.v_out >> 9 & 2047;
        const bool output_interlace = dut.v_out >> 31;
        const uint64_t output_half = std::llround(5e11 / (uint64_t(output_line_clocks) *
                                                         output_frame_lines * mode.field_rate /
                                                         (1 + output_interlace)));
        Clock capture{time + 317, half_period};
        Clock output{time + 317 + output_half / 2, output_half};
        Clock measurement{time + 29, 18519};
        dut.pclk_in = dut.pclk_out = dut.clk27 = 0;
        dut.eval();
        uint64_t samples = 0;
        unsigned metadata_errors = 0;
        Raster raster{dut.h_out >> 12 & 4095u, dut.v_out >> 20 & 2047u,
                      output_frame_lines >> output_interlace, output_line_clocks};
        while (samples < 12 * frame_samples) {
            time = std::min({capture.next, output.next, measurement.next});
            dut.reset_n = time > 1'000'000;
            const bool capture_event = time == capture.next;
            const bool capture_rise = capture.advance(time);
            const bool output_rise = output.advance(time);
            measurement.advance(time);
            if (capture_event && !capture_rise) {
                const uint64_t p = samples % frame_samples;
                const unsigned x = p / oversample % columns;
                const unsigned y = p / line_samples;
                const uint64_t v_first = (mode.lines == 264 ? 220u : 24u) * oversample;
                const uint64_t v_second = frame_samples / 2 + 24 * oversample;
                const uint64_t half_line = frame_samples / 2;
                dut.tvp_vs = !(p >= v_first && p < v_first + 3 * line_samples) &&
                             !(mode.interlace && p >= v_second && p < v_second + 3 * line_samples);
                dut.tvp_hs = x >= sync_width;
                // Test analogue-separator outputs digitally. Even V follows
                // a half-line SOG pulse, while regenerated H keeps its period.
                const bool equalization = mode.interlace &&
                    p >= half_line - 16 * oversample && p < half_line;
                dut.tvp_sog = dut.tvp_hs && !equalization;
                dut.tvp_rgb = ((x & 255) << 16) | ((y & 255) << 8) | (x ^ y) % 256;
            }
            dut.pclk_in = capture.high;
            dut.pclk_out = output.high;
            dut.clk27 = measurement.high;
            dut.eval();
            if (output_rise && samples >= 7 * frame_samples) {
                metadata_errors += !dut.sync || dut.input_lines != mode.lines ||
                                   dut.interlaced != mode.interlace ||
                                   dut.wide_locked != (wide && mode.lines == (pal ? 312 : 264));
                raster.observe(dut);
            }
            samples += capture_rise;
        }

        bool field_sequence = raster.fields.size() == raster.frames;
        bool phase_sequence = raster.v_phase.size() == raster.frames;
        for (size_t n = 0; n < raster.fields.size(); ++n) {
            if (mode.interlace)
                field_sequence &= n == 0 || raster.fields[n] != raster.fields[n - 1];
            else
                field_sequence &= raster.fields[n] == '0';
        }
        for (size_t n = 0; n < raster.v_phase.size(); ++n) {
            if (output_interlace)
                phase_sequence &= raster.v_phase[n] != '?' &&
                                  (n == 0 || raster.v_phase[n] != raster.v_phase[n - 1]);
            else
                phase_sequence &= raster.v_phase[n] == 'H';
        }
        std::cout << sequence << ' ' << mode.name << " input_lines=" << dut.input_lines
                  << " interlaced=" << unsigned(dut.interlaced) << " wide=" << unsigned(dut.wide_locked)
                  << " output=" << raster.width << "x" << raster.height << " frames=" << raster.frames
                  << " source_field_sequence=" << raster.fields << " vs_phase=" << raster.v_phase
                  << " raster_errors=" << raster.raster_errors
                  << " metadata_errors=" << metadata_errors << " changed_field_images=" << raster.changed_field_images
                  << " first/second_field_rgb=" << std::hex << raster.hashes[0] << "/" << raster.hashes[1]
                  << std::dec << std::endl;
        return !metadata_errors && raster.frames >= 3 && !raster.raster_errors && !raster.no_active &&
               field_sequence && phase_sequence && !raster.changed_field_images &&
               (!mode.interlace || raster.hashes[0] != raster.hashes[1]);
    }
};

}

int main(int argc, char **argv)
{
    Verilated::commandArgs(argc, argv);
    const bool diagnostic = argc > 1 && std::string_view(argv[1]) == "--diagnostic";
    const bool genlock = argc > 1 && std::string_view(argv[1]) == "--genlock";
    Bench b;
#ifdef NEOOSSC_STOCK122
    constexpr bool wide = false;
#else
    constexpr bool wide = true;
#endif
    // Run each source with the device kept powered. Timing register updates
    // model CPU mode selection and arrive at each transition in this fixture.
    bool ok = b.run(aes, "cold", wide, false, genlock);
    ok &= b.run(pal_progressive, "AES->PAL", wide, false, genlock);
#ifdef NEOOSSC_STOCK122
    ok &= b.run(pal_interlaced, "288p->625i", wide);
    ok &= b.run(ntsc_interlaced, "625i->525i", wide);
    ok &= b.run(pal_interlaced, "525i->625i", wide);
    ok &= b.run(pal_passthrough, "625i-bob->passthrough", wide);
#else
    ok &= b.run(pal_progressive, "PAL-wide", wide, true, genlock);
#endif
    ok &= b.run(aes, "PAL->AES", wide, false, genlock);
    return ok || diagnostic ? 0 : 1;
}
