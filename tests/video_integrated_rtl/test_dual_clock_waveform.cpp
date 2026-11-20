// SPDX-License-Identifier: GPL-3.0-or-later
// Test the EXACT waveform scheduler used by the real-Verilator dual-PCLK bench.
// Synthetic clock transitions ONLY; no stock OSSC RTL executed in this test.
#include "dual_clock_waveform.h"
#include <array>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <limits>
using neoossc::DualClockWaveform;
using neoossc::ClockTransition;
static void require(bool p,const char *why){if(!p)throw std::runtime_error(why);}

struct Outcome {uint64_t cr=0,cf=0,orr=0,of=0,collisions=0;};
static Outcome check(uint64_t cap_count,uint64_t period,uint64_t phase) {
    DualClockWaveform clk(cap_count,period,phase);
    ClockTransition ev;
    Outcome o;
    uint64_t last_t=0,cap_last_rise=0,cap_last_fall=0,out_last_rise=0,out_last_fall=0;
    bool cap_high=false,out_high=false,first=true;
    while(clk.next(ev)) {
        require(first || ev.time_units>=last_t,"timestamp reversal");
        last_t=ev.time_units;first=false;
        if(ev.coincident_rises && ev.capture && ev.rising)++o.collisions;
        if(ev.capture) {
            if(ev.rising) {
                require(!cap_high,"CAP double rise");
                require(ev.time_units==o.cr*DualClockWaveform::CAP_PERIOD,"CAP period drift");
                cap_last_rise=ev.time_units;cap_high=true;++o.cr;
            } else {
                require(cap_high,"CAP fall while low");
                require(ev.time_units-cap_last_rise==DualClockWaveform::CAP_HIGH,"CAP high width wrong");
                cap_last_fall=ev.time_units;cap_high=false;++o.cf;
            }
        } else {
            if(ev.rising) {
                require(!out_high,"OUT double rise");
                require(ev.time_units==phase+o.orr*period,"OUT period drift");
                out_last_rise=ev.time_units;out_high=true;++o.orr;
            } else {
                require(out_high,"OUT fall while low");
                require(ev.time_units-out_last_rise==clk.output_high(),"OUT high width wrong");
                out_last_fall=ev.time_units;out_high=false;++o.of;
            }
        }
    }
    require(!cap_high && !out_high,"unclosed clock high pulse");
    require(o.cr==cap_count && o.cf==cap_count,"unbalanced CAP rising/falling edges");
    require(o.orr==o.of,"unbalanced OUT rising/falling edges");
    require(cap_last_fall>=cap_last_rise && out_last_fall>=out_last_rise,
            "last falling edge omitted");
    return o;
}
int main() {
    constexpr std::array<uint64_t,7> phases{{1,50,100,199,200,300,399}};
    for(const auto phase:phases) {
        const auto o=check(1000,400,phase);
        require(o.cr==1000 && o.cf==1000 && o.orr==1000 && o.of==1000,
                "nominal waveform lost transitions");
        require(o.collisions==0,"nominal same-frequency posedge collision");
    }
    const auto slow=check(1000,401,100);
    require(slow.orr==998 && slow.of==998,"slow output rate mismatch");
    require(slow.collisions==2,"skew posedge collisions not recognized");
    const auto fast=check(1000,200,100);
    require(fast.orr==2000 && fast.of==2000,"fast output rate mismatch");
    require(fast.collisions==0,"incorrect fast-clock rising collision");
    unsigned rejected=0;
    for(unsigned variant=0;variant<6;++variant) {
        try {
            switch(variant) {
                case 0:{DualClockWaveform x(0);(void)x;break;}
                case 1:{DualClockWaveform x(100,1);(void)x;break;}
                case 2:{DualClockWaveform x(100,400,0);(void)x;break;}
                case 3:{DualClockWaveform x(100,400,400);(void)x;break;}
                case 4:{DualClockWaveform x(100,400,100,400);(void)x;break;}
                case 5:{DualClockWaveform x(std::numeric_limits<uint64_t>::max());(void)x;break;}
            }
        } catch(const std::invalid_argument&){++rejected;}
    }
    require(rejected==6,"unsafe clock waveform accepted");
    std::cout << "PASS NEOOSSC_V48_TWO_CLOCK_FINITE_DUTY_SYNTHETIC_ONLY"
              << " tested_phases="<<phases.size()
              << " cap_rises=1000 cap_falls=1000 out_rises=1000 out_falls=1000"
              << " slow_out_edges="<<slow.orr
              << " fast_out_edges="<<fast.orr
              << " skew_posedge_collisions="<<slow.collisions
              << " rejected_invalid_configs="<<rejected
              << " high_width_cap=200 real_verilator_executed=false NOT_QUALIFIED\n";
}
