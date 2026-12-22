// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vtvp7002_frontend.h"
#include "verilated.h"
#include <cmath>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {
constexpr unsigned samples_per_line = 384;
constexpr unsigned nominal_pixel_hz = 6041957; // 24.167828 MHz / 4
constexpr unsigned reference_hz = 27000000;

enum class Signal {
    normal, early_h, late_h, missing_h, jitter_h, top_early_h, short_v, extra_v,
    missing_v, missing_h_all, disconnected
};

void require(bool condition, const char* message)
{
    if (!condition)
        throw std::runtime_error(message);
}

struct Fixture {
    Vtvp7002_frontend dut;
    unsigned x = 0, y = 0, frames = 0;
    unsigned lines, pixel_hz, capture_lines = 0, last_capture_lines = 0;
    unsigned capture_fields = 0, last_capture_position = 0;
    uint32_t phase = 0;
    bool previous_reference = true, previous_output_h = true, previous_frame = false;
    bool separated_reference = false, missing_reference = false, skip_reference_at_v = false;
    bool wide_lock_dropped = false;
    int reference_phase = 0, odd_v_line_shift = 0, echo_position = -1;
    bool interlaced;

    Fixture(unsigned total, bool wide, bool fields = false, bool separated = false,
            unsigned clock_hz = nominal_pixel_hz)
        : lines(total), pixel_hz(clock_hz), interlaced(fields)
    {
        dut.reset_n = 0;
        dut.misc_config = wide ? (1u << 31) : 0;
        dut.vsync_i_type = !separated;
        dut.hv_in_config = samples_per_line | (320u << 12) | (28u << 24);
        dut.hv_in_config2 = 28u | ((total == 312 ? 256u : 224u) << 20);
        dut.hv_in_config3 = 8u | (16u << 4);
        tick(Signal::normal);
        dut.reset_n = 1;
    }

    void tick(Signal signal)
    {
        phase += pixel_hz;
        const bool pixel = phase >= reference_hz;
        const unsigned shifted = (x + (y % 2 ? 378 : 6)) % samples_per_line;
        bool h = (signal == Signal::jitter_h ? shifted : x) >= 28;
        bool v = y >= 8;
        if (interlaced) {
            const unsigned position = samples_per_line * y + x;
            const unsigned half_frame = samples_per_line * lines / 2;
            const unsigned v_width = 3 * samples_per_line;
            v = position >= v_width && (position < half_frame || position >= half_frame + v_width);
        }
        if (y == 100) {
            if ((signal == Signal::early_h && x == 40) || (signal == Signal::late_h && x == 350))
                h = false;
            if (signal == Signal::missing_h)
                h = true;
            if (signal == Signal::short_v && x >= 60 && x < 67)
                v = false;
        }
        if (signal == Signal::top_early_h && y >= 8 && y < 14 && x == 40)
            h = false;
        if (signal == Signal::extra_v && y >= 105 && y < 108)
            v = false;
        if (signal == Signal::missing_h_all || signal == Signal::disconnected)
            h = true;
        if (signal == Signal::missing_v || signal == Signal::disconnected)
            v = true;

        bool reference = h;
        if (separated_reference) {
            v = y != 0 || x < 220 || x >= 268;
            int offset = reference_phase;
            if ((frames & 1) && y == 0)
                offset += odd_v_line_shift;
            const int line = static_cast<int>(samples_per_line);
            const int pos = (static_cast<int>(x) + line - offset) % line;
            reference = pos >= 28 || (skip_reference_at_v && y == 0);
            if ((frames & 1) && y == 0 && static_cast<int>(x) >= echo_position &&
                static_cast<int>(x) < echo_position + 8 && echo_position >= 0)
                reference = false;
            if (missing_reference)
                reference = true;
        }
        dut.HS_i = h;
        dut.HSYNC_i = reference;
        dut.VS_i = dut.VSYNC_i = v;
        dut.sogref_update_i = previous_reference && !reference;
        dut.R_i = 64;
        dut.G_i = 128;
        dut.B_i = 192;
        dut.PCLK_i = dut.CLK_MEAS_i = 0;
        dut.eval();
        dut.PCLK_i = pixel;
        dut.CLK_MEAS_i = 1;
        dut.eval();
        if (!dut.wide_sync_locked)
            wide_lock_dropped = true;

        if (pixel) {
            previous_reference = reference;
            if (previous_output_h && !dut.HSYNC_o)
                ++capture_lines;
            if (!previous_frame && dut.frame_change) {
                ++capture_fields;
                last_capture_lines = capture_lines;
                last_capture_position = y * samples_per_line + x;
                capture_lines = 0;
            }
            previous_frame = dut.frame_change;
            previous_output_h = dut.HSYNC_o;
            phase -= reference_hz;
            if (++x == samples_per_line) {
                x = 0;
                if (++y == lines) {
                    y = 0;
                    ++frames;
                }
            }
        }
    }

    void run(unsigned count, Signal signal = Signal::normal)
    {
        const unsigned until = frames + count;
        while (frames < until)
            tick(signal);
    }
};

void check_aes(Fixture& f)
{
    require(f.dut.sync_active && f.dut.wide_sync_locked, "wide acquisition failed");
    require(f.dut.vtotal == 264 && !f.dut.interlace_flag, "wide reported the wrong cadence");
    const double expected = 264. * samples_per_line * reference_hz / f.pixel_hz;
    require(std::abs(double(f.dut.pcnt_field) - expected) < 70, "wide field duration wrong");
    require(f.last_capture_lines == 264, "capture pipeline did not produce 264 H pulses per frame");
}

void test_wide()
{
    Fixture f(264, true, false, true);
    f.run(6, Signal::short_v);
    check_aes(f);
    for (auto fault : {Signal::early_h, Signal::late_h, Signal::missing_h, Signal::short_v, Signal::extra_v}) {
        const auto before = f.capture_fields;
        f.run(4, fault);
        check_aes(f);
        require(f.capture_fields == before + 4, "bad vertical pulse reached capture pipeline");
        require(f.dut.wide_sync_recovered, "recovery was not reported");
    }
    f.run(5, Signal::jitter_h);
    check_aes(f);
    f.run(66);
    check_aes(f);
    require(!f.dut.wide_sync_recovered, "recovery status did not clear");
    std::cout << "PASS Wide: cold acquisition, H jitter, rejected H/V pulses, one missing H, 264 capture lines\n";

    const unsigned before_missing_v = f.capture_fields;
    f.run(2, Signal::missing_v);
    require(!f.dut.wide_sync_locked, "wide fabricated missing V");
    require(f.capture_fields == before_missing_v, "capture started a frame without a vertical mark");
    f.run(5);
    check_aes(f);
    f.run(1, Signal::missing_h_all);
    require(!f.dut.wide_sync_locked, "wide held sync without H");
    f.run(5);
    check_aes(f);
    f.run(8, Signal::disconnected);
    require(!f.dut.wide_sync_locked && !f.dut.sync_active, "wide ignored disconnect");
    f.run(6);
    check_aes(f);
    f.lines = 312;
    f.run(5);
    Fixture pal_stock(312, false, false, true);
    pal_stock.run(5);
    require(!f.dut.wide_sync_locked && f.dut.vtotal == pal_stock.dut.vtotal && !f.dut.interlace_flag,
            "PAL did not fall back to ordinary detection");
    f.lines = 264;
    f.run(6);
    check_aes(f);
    f.dut.misc_config = 0;
    f.run(2);
    require(!f.dut.wide_sync_locked && f.dut.sync_active, "wide did not turn off");
    std::cout << "PASS Wide: H/V loss, disconnect, PAL mode transition, reacquisition, disable\n";

    Fixture ambiguous(264, true);
    ambiguous.run(8, Signal::extra_v);
    require(!ambiguous.dut.wide_sync_locked, "multiple vertical marks established an ambiguous lock");
}

void test_aes_clocks()
{
    for (unsigned clock_hz : {6000000u, nominal_pixel_hz}) {
        Fixture f(264, true, false, true, clock_hz);
        f.run(6);
        check_aes(f);
        f.run(3, Signal::top_early_h);
        check_aes(f);
        std::cout << "PASS AES source clock " << clock_hz * 4u
                  << " Hz: acquisition and top-of-picture H rejection\n";
    }
    Fixture changing(264, true, false, true, 6000000u);
    changing.run(6);
    check_aes(changing);
    changing.pixel_hz = nominal_pixel_hz;
    changing.run(6);
    check_aes(changing);
    changing.pixel_hz = 6000000u;
    changing.run(6);
    check_aes(changing);
    std::cout << "PASS AES clock changes without a manual sync preset\n";
}

void test_separated_reference(bool report_only)
{
    struct Pattern {
        const char* name;
        int phase;
        int shift;
        int echo;
        bool missing_at_v = false;
    };
    const Pattern patterns[] = {
        {"coincident H and reference", 0, 0, -1},
        {"true reference leads H", -48, 0, -1},
        {"true reference lags H", 118, 0, -1},
        {"true reference crosses quarter-line", 86, 20, -1},
        {"echo at sample 40", 0, 0, 40},
        {"echo at sample 80", 0, 0, 80},
        {"echo at sample 116", 0, 0, 116},
        {"echo at sample 136", 0, 0, 136},
        {"echo at sample 160", 0, 0, 160},
        {"echo at sample 184", 0, 0, 184},
        {"one reference pulse missing at V", 118, 0, -1, true},
    };
    for (unsigned clock_hz : {6000000u, nominal_pixel_hz}) {
        for (const auto& pattern : patterns) {
            Fixture f(264, true, false, true, clock_hz);
            f.separated_reference = true;
            f.reference_phase = pattern.phase;
            f.odd_v_line_shift = pattern.shift;
            f.echo_position = pattern.echo;
            f.skip_reference_at_v = pattern.missing_at_v;
            f.run(7);
            f.wide_lock_dropped = false;
            bool stable = true, aligned = true;
            std::cout << clock_hz * 4u << " Hz | " << pattern.name << " |";
            for (int i = 0; i < 4; ++i) {
                unsigned prev = f.capture_fields;
                f.run(1);
                stable &= f.dut.wide_sync_locked && !f.dut.interlace_flag && f.dut.vtotal == 264 &&
                          f.capture_fields == prev + 1 && f.last_capture_lines == 264;
                aligned &= f.last_capture_position == samples_per_line;
                std::cout << ' ' << f.last_capture_lines << "@" << f.last_capture_position;
            }
            stable &= !f.wide_lock_dropped;
            std::cout << " | stable=" << stable << " next_H=" << aligned
                      << " lock_dropped=" << f.wide_lock_dropped << std::endl;
            if (!report_only) {
                require(stable, "separated reference disturbed locked frame cadence");
                require(aligned, "frame did not start on the next qualified H");
            }
        }
    }

    Fixture f(264, true, false, true);
    f.separated_reference = true;
    f.reference_phase = 118;
    f.run(7);
    check_aes(f);
    f.missing_reference = true;
    f.run(2);
    require(!f.dut.wide_sync_locked, "wide stayed locked without measured reference");
    f.missing_reference = false;
    f.reference_phase = -48;
    f.run(7);
    check_aes(f);
    std::cout << "PASS separated reference loss and reacquisition\n";
}

void test_bypass(unsigned lines, bool interlaced, const char* name)
{
    Fixture normal(lines, false, interlaced);
    Fixture wide(lines, true, interlaced);
    normal.run(7);
    wide.run(7);
    require(normal.dut.sync_active && wide.dut.sync_active, "ordinary acquisition failed");
    require(!wide.dut.wide_sync_locked && !normal.dut.wide_sync_locked, "wide claimed other cadence");
    require(bool(normal.dut.interlace_flag) == interlaced && bool(wide.dut.interlace_flag) == interlaced,
            "interlace detection failed");
    require(wide.dut.vtotal == normal.dut.vtotal && wide.dut.pcnt_field == normal.dut.pcnt_field &&
            wide.dut.hsync_width == normal.dut.hsync_width && wide.last_capture_lines == normal.last_capture_lines,
            "wide affected standard timing");
    std::cout << "PASS stock path preserved for " << name << ", vtotal=" << wide.dut.vtotal << '\n';
}
}

void test_pal_slow()
{
    const unsigned pal = (1u << 31) | (1u << 30);
    for (auto hz : {6000000u, 6041957u}) {
        Fixture f(312, true, false, true, hz);
        f.dut.misc_config = pal | (1u << 29);
        f.run(5);
        require(!f.dut.wide_sync_locked, "slow PAL accepted too early");
        f.run(5);
        require(f.dut.wide_sync_locked && f.dut.vtotal == 312 && !f.dut.interlace_flag,
                "312p acquisition failed");
        const double expected = 312. * samples_per_line * reference_hz / hz;
        require(std::abs(double(f.dut.pcnt_field)-expected) < 70, "312p duration wrong");
        f.run(4, Signal::missing_h);
        require(f.last_capture_lines == 312 && f.dut.wide_sync_recovered, "PAL H recovery failed");
        f.run(2, Signal::missing_v);
        require(!f.dut.wide_sync_locked, "PAL held without V");
        f.run(9);
        require(f.dut.wide_sync_locked, "PAL did not reacquire");
        f.dut.misc_config = 1u << 31;
        f.run(4);
        require(!f.dut.wide_sync_locked, "264 mode accepted PAL");
    }
    for (auto count : {262u, 264u, 625u}) {
        Fixture wrong(count, true, count==625, true);
        wrong.dut.misc_config = pal;
        wrong.run(8);
        require(!wrong.dut.wide_sync_locked, "PAL acquired wrong cadence");
    }
    Fixture ambiguous(312, true, false, true);
    ambiguous.dut.misc_config = pal;
    ambiguous.run(8, Signal::extra_v);
    require(!ambiguous.dut.wide_sync_locked, "PAL acquired extra V");
    std::cout << "PASS 312p slow acquisition, H/V faults and cadence rejection" << std::endl;
}

int main(int argc, char** argv)
{
    Verilated::commandArgs(argc, argv);
    const bool reference_report = argc == 2 && std::string(argv[1]) == "--reference-report";
    if (reference_report) {
        test_separated_reference(true);
        return 0;
    }
    test_pal_slow();
    test_wide();
    test_aes_clocks();
    test_separated_reference(false);
    test_bypass(262, false, "262p");
    test_bypass(263, false, "263p");
    test_bypass(265, false, "265p");
    test_bypass(312, false, "PAL progressive");
    test_bypass(525, true, "525i");
    test_bypass(625, true, "625i");
    std::cout << "Scope: digital ADC-output stimulus. Analog slicing, PLL and physical HDMI are unmodeled.\n";
}
