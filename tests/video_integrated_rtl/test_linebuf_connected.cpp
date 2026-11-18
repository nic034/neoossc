// SPDX-License-Identifier: GPL-3.0-or-later
// P0 experimental: PINNED stock 1.12 TVP RTL -> scanconverter -> original
// linebuf_top -> original linebuf.v (bounded TEST-ONLY altsyncram) -> RGB.
// This is not a vendor IP, analog, HDMI PHY or flash qualification.
#include "Vneoossc_rtl_video_link.h"
#include "verilated.h"
#include <cstdint>
#include <iostream>

static inline void tick(Vneoossc_rtl_video_link& d) {
    d.clk = 0;
    d.clk_measure = 0;
    d.eval();
    d.clk = 1;
    d.clk_measure = 1;
    d.eval();
}

int main(int argc, char **argv) {
    Verilated::commandArgs(argc, argv);
    Vneoossc_rtl_video_link d;
    d.clk=0; d.clk_measure=0;
    d.reset_n=1; d.frame_start=0;
    d.tvp_r=0x34; d.tvp_g=0x56; d.tvp_b=0x78;
    constexpr uint64_t H=384, V=264, FRAME=H*V;
    constexpr uint64_t SETTLE=4, OBSERVE=3;
    uint64_t fe_active=0, writes=0, active=0, rgb_ok=0, rgb_error=0;
    uint64_t first_error=0;
    // Use 4 complete input frames to settle the pure-RTL counters before
    // checking 3 complete output frames. Never force internal valid flags.
    for(uint64_t n=0;n<(SETTLE+OBSERVE)*FRAME;++n) {
        const uint64_t x=n%H, y=(n/H)%V;
        d.tvp_hs=(x>=28);
        d.tvp_vs=(y>=8);
        tick(d);
        if(n<SETTLE*FRAME) continue;
        if(d.fe_de) ++fe_active;
        if(d.lb_write_event) ++writes;
        if(d.it_de) {
            ++active;
            if(d.it_r==0x34 && d.it_g==0x56 && d.it_b==0x78) {
                ++rgb_ok;
            } else {
                if(!rgb_error)first_error=n;
                ++rgb_error;
            }
        }
    }
    // This witness is intentionally stringent: it must see the original
    // linebuf writes and all output active RGB values, with no ext input
    // bypass (the top-level ext RGB inputs are forced to zero in RAM mode).
    // We cannot conclude vendor RAM fidelity even if it passes.
    const bool pass=fe_active >= OBSERVE*320*200 &&
        writes >= OBSERVE*320*200 &&
        active == OBSERVE*320*224 &&
        rgb_ok==active && rgb_error==0;
    std::cout<<(pass?"STOCK112_REAL_LINEBUF_DIGITAL_PASS":"STOCK112_REAL_LINEBUF_DIGITAL_FAIL")
             <<" frontend_DE="<<fe_active<<" linebuf_write_enable="<<writes
             <<" output_DE="<<active<<" RGB_matches="<<rgb_ok
             <<" RGB_errors="<<rgb_error<<" first_error_at_clock="<<first_error
             <<" original_linebuf_rtl=true"
             <<" altera_mf_vendor_model=false"
             <<" HDMI_TVPDAC_QUALIFIED=false"
             <<" NOT_QUALIFIED"<<std::endl;
    return pass?0:2;
}
