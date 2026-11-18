// SPDX-License-Identifier: GPL-3.0-or-later
// Execute TRUE TVP frontend RTL -> TRUE scanconverter RTL -> HDMI parallel
// output register. Digital-only, line buffer bypass, no analog/TMDS model.
#include "Vneoossc_rtl_video_link.h"
#include "verilated.h"
#include <cstdint>
#include <iostream>
#include <stdexcept>

static void clock_pixel(Vneoossc_rtl_video_link& d) {
    d.clk=0; d.clk_measure=0; d.eval();
    d.clk=1; d.clk_measure=1; d.eval();
}

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    Vneoossc_rtl_video_link d;
    d.clk=0; d.clk_measure=0;
    d.reset_n=1; d.frame_start=0;
    d.tvp_r=0x34; d.tvp_g=0x56; d.tvp_b=0x78;
    constexpr uint64_t HTOTAL=384, VTOTAL=264;
    constexpr uint64_t FRAME=HTOTAL*VTOTAL;
    uint64_t active=0, low_hs=0, low_vs=0, fe_valid=0;
    // 4 frames total: ignore two power-up/unqualified initialization frames.
    // Exactly 2 complete nominal frames are then sampled at output pins.
    for (uint64_t n=0; n < 4*FRAME; ++n) {
        const uint64_t x=n%HTOTAL, y=(n/HTOTAL)%VTOTAL;
        d.tvp_hs=(x>=28); d.tvp_vs=(y>=8);
        d.frame_start=(n==0);
        clock_pixel(d);
        if (n < 2*FRAME) continue;
        if (d.fe_datavalid) ++fe_valid;
        if (!d.it_hs) ++low_hs;
        if (!d.it_vs) ++low_vs;
        if (d.it_de) {
            ++active;
            if (d.it_r != 0x34 || d.it_g != 0x56 || d.it_b != 0x78) {
                std::cerr << "RGB corruption at output clock " << n
                          << " got " << unsigned(d.it_r) << ","
                          << unsigned(d.it_g) << "," << unsigned(d.it_b) << "\n";
                return 1;
            }
        }
    }
    // Nominal output counters must produce the exact H and V low widths.
    // In STOCK 1.12 ext_sync_mode, dst_fid is NOT assigned by
    // ext_frame_change_i. Verilator's power-up value can select either the
    // 7.5-line EVEN VS width or the 8-line ODD VS width. Refuse all other
    // durations; never claim the FPGA output field phase has been proven.
    const uint64_t even_vs_low=2*(7*HTOTAL + HTOTAL/2);
    const uint64_t odd_vs_low=2*8*HTOTAL;
    if (active != 2*320*224 ||
        low_hs != 2*28*VTOTAL ||
        (low_vs != even_vs_low && low_vs != odd_vs_low) ||
        fe_valid < FRAME) {
        std::cerr << "PIN_INTEGRATION_FAIL active=" << active
                  << " hs=" << low_hs << " vs=" << low_vs
                  << " frontend_valid=" << fe_valid << "\n";
        return 2;
    }
    std::cout << "PASS true-TVPRTL->true-scanconverterRTL->parallel-IT6613"
              << " active=" << active << " hs_low=" << low_hs
              << " vs_low=" << low_vs << " frontend_valid=" << fe_valid
              << " ; EXT_SYNC_DST_FID_NOT_INITIALIZED" 
              << " ; DIGITAL_ONLY ; NOT_QUALIFIED" << std::endl;
    return 0;
}
