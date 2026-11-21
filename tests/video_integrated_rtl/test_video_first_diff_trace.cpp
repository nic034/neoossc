// SPDX-License-Identifier: GPL-3.0-or-later
// Native synthetic diagnostics ONLY, not Verilator OSSC execution.
#include "video_first_diff_trace.h"
#include <sstream>
#include <stdexcept>
#include <iostream>
#include <string>
using neoossc::VideoFirstDiffTrace;
using neoossc::encode_position;
static void require(bool c,const char* msg){if(!c)throw std::runtime_error(msg);}
int main(){
    std::ostringstream sink;
    VideoFirstDiffTrace t(sink,12);
    for(unsigned i=0;i<32;++i){
        t.capture(400u*i,i%384,0,encode_position(i,0),i<28,true,i>=28,i>=28);
    }
    require(t.ram_writes==4 && t.frontend_de_count==4,"RAM/CAP event totals");
    for(unsigned i=0;i<3;++i){
        t.output(100+i*400, 0,0,0, true,true,false);
    }
    t.output(1300,0,0,encode_position(28,20),true,true,true);
    t.output(1700,1,0,encode_position(29,20),true,true,true);
    t.output(2100,2,0,0xabcdefu,true,true,true); // Decoding invalid
    t.output(2500,6,0,encode_position(34,20),true,true,true); // XY gap
    t.output(2900,6,0,encode_position(34,20),false,true,true); // XY duplicate + HS edge
    t.output(3300,8,1,encode_position(40,20),false,false,true); // output VS edge
    t.output(3700,16,4,encode_position(44,24),false,false,true); // learns baseline
    t.output(4100,17,4,encode_position(46,24),false,true,true); // dx changes
    t.output(4500,321,4,encode_position(349,24),false,true,true); // bounds error
    t.finish(false);
    const std::string log=sink.str();
    for(const auto& phrase:{"CAP_SAMPLE", "RAM_WRITE_CAP", "OUT_ACTIVE", "OUT_HS_EDGE",
                            "OUT_VS_EDGE", "OUT_XY_JUMP", "OUT_XY_BOUNDS",
                            "RGB_UNDECODABLE_CANDIDATE", "RGB_PHASE_CHANGE_CANDIDATE",
                            "# summary,rtl_test_pass=0", "vendor_ram_qualified=0"})
        require(log.find(phrase)!=std::string::npos,"missing diagnostic channel");
    require(t.rgb_undecodable>=1 && t.xy_order_errors>=1 && t.out_xy_bounds>=1,
            "expected simulated faults undetected");
    require(t.rgb_phase_changes>=1 && t.out_hs_changes==1 && t.out_vs_changes==2,
            "sync/phase evidence lost");
    require(log.size()<10000,"diagnostic first-event trace unbounded");
    std::cout<<"PASS NEOOSSC_V50_FIRST_DIFFERENCE_TRACE_SYNTHETIC_ONLY"
             <<" cap_edges="<<t.cap_edges<<" writes="<<t.ram_writes
             <<" out_edges="<<t.out_edges<<" rgb_decode_candidates="<<t.rgb_undecodable
             <<" xy_jump_errors="<<t.xy_order_errors<<" xy_bounds_errors="<<t.out_xy_bounds
             <<" cap_hs_edges="<<t.cap_hs_changes<<" out_hs_edges="<<t.out_hs_changes
             <<" out_vs_edges="<<t.out_vs_changes<<" actual_rtl_executed=false NOT_QUALIFIED\n";
}
