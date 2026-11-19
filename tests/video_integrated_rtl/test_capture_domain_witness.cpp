// SPDX-License-Identifier: GPL-3.0-or-later
// Native-only unit test of exact driver event accounting; no RTL is executed.
#include "capture_domain_witness.h"
#include "dual_clock_schedule.h"
#include <iostream>
#include <stdexcept>
using neoossc::CaptureDomainWitness;
using neoossc::ClockEdge;
using neoossc::DualClockSchedule;

static void require(bool ok,const char* what) {
    if (!ok) throw std::runtime_error(what);
}

static CaptureDomainWitness simulate(uint64_t output_period) {
    constexpr uint64_t WARMUP=200;
    CaptureDomainWitness witness(WARMUP);
    DualClockSchedule scheduler(1000,output_period,100);
    ClockEdge ev;
    while (scheduler.next(ev)) {
        if (ev.capture) {
            const uint64_t n=witness.capture_edges;
            witness.capture_rising(n%4==0,n%7==0);
        } else {
            const uint64_t n=witness.output_edges;
            witness.output_rising(n%5==0);
        }
    }
    return witness;
}

int main() {
    const auto nominal=simulate(400);
    const auto slower=simulate(401);
    const auto faster=simulate(200);
    for (const auto* w : {&nominal,&slower,&faster}) {
        require(w->capture_edges==1000,"lost capture clock edges");
        require(w->frontend_de==200,"frontend DE accidentally sampled on output PCLK");
        require(w->linebuf_writes==114,"linebuf write count contaminated by output frequency");
        require(w->sufficient_capture_traffic(200,114),"genuine CAP-domain traffic rejected");
        require(!w->sufficient_capture_traffic(201,114),"wrong frontend threshold accepted");
        require(!w->sufficient_capture_traffic(200,115),"wrong RAM write threshold accepted");
    }
    require(nominal.output_edges==1000 && nominal.output_de==160,
            "nominal PCLK_OUT accounting differs");
    require(slower.output_edges==998 && slower.output_de==160,
            "slower PCLK_OUT accounting differs");
    require(faster.output_edges==2000 && faster.output_de==320,
            "faster PCLK_OUT accounting differs");
    CaptureDomainWitness not_warm(2);
    not_warm.capture_rising(true,true);
    not_warm.output_rising(true);
    require(not_warm.frontend_de==0 && not_warm.linebuf_writes==0 &&
            not_warm.output_de==0,"warmup leaked into qualified counters");
    not_warm.capture_rising(true,true);
    not_warm.capture_rising(true,true);
    not_warm.output_rising(true);
    require(not_warm.frontend_de==1 && not_warm.linebuf_writes==1 &&
            not_warm.output_de==1,"warmup boundary not phase-aligned");
    std::cout << "PASS NEOOSSC_V47_CAPTURE_DOMAIN_WITNESS_SYNTHETIC_ONLY"
              << " cap_edges="<<nominal.capture_edges
              << " cap_frontend_de="<<nominal.frontend_de
              << " cap_linebuf_writes="<<nominal.linebuf_writes
              << " nominal_out_edges="<<nominal.output_edges
              << " slow_out_edges="<<slower.output_edges
              << " fast_out_edges="<<faster.output_edges
              << " real_RTL_executed=false NOT_QUALIFIED\n";
}
