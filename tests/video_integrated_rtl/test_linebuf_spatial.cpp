// SPDX-License-Identifier: GPL-3.0-or-later
// Nonuniform coordinate-encoded RGB -> exact stock 1.12 RTL linebuf witness.
// Reuses coordinate_oracle.h, which has independently tested native unit tests.
// NOT an FPGA clock/PLL/ADC/IT6613 TMDS or vendor altsyncram validation.
#include "Vneoossc_rtl_video_link.h"
#include "verilated.h"
#include "coordinate_oracle.h"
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
    neoossc::SpatialOracle oracle;
    uint64_t fe_de=0,writes=0,active=0;
    for(uint64_t n=0;n<(WARMUP+OBSERVE)*FRAME;++n) {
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
        if(d.it_de) {
            ++active;
            const uint32_t output=(uint32_t(d.it_r)<<16)|
                                  (uint32_t(d.it_g)<<8)|uint32_t(d.it_b);
            oracle.observe(output,unsigned(d.it_x),unsigned(d.it_y),
                           unsigned(n/FRAME-WARMUP));
        }
    }
    constexpr uint64_t OUTPUT=OBSERVE*320u*224u;
    const bool pass=fe_de>=OBSERVE*320u*200u &&
        writes>=OBSERVE*320u*200u && active==OUTPUT &&
        oracle.pass(OUTPUT,50000,OBSERVE);
    const auto offset=oracle.dominant_offset();
    std::cout << (pass?"STOCK112_SPATIAL_RGB_PASS":"STOCK112_SPATIAL_RGB_FAIL")
              << " frontend_DE="<<fe_de
              << " linebuf_writes="<<writes
              << " output_active="<<active
              << " expected_active="<<OUTPUT
              << " RGB_invalid="<<oracle.invalid
              << " source_duplicates="<<oracle.repeated_source
              << " output_duplicates="<<oracle.repeated_output
              << " tagged_frames="<<oracle.frame_samples.size()
              << " source_positions_unique="<<oracle.unique_source.size()
              << " interior_pixels="<<oracle.interior
              << " dominant_pixels="<<oracle.dominant_count()
              << " dx="<<offset.first<<" dy="<<offset.second
              << " original_RTL_linebuf=true"
              << " vendor_altsyncram=false"
              << " physical_sync_or_TMDS=false"
              << " NOT_QUALIFIED"<<std::endl;
    return pass?0:2;
}
