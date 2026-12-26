// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vvideo_bridge.h"
#include <cstdint>
#include <cstdlib>
#include <iostream>

namespace {
constexpr int line_clocks = 768;
constexpr int frame_lines = 16;
constexpr int frame_clocks = line_clocks * frame_lines;

struct Bench {
    Vvideo_bridge dut;
    int cycle = 0, last_h = 0, last_v = 0, last_trim = 0;
    int shorter = 0, longer = 0, resyncs = 0, errors = 0;
    bool old_hs = true, old_vs = true, old_resync = false, active_line = false;
    bool check_raster = false;

    explicit Bench(bool enable)
    {
        dut.clk27 = 0;
        dut.pclk_in = 0;
        dut.h_out = line_clocks | (640u << 12) | (48u << 24);
        dut.v_out = 48u | (frame_lines << 9) | (10u << 20);
        dut.ext_out = 2u | (2u << 4) | (unsigned(enable) << 31);
        for (int i = 0; i < 2 * frame_clocks; ++i) tick(false);
        // The output registers start with the pulse in progress in this model.
        // Count complete, settled frames from here on.
        shorter = longer = last_trim = 0;
    }

    void tick(bool reference)
    {
        ++cycle;
        dut.reset_n = cycle > 4;
        dut.test_frame_reference = reference;
        dut.pclk_out = 0;
        dut.eval();
        dut.pclk_out = 1;
        dut.eval();

        const bool horizontal_edge = old_hs && !dut.hs;
        if (horizontal_edge) {
            const int length = cycle - last_h;
            if (last_h && length != line_clocks) {
                shorter += length == line_clocks - 8;
                longer += length == line_clocks + 8;
                last_trim = cycle;
                if (check_raster && (active_line || dut.vs ||
                                     std::abs(length - line_clocks) != 8))
                    ++errors;
            }
            last_h = cycle;
            active_line = false;
        }
        active_line |= dut.de;
        if (old_vs && !dut.vs) {
            if (check_raster && last_v && (!horizontal_edge ||
                                          std::abs(cycle - last_v - frame_clocks) > 8))
                ++errors;
            last_v = cycle;
        }
        resyncs += !old_resync && dut.resync;
        old_hs = dut.hs;
        old_vs = dut.vs;
        old_resync = dut.resync;
    }
};

enum class Reference { Regular, Echo, Intermittent, OutsideWindow };

bool run(const char *label, bool enable, int phase, Reference signal)
{
    Bench bench(enable);
    int target = bench.last_v + frame_clocks + phase;
    bench.check_raster = signal != Reference::OutsideWindow;
    for (int frame = 0; frame < 16; ++frame) {
        while (bench.cycle + 1 < target) bench.tick(false);
        bench.tick(signal != Reference::Intermittent || frame % 2 == 0);
        if (signal == Reference::Echo) {
            for (int i = 0; i < 11; ++i) bench.tick(false);
            bench.tick(true);
        }
        target += frame_clocks;
    }
    for (int i = 0; i < 3 * frame_clocks; ++i) bench.tick(false);
    const bool settled = bench.last_trim < target - 3 * frame_clocks;
    std::cout << label << ": shortened=" << bench.shorter << " lengthened=" << bench.longer
              << " resyncs=" << bench.resyncs << " raster_errors=" << bench.errors
              << " settled=" << settled << '\n';
    if (signal == Reference::OutsideWindow)
        return bench.resyncs > 0 && !bench.shorter && !bench.longer;
    if (bench.errors || bench.resyncs) return false;
    if (enable && signal == Reference::Regular)
        return settled && (phase > 0 ? bench.longer >= 2 && !bench.shorter :
                                        bench.shorter >= 2 && !bench.longer);
    return !bench.shorter && !bench.longer;
}
}

int main(int argc, char **argv)
{
    Verilated::commandArgs(argc, argv);
    bool ok = run("off", false, 70, Reference::Regular);
    ok &= run("late reference", true, 70, Reference::Regular);
    ok &= run("early reference", true, -96, Reference::Regular);
    ok &= run("duplicate reference", true, 70, Reference::Echo);
    ok &= run("missing reference", true, 70, Reference::Intermittent);
    ok &= run("large phase change", true, 250, Reference::OutsideWindow);
    return ok ? 0 : 1;
}
