// SPDX-License-Identifier: GPL-3.0-or-later
// TEST-ONLY finite-high/low digital clocks with independent CAP/OUT events.
// Actual pin transition times are modeled, not just zero-duration posedge pulses.
// No PLL jitter, metastability, Intel vendor RAM timing or physical CDC proof.
#pragma once
#include <cstdint>
#include <limits>
#include <stdexcept>

namespace neoossc {
struct ClockTransition {
    uint64_t time_units=0;
    bool capture=false;
    bool rising=false;
    bool coincident_rises=false;
};

class DualClockWaveform {
public:
    static constexpr uint64_t CAP_PERIOD=400;
    static constexpr uint64_t CAP_HIGH=200;
    static constexpr uint64_t OUT_PHASE=100;
    DualClockWaveform(uint64_t capture_cycles, uint64_t out_period=400,
                      uint64_t out_phase=OUT_PHASE, uint64_t out_high=0)
        : cap_limit(capture_cycles), out_period_(out_period), phase_(out_phase) {
        if (out_high==0 && out_period>1) out_high=out_period/2;
        if (capture_cycles==0 ||
            capture_cycles>std::numeric_limits<uint64_t>::max()/CAP_PERIOD ||
            out_period<2 || out_phase==0 || out_phase>=CAP_PERIOD ||
            out_high==0 || out_high>=out_period ||
            out_phase>std::numeric_limits<uint64_t>::max()-out_high)
            throw std::invalid_argument("Invalid clock waveform geometry");
        out_high_=out_high;
        out_next_rise=out_phase;
        stop_time=capture_cycles*CAP_PERIOD;
        // Bound all later time arithmetic. Rise events must be before stop;
        // trailing falling edges may run up to out_high ticks beyond stop.
        if (out_period>std::numeric_limits<uint64_t>::max()-out_high ||
            stop_time>std::numeric_limits<uint64_t>::max()-out_period-out_high)
            throw std::invalid_argument("Clock waveform timestamp overflow");
    }

    bool next(ClockTransition& ev) {
        static constexpr uint64_t INF=std::numeric_limits<uint64_t>::max();
        const uint64_t cap_rise=(cap_rises<cap_limit) ? cap_next_rise : INF;
        const uint64_t out_rise=(out_next_rise<stop_time) ? out_next_rise : INF;
        const uint64_t cap_fall=cap_high_ ? cap_next_fall : INF;
        const uint64_t out_fall=out_high_flag ? out_next_fall : INF;
        uint64_t t=cap_rise;
        if(out_rise<t)t=out_rise;
        if(cap_fall<t)t=cap_fall;
        if(out_fall<t)t=out_fall;
        if(t==INF) return false;
        // Resolve same-time edges consistently: falling events first, then
        // capture rising, then output rising. Simultaneous posedges are
        // reported rather than assigned a physical CDC interpretation.
        ev.time_units=t;
        ev.coincident_rises=(cap_rise==out_rise && cap_rise!=INF);
        if(cap_fall==t) {
            ev.capture=true;ev.rising=false;
            cap_high_=false;
            ++cap_falls;
        } else if(out_fall==t) {
            ev.capture=false;ev.rising=false;
            out_high_flag=false;
            ++out_falls;
        } else if(cap_rise==t) {
            if(cap_high_)throw std::logic_error("Overlapping CAP high pulse");
            ev.capture=true;ev.rising=true;
            cap_high_=true;
            cap_next_fall=t+CAP_HIGH;
            cap_next_rise=t+CAP_PERIOD;
            ++cap_rises;
        } else {
            if(out_high_flag)throw std::logic_error("Overlapping OUT high pulse");
            ev.capture=false;ev.rising=true;
            out_high_flag=true;
            out_next_fall=t+out_high_;
            out_next_rise=t+out_period_;
            ++out_rises;
        }
        return true;
    }
    uint64_t capture_rises() const {return cap_rises;}
    uint64_t capture_falls() const {return cap_falls;}
    uint64_t output_rises() const {return out_rises;}
    uint64_t output_falls() const {return out_falls;}
    uint64_t output_period() const {return out_period_;}
    uint64_t output_phase() const {return phase_;}
    uint64_t output_high() const {return out_high_;}
private:
    uint64_t cap_limit=0,out_period_=400,phase_=OUT_PHASE,out_high_=200;
    uint64_t stop_time=0;
    uint64_t cap_next_rise=0,cap_next_fall=0,out_next_rise=0,out_next_fall=0;
    uint64_t cap_rises=0,cap_falls=0,out_rises=0,out_falls=0;
    bool cap_high_=false,out_high_flag=false;
};
} // namespace neoossc
