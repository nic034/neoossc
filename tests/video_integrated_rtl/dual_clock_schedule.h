// SPDX-License-Identifier: GPL-3.0-or-later
// Pure TEST-ONLY scheduler for two logically independent PCLK edge streams.
// The driver advances VerilatedContext time to these discrete event times.
// NOT a PLL, phase-noise, metastability or CDC timing-closure model.
#pragma once
#include <cstdint>
#include <limits>
#include <stdexcept>

namespace neoossc {
struct ClockEdge {
    uint64_t time_units=0;
    bool capture=false;
    bool coincident=false; // diagnostic for equal-time edges
};
class DualClockSchedule {
public:
    static constexpr uint64_t CAP_PERIOD=400;
    static constexpr uint64_t OUT_INITIAL_PHASE=100;
    DualClockSchedule(uint64_t input_cycles, uint64_t out_period=400,
                      uint64_t out_phase=OUT_INITIAL_PHASE)
      : cap_limit(input_cycles), out_period_units(out_period),
        out_next(out_phase) {
        if (input_cycles==0 ||
            input_cycles>std::numeric_limits<uint64_t>::max()/CAP_PERIOD ||
            out_period==0 || out_phase==0 || out_phase>=CAP_PERIOD)
            throw std::invalid_argument("Invalid bounded PCLK period, phase or frame size");
        output_stop_time=input_cycles*CAP_PERIOD;
    }

    bool next(ClockEdge& ev) {
        if(cap_emitted>=cap_limit && out_next>=output_stop_time) return false;
        const uint64_t cap_due=cap_emitted<cap_limit ?
                              cap_next:std::numeric_limits<uint64_t>::max();
        const bool capture=(cap_due<=out_next);
        ev.time_units=capture?cap_due:out_next;
        ev.capture=capture;
        ev.coincident=(cap_due==out_next);
        if(capture) {
            cap_next+=CAP_PERIOD;
            ++cap_emitted;
        } else {
            out_next+=out_period_units;
            ++out_emitted;
        }
        return true;
    }
    uint64_t capture_count() const {return cap_emitted;}
    uint64_t output_count() const {return out_emitted;}
    uint64_t output_period() const {return out_period_units;}
private:
    uint64_t cap_limit=0,out_period_units=400,output_stop_time=0;
    uint64_t cap_next=0,out_next=0,cap_emitted=0,out_emitted=0;
};
} // namespace neoossc
