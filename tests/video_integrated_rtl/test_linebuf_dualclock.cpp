// SPDX-License-Identifier: GPL-3.0-or-later
// Experimental test of TWO INDEPENDENT digital input clocks, not analog PLL.
// Original OSSC 1.12 tvp7002_frontend / scanconverter / linebuf_top / linebuf
// remain intact. Only altsyncram implementation is TEST-ONLY behavior.
// CAP and OUT rising edges occur at distinct simulated times (quarter period
// offset), never simultaneously. --slip uses unequal frequency for diagnostics.
#include "Vneoossc_rtl_video_link.h"
#include "verilated.h"
#include "output_frame_capture.h"
#include <cstdint>
#include <cstring>
#include <iostream>

int main(int argc,char** argv) {
    VerilatedContext context;
    context.commandArgs(argc,argv);
    bool slip=false;
    for(int i=1;i<argc;++i)if(std::strcmp(argv[i],"--slip")==0)slip=true;
    Vneoossc_rtl_video_link d{&context};
    d.reset_n=1;
    d.clk=0;d.clk_out=0;d.clk_measure=0;d.frame_start=0;
    d.tvp_r=0;d.tvp_g=0;d.tvp_b=0;d.tvp_hs=1;d.tvp_vs=1;
    d.eval();
    constexpr uint64_t H=384,V=264,FRAME=H*V;
    constexpr uint64_t WARMUP=4,OUTPUT_WINDOW=5;
    constexpr uint64_t CAP_PERIOD=400, OUT_PERIOD_DEFAULT=400;
    const uint64_t out_period=OUT_PERIOD_DEFAULT+(slip?1u:0u);
    // 400 digital time units = one input pixel. An OUT rising edge is always
    // displaced by 100 units (90 degrees in the equal-frequency case).
    uint64_t cap_next=0,out_next=100,cap_cycles=0,out_cycles=0;
    uint64_t fe_de=0,linebuf_writes=0,de_output=0;
    neoossc::OutputFrameCapture capture(3);
    uint64_t cap_last=0,out_last=0,event_time=0;
    uint64_t coincident_edges=0;
    bool was_cap=false,was_out=false;
    constexpr uint64_t cap_limit=(WARMUP+OUTPUT_WINDOW)*FRAME;
    // Event scheduler: all source changes at capture edges, all IT observations
    // at independent output edges. No event shares an edge with the other clock.
    while(cap_cycles<cap_limit || out_next<cap_limit*CAP_PERIOD) {
        const bool cap_due=cap_cycles<cap_limit;
        const uint64_t cap_event=cap_due ? cap_next : UINT64_MAX;
        const uint64_t event_at=(cap_event<out_next)?cap_event:out_next;
        if(event_at<event_time) {std::cerr<<"Clock scheduler reversal\n";return 3;}
        context.timeInc(event_at-event_time);
        event_time=event_at;
        if(cap_due && cap_next==out_next) ++coincident_edges;
        if(cap_due && cap_next<=out_next) {
            const unsigned x=unsigned(cap_cycles%H);
            const unsigned y=unsigned((cap_cycles/H)%V);
            const uint32_t rgb=neoossc::encode_position(x,y);
            d.tvp_r=uint8_t(rgb>>16);
            d.tvp_g=uint8_t(rgb>>8);
            d.tvp_b=uint8_t(rgb);
            d.tvp_hs=(x>=28u);d.tvp_vs=(y>=8u);
            d.clk=1;d.clk_measure=1;d.eval();
            d.clk=0;d.clk_measure=0;d.eval();
            if(was_cap && cap_next-cap_last!=CAP_PERIOD) {
                std::cerr<<"Unexpected capture clock period\n";return 3;
            }
            was_cap=true;cap_last=cap_next;
            cap_next+=CAP_PERIOD;
            ++cap_cycles;
        } else {
            d.clk_out=1;d.eval();
            if(cap_cycles>WARMUP*FRAME) {
                if(d.fe_de)++fe_de;
                if(d.lb_write_event)++linebuf_writes;
                if(d.it_de)++de_output;
                const uint32_t rgb=(uint32_t(d.it_r)<<16)|
                                   (uint32_t(d.it_g)<<8)|uint32_t(d.it_b);
                capture.observe(d.it_de,unsigned(d.it_x),unsigned(d.it_y),
                                rgb,d.it_vs);
            }
            d.clk_out=0;d.eval();
            if(was_out && out_next-out_last!=out_period) {
                std::cerr<<"Unexpected output clock period\n";return 3;
            }
            was_out=true;out_last=out_next;
            out_next+=out_period;
            ++out_cycles;
        }
    }
    const bool pass=coincident_edges==0 &&
        fe_de>=3u*320u*200u &&
        linebuf_writes>=3u*320u*200u && capture.pass();
    const auto offset=capture.oracle.dominant_offset();
    std::cout<<(pass?"STOCK112_TWO_CLOCKS_TEST_PASS":"STOCK112_TWO_CLOCKS_TEST_FAIL")
             <<" capture_cycles="<<cap_cycles
             <<" output_cycles="<<out_cycles
             <<" cap_period_units="<<CAP_PERIOD
             <<" output_period_units="<<out_period
             <<" start_phase_units=100"
             <<" coincident_edges="<<coincident_edges
             <<" frequency_skew_requested="<<(slip?"yes":"no")
             <<" frontend_de="<<fe_de
             <<" linebuf_write_witness="<<linebuf_writes
             <<" output_de="<<de_output
             <<" complete_output_frames="<<capture.complete_frames
             <<" valid_pixels="<<capture.oracle.samples
             <<" source_duplicates="<<capture.oracle.repeated_source
             <<" output_duplicates="<<capture.oracle.repeated_output
             <<" frame_order_errors="<<capture.out_of_order
             <<" unexpected_active="<<capture.unexpected_active
             <<" dx="<<offset.first<<" dy="<<offset.second
             <<" stock_rtl_files_unchanged=true"
             <<" intel_ram_vendor=false"
             <<" timing_closure_proven=false"
             <<" fw112_booted=false NOT_QUALIFIED"<<std::endl;
    return pass?0:2;
}
