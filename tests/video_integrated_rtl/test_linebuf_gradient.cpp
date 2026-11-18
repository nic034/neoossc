// SPDX-License-Identifier: GPL-3.0-or-later
// v0.41: nonuniform RGB data-integrity witness through TRUE OSSC stock RTL
// TVP7002 frontend, scanconverter, linebuf_top and original Intel wrapper.
// Intel altsyncram remains only a TEST-ONLY behavioral model. This is NOT
// proof of pixel ordering, output alignment, actual PLL, TVP analog or TMDS.
#include "Vneoossc_rtl_video_link.h"
#include "verilated.h"
#include <cstdint>
#include <iostream>
#include <unordered_set>

static uint32_t source_pixel(uint32_t x, uint32_t y) {
    const uint32_t r=(x*3u+y*7u)&255u;
    const uint32_t g=(x+y*5u+37u)&255u;
    const uint32_t b=(x*11u+y*13u+101u)&255u;
    return (r<<16)|(g<<8)|b;
}
static void tick(Vneoossc_rtl_video_link& d) {
    d.clk=0; d.clk_measure=0; d.eval();
    d.clk=1; d.clk_measure=1; d.eval();
}

int main(int argc, char **argv) {
    Verilated::commandArgs(argc,argv);
    Vneoossc_rtl_video_link d;
    d.clk=0; d.clk_measure=0;
    d.reset_n=1; d.frame_start=0;
    constexpr uint32_t H=384, V=264;
    constexpr uint64_t FRAME=uint64_t(H)*V;
    constexpr uint64_t WARMUP=4, OBSERVE=3;

    std::unordered_set<uint32_t> allowed;
    allowed.reserve(H*V);
    for(uint32_t y=0;y<V;++y)
        for(uint32_t x=0;x<H;++x)
            allowed.insert(source_pixel(x,y));

    std::unordered_set<uint32_t> observed;
    observed.reserve(65536);
    uint64_t frontend=0, writes=0, active=0, accepted=0, rejected=0;
    uint64_t first_bad_clock=0;
    uint32_t first_bad_rgb=0;
    // Every source clock carries a unique-ish coordinate-coded RGB gradient.
    // Both active and blanking pixels are computed from this same formula.
    for(uint64_t n=0;n<(WARMUP+OBSERVE)*FRAME;++n) {
        const uint32_t x=n%H, y=(n/H)%V;
        const uint32_t p=source_pixel(x,y);
        d.tvp_r=(p>>16)&255u;
        d.tvp_g=(p>>8)&255u;
        d.tvp_b=p&255u;
        d.tvp_hs=(x>=28u);
        d.tvp_vs=(y>=8u);
        tick(d);
        if(n<WARMUP*FRAME)continue;
        if(d.fe_de)++frontend;
        if(d.lb_write_event)++writes;
        if(d.it_de) {
            ++active;
            const uint32_t rgb=(uint32_t(d.it_r)<<16)|
                               (uint32_t(d.it_g)<<8)|uint32_t(d.it_b);
            observed.insert(rgb);
            if(allowed.count(rgb)) {
                ++accepted;
            } else {
                if(!rejected) {
                    first_bad_clock=n;
                    first_bad_rgb=rgb;
                }
                ++rejected;
            }
        }
    }
    // The source-palette membership is an independent integrity witness
    // against frozen/repeated pixels and RGB channel corruption. It is NOT
    // a cycle-level source-to-output coordinate oracle. A distinct alignment
    // + line-order test using real RTL traces is still required.
    constexpr uint64_t expected_active=OBSERVE*320u*224u;
    const bool pass=(frontend>=OBSERVE*320u*200u &&
                     writes>=OBSERVE*320u*200u &&
                     active==expected_active &&
                     accepted==active &&
                     rejected==0 &&
                     observed.size()>=1024u);
    std::cout<<(pass?"STOCK112_GRADIENT_INTEGRITY_PASS":
                      "STOCK112_GRADIENT_INTEGRITY_FAIL")
             <<" frontend_DE="<<frontend
             <<" linebuf_writes="<<writes
             <<" active="<<active
             <<" expected_active="<<expected_active
             <<" source_unique="<<allowed.size()
             <<" output_unique="<<observed.size()
             <<" palette_accepted="<<accepted
             <<" invalid_rgb="<<rejected
             <<" first_bad_clock="<<first_bad_clock
             <<" first_bad_rgb="<<first_bad_rgb
             <<" pixel_alignment_verified=false"
             <<" vendor_altsyncram=false"
             <<" physical_hdmi_verified=false"
             <<" NOT_QUALIFIED"<<std::endl;
    return pass?0:2;
}
