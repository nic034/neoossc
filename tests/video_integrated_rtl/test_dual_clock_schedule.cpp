// SPDX-License-Identifier: GPL-3.0-or-later
// Native-only actual C++ execution of the same two-clock scheduler used by
// the Verilator stock OSSC RTL driver. NOT the RTL, PLL or physical clocks.
#include "dual_clock_schedule.h"
#include <iostream>
#include <stdexcept>
#include <vector>
#include <array>
#include <limits>
#include <cstdint>
using neoossc::DualClockSchedule;
using neoossc::ClockEdge;

static void require(bool p,const char* msg) {
    if(!p)throw std::runtime_error(msg);
}
int main() {
    DualClockSchedule nominal(1000,400);
    ClockEdge ev;
    uint64_t last=0,cap=0,out=0,coincident=0;
    std::vector<uint64_t> cap_times,out_times;
    while(nominal.next(ev)) {
        require(ev.time_units>=last,"clock scheduling moved backward");
        last=ev.time_units;
        if(ev.coincident)++coincident;
        if(ev.capture) {++cap;cap_times.push_back(ev.time_units);}
        else {++out;out_times.push_back(ev.time_units);}
    }
    require(cap==1000 && out==1000,"unexpected event counts");
    require(cap_times[0]==0 && cap_times[1]==400,"capture clock period mismatch");
    require(out_times[0]==100 && out_times[1]==500,"quarter-phase output mismatch");
    require(coincident==0,"nominal separated edges coincide");
    for(size_t i=1;i<out_times.size();++i)
        require(out_times[i]-out_times[i-1]==400,"nominal output period changed");
    DualClockSchedule skew(1000,401);
    uint64_t skew_out=0,skew_collisions=0,skew_last=0;
    bool first=true;
    while(skew.next(ev)) {
        if(!first)require(ev.time_units>=skew_last,"skew event moved backward");
        first=false;
        skew_last=ev.time_units;
        if(!ev.capture)++skew_out;
        if(ev.coincident)++skew_collisions;
    }
    require(skew_out<out,"positive output period skew did not reduce edges");
    require(skew_collisions>0,"quantized CDC coincidence not detected");
    // Sweep independent phases, not just the previous hardcoded 100 units.
    // Every stream must preserve 1000 capture/output edges and no coincidence.
    constexpr std::array<uint64_t,7> phases{{1,50,100,199,200,300,399}};
    for(const uint64_t phase:phases) {
        DualClockSchedule swept(1000,400,phase);
        uint64_t cap_count=0,out_count=0,bad=0,prev=0;
        bool first_event=true;
        while(swept.next(ev)) {
            require(first_event || ev.time_units>=prev,"phase sweep time reversal");
            first_event=false;
            prev=ev.time_units;
            if(ev.coincident)++bad;
            if(ev.capture) {
                require(ev.time_units==cap_count*400,"capture clock phase drift");
                ++cap_count;
            } else {
                require(ev.time_units==phase+out_count*400,"output clock phase drift");
                ++out_count;
            }
        }
        require(cap_count==1000 && out_count==1000 && bad==0,
                "valid separated phase was not preserved");
    }
    // Reject invalid inputs rather than spin forever or wrap timestamps.
    for(unsigned variant=0;variant<5;++variant) {
        bool rejected=false;
        try {
            switch(variant) {
            case 0: { DualClockSchedule bad(0,400,100); (void)bad; break; }
            case 1: { DualClockSchedule bad(100,0,100); (void)bad; break; }
            case 2: { DualClockSchedule bad(100,400,0); (void)bad; break; }
            case 3: { DualClockSchedule bad(100,400,400); (void)bad; break; }
            case 4: { DualClockSchedule bad(std::numeric_limits<uint64_t>::max(),400,100); (void)bad; break; }
            }
        } catch(const std::invalid_argument&) { rejected=true; }
        require(rejected,"unsafe clock schedule parameters were accepted");
    }
    // An authentic CDC timing closure claim must never derive from this
    // discrete event scheduler; this only tests event ordering and arithmetic.
    std::cout<<"PASS NEOOSSC_V46_PHASE_SWEEP_SYNTHETIC_ONLY"
             <<" cap_edges="<<cap<<" output_edges="<<out
             <<" nominal_phase_units=100"
             <<" skew_period_units=401"
             <<" skew_output_edges="<<skew_out
             <<" skew_coincident_events="<<skew_collisions
             <<" phase_cases="<<phases.size()<<" rejected_invalid_configs=5"
             <<" real_verilator_executed=false"
             <<" timing_closure_qualified=false"
             <<" NOT_QUALIFIED\n";
}
