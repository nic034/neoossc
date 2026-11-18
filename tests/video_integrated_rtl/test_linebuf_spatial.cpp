// SPDX-License-Identifier: GPL-3.0-or-later
// Nonuniform coordinate-encoded RGB -> exact stock 1.12 RTL linebuf witness.
// Reuses coordinate_oracle.h, which has independently tested native unit tests.
// NOT an FPGA clock/PLL/ADC/IT6613 TMDS or vendor altsyncram validation.
#include "Vneoossc_rtl_video_link.h"
#include "verilated.h"
#include "output_frame_capture.h"
#include <cstdint>
#include <iostream>

static void tick(Vneoossc_rtl_video_link& d) {
    d.clk=0; d.clk_measure=0; d.eval();
    d.clk=1; d.clk_measure=1; d.eval();
}

int main(int argc, char** argv) {
    Verilated::commandArgs(argc,argv);
    Vneoossc_rtl_video_link d;
    d.clk=0; d.clk_measure=0;
    d.reset_n=1; d.frame_start=0;
    constexpr uint64_t H=384,V=264,FRAME=H*V,WARMUP=4,OBSERVE=3;
    // Capture 5 more INPUT frames to ensure that 3 FULL OUTPUT frames
    // can be delimited even if the TVP/scanconverter pipeline is shifted.
    constexpr uint64_t OUTPUT_WINDOW=5;
    neoossc::OutputFrameCapture capture(OBSERVE);
    uint64_t fe_de=0,writes=0,output_de_seen=0;
    for(uint64_t n=0;n<(WARMUP+OUTPUT_WINDOW)*FRAME;++n) {
        const unsigned x=unsigned(n%H),y=unsigned((n/H)%V);
        const uint32_t rgb=neoossc::encode_position(x,y);
        d.tvp_r=(rgb>>16)&255u;
        d.tvp_g=(rgb>>8)&255u;
        d.tvp_b=rgb&255u;
        d.tvp_hs=(x>=28u);
        d.tvp_vs=(y>=8u);
        tick(d);
        if(n<WARMUP*FRAME)continue;
        if(d.fe_de)++fe_de;
        if(d.lb_write_event)++writes;
        if(d.it_de) ++output_de_seen;
        const uint32_t output=(uint32_t(d.it_r)<<16)|
                              (uint32_t(d.it_g)<<8)|uint32_t(d.it_b);
        capture.observe(d.it_de,unsigned(d.it_x),unsigned(d.it_y),
                        output,d.it_vs);
    }
    constexpr uint64_t OUTPUT=OBSERVE*320u*224u;
    const bool pass=fe_de>=OBSERVE*320u*200u &&
        writes>=OBSERVE*320u*200u && capture.pass();
    const auto offset=capture.oracle.dominant_offset();
    std::cout << (pass?"STOCK112_SPATIAL_RGB_PASS":"STOCK112_SPATIAL_RGB_FAIL")
              << " frontend_DE="<<fe_de
              << " linebuf_writes="<<writes
              << " output_DE_seen="<<output_de_seen
              << " captured_complete_frames="<<capture.complete_frames
              << " captured_pixels="<<capture.oracle.samples
              << " ignored_partial_prefix="<<capture.ignored_prefix
              << " coordinate_order_errors="<<capture.out_of_order
              << " unexpected_active="<<capture.unexpected_active
              << " output_vs_falls="<<capture.vs_falling_edges
              << " expected_active="<<OUTPUT
              << " RGB_invalid="<<capture.oracle.invalid
              << " source_duplicates="<<capture.oracle.repeated_source
              << " output_duplicates="<<capture.oracle.repeated_output
              << " tagged_frames="<<capture.oracle.frame_samples.size()
              << " source_positions_unique="<<capture.oracle.unique_source.size()
              << " interior_pixels="<<capture.oracle.interior
              << " dominant_pixels="<<capture.oracle.dominant_count()
              << " dx="<<offset.first<<" dy="<<offset.second
              << " original_RTL_linebuf=true"
              << " vendor_altsyncram=false"
              << " physical_sync_or_TMDS=false"
              << " NOT_QUALIFIED"<<std::endl;
    return pass?0:2;
}
