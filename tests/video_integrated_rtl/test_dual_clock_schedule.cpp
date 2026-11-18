// SPDX-License-Identifier: GPL-3.0-or-later
// Native-only actual C++ execution of the same two-clock scheduler used by
// the Verilator stock OSSC RTL driver. NOT the RTL, PLL or physical clocks.
#include "dual_clock_schedule.h"
#include <iostream>
#include <stdexcept>
#include <vector>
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
    // An authentic CDC timing closure claim must never derive from this
    // discrete event scheduler; this only tests event ordering and arithmetic.
    std::cout<<"PASS NEOOSSC_V45_DUAL_CLOCK_SCHEDULER_SYNTHETIC_ONLY"
             <<" cap_edges="<<cap<<" output_edges="<<out
             <<" nominal_phase_units=100"
             <<" skew_period_units=401"
             <<" skew_output_edges="<<skew_out
             <<" skew_coincident_events="<<skew_collisions
             <<" real_verilator_executed=false"
             <<" timing_closure_qualified=false"
             <<" NOT_QUALIFIED\n";
}
