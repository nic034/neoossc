// SPDX-License-Identifier: GPL-3.0-or-later
// TEST-ONLY stock-OSSC TVP digital input setup discipline on PCLK_CAP.
// The very first rising edge is cold-start/unqualified; all later samples
// are stable 200 simulated ticks before their capture rising edge.
#pragma once
#include "coordinate_oracle.h"
#include "dual_clock_waveform.h"
#include <cstdint>
#include <stdexcept>

namespace neoossc {
struct CapturePixel {
    uint8_t r=0,g=0,b=0;
    bool hs=true,vs=true;
    unsigned x=0,y=0;
};
class CaptureInputSetup {
public:
    static constexpr uint64_t H=384, V=264;
    static constexpr uint64_t SETUP_TICKS=DualClockWaveform::CAP_HIGH;
    explicit CaptureInputSetup(uint64_t cap_limit) : limit_(cap_limit) {
        if(cap_limit==0) throw std::invalid_argument("Empty capture input");
    }
    static CapturePixel pixel(uint64_t index) {
        const unsigned x=unsigned(index%H),y=unsigned((index/H)%V);
        const uint32_t rgb=encode_position(x,y);
        return {uint8_t(rgb>>16),uint8_t(rgb>>8),uint8_t(rgb),
                x>=28u,y>=8u,x,y};
    }
    CapturePixel prime(uint64_t time) {
        if(primed_ || time!=0) throw std::logic_error("Prime only at initial time zero");
        primed_=true;prepared_index_=0;prepared_at_=time;
        return pixel(0);
    }
    void capture_rise(uint64_t index,uint64_t time) {
        if(!primed_ || index!=sampled_ || index!=prepared_index_ ||
           index>=limit_ || time<prepared_at_ ||
           (index==0 && time!=0) ||
           (index>0 && time-prepared_at_!=SETUP_TICKS))
            throw std::logic_error("CAP input not prepared 200 ticks before rising edge");
        last_rise_=time;
        ++sampled_;
    }
    CapturePixel prepare_on_fall(uint64_t next_index,uint64_t time) {
        if(!primed_ || next_index!=sampled_ || next_index==0 ||
           next_index>=limit_ || time<last_rise_ ||
           time-last_rise_!=SETUP_TICKS)
            throw std::logic_error("CAP input updated outside preceding falling edge");
        prepared_index_=next_index;
        prepared_at_=time;
        ++prepared_updates_;
        return pixel(next_index);
    }
    uint64_t sampled() const {return sampled_;}
    uint64_t prepared_updates() const {return prepared_updates_;}
private:
    uint64_t limit_=0,sampled_=0,prepared_index_=0,prepared_at_=0,last_rise_=0;
    uint64_t prepared_updates_=0;
    bool primed_=false;
};
} // namespace neoossc
