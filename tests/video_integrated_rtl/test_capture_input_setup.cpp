// SPDX-License-Identifier: GPL-3.0-or-later
// Native synthetic setup/hold discipline; no Verilator or stock RTL executed.
#include "capture_input_setup.h"
#include <array>
#include <iostream>
#include <limits>
#include <stdexcept>
using neoossc::CaptureInputSetup;
using neoossc::DualClockWaveform;
using neoossc::ClockTransition;
static void require(bool p,const char* m){if(!p)throw std::runtime_error(m);}
template<class F>static void rejects(F f,const char* m){bool failed=false;try{f();}catch(const std::logic_error&){failed=true;}require(failed,m);}
int main(){
    constexpr std::array<uint64_t,7> phases{{1,50,100,199,200,300,399}};
    uint64_t verified=0,coincident_opposite=0;
    for(const uint64_t phase:phases){
        DualClockWaveform clock(1000,400,phase);
        CaptureInputSetup input(1000);
        const auto first=input.prime(0);
        require(first.x==0 && first.y==0 && first.hs==false && first.vs==false,"first pixel mismatch");
        ClockTransition event;uint64_t captures=0,updates=0;
        while(clock.next(event)){
            if(event.capture && event.rising){
                input.capture_rise(captures,event.time_units);
                ++captures;
            }else if(event.capture && !event.rising && captures<1000){
                const auto next=input.prepare_on_fall(captures,event.time_units);
                require(next.x==captures%384 && next.y==(captures/384)%264,"raster pixel mismatch");
                ++updates;
            }else if(!event.capture && event.rising && event.time_units%400==200){
                ++coincident_opposite;
            }
        }
        require(captures==1000 && input.sampled()==1000,"missing CAP rising");
        require(updates==999 && input.prepared_updates()==999,"falling edge pixel updates wrong");
        verified+=captures-1; // all except cold-start first sample have real setup
    }
    // Require strict 200-tick setup, and reject drive-at-posedge behavior.
    {
        CaptureInputSetup input(4);
        rejects([&]{input.capture_rise(0,0);},"unprimed edge accepted");
        input.prime(0);
        rejects([&]{input.capture_rise(0,1);},"delayed first CAP edge accepted");
        input.capture_rise(0,0);
        rejects([&]{input.capture_rise(1,400);},"no setup accepted");
        rejects([&]{input.prepare_on_fall(1,400);},"drive at rise accepted");
        input.prepare_on_fall(1,200);
        rejects([&]{input.capture_rise(1,399);},"setup shorter than 200 accepted");
        input.capture_rise(1,400);
        rejects([&]{input.prepare_on_fall(3,600);},"out of order raster input accepted");
        rejects([&]{input.prepare_on_fall(2,601);},"drive after falling edge accepted");
        input.prepare_on_fall(2,600);
    }
    // Reject a huge OUT period before unsigned subtraction can wrap.
    {
        bool rejected=false;
        try {
            DualClockWaveform invalid(1,std::numeric_limits<uint64_t>::max(),1);
        } catch(const std::invalid_argument&) { rejected=true; }
        require(rejected,"OUT period + pulse width overflow accepted");
    }
    // A future coincident rise must not leak into an earlier falling event.
    {
        DualClockWaveform clock(3,200,200);
        ClockTransition event;
        bool saw_fall_at_200=false, saw_real_coincidence_at_400=false;
        while(clock.next(event)) {
            if(event.time_units==200 && event.capture && !event.rising) {
                require(!event.coincident_rises,"future coincident rise leaked into CAP falling edge");
                saw_fall_at_200=true;
            }
            if(event.time_units==400 && event.capture && event.rising) {
                require(event.coincident_rises,"actual simultaneous rising edge not flagged");
                saw_real_coincidence_at_400=true;
            }
        }
        require(saw_fall_at_200 && saw_real_coincidence_at_400,"coincidence regression not exercised");
    }
    const auto boundary=CaptureInputSetup::pixel(384*264);
    require(boundary.x==0 && boundary.y==0,"input frame wrap mismatch");
    const auto hs=CaptureInputSetup::pixel(28);
    const auto vs=CaptureInputSetup::pixel(8*384);
    require(hs.hs && vs.vs,"pixel HS/VS boundaries inconsistent");
    require(coincident_opposite>0,"opposite-edge phase coverage missing");
    std::cout<<"PASS NEOOSSC_V54_CAPTURE_INPUT_SETUP_SYNTHETIC_ONLY"
             <<" phases="<<phases.size()<<" qualified_rises="<<verified
             <<" falling_pixel_updates="<<999*phases.size()
             <<" opposite_edge_coincidences="<<coincident_opposite
             <<" setup_ticks=200 real_RTL_executed=false NOT_QUALIFIED\n";
}
