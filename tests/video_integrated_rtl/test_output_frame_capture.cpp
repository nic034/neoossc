// SPDX-License-Identifier: GPL-3.0-or-later
// Native-only test: synthetic outputs are NOT stock RTL execution.
#include "output_frame_capture.h"
#include <iostream>
#include <stdexcept>

static void require(bool ok,const char* reason) {if(!ok)throw std::runtime_error(reason);}
using neoossc::OutputFrameCapture;
using neoossc::encode_position;

static OutputFrameCapture generate(int fault=0,unsigned frames=3,unsigned target=3) {
    OutputFrameCapture c(target);
    // Begin at an arbitrary input-clock phase inside a partial output frame.
    // It must be discarded without assuming a fixed number of input clocks.
    for(unsigned x=190;x<320;++x)
        c.observe(true,x,170,encode_position(x+28,190));
    c.observe(false,0,0,0,true);
    for(unsigned frame=0;frame<frames;++frame) {
        for(unsigned y=0;y<224;++y) {
            for(unsigned x=0;x<320;++x) {
                if(fault==1 && frame==1 && x==319 && y==223)continue;
                unsigned out_x=x, out_y=y;
                if(fault==2 && frame==1 && x==75 && y==50)out_x=76;
                unsigned src_x=x+28,src_y=y+20;
                if(fault==3 && frame==1)++src_x;
                const uint32_t rgb=encode_position(src_x,src_y);
                c.observe(true,out_x,out_y,rgb,true);
            }
            c.observe(false,0,0,0,true); // horizontal blank
        }
        c.observe(false,0,0,0,false); // VSYNC
        if(fault==4 && frame==0)
            c.observe(true,1,1,encode_position(29,21),true); // stray DE
    }
    return c;
}
int main() {
    const auto ok=generate();
    require(ok.pass(),"valid output-delimited three-frame capture rejected");
    require(ok.complete_frames==3,"wrong number of completed frames");
    require(ok.ignored_prefix==130,"partial first frame not discarded");
    require(ok.oracle.unique_source.size()==320u*224u,"source pixels lost");
    require(ok.vs_falling_edges==3,"output VSYNC monitor malfunction");
    require(!generate(1).pass(),"dropped pixel in frame 2 accepted");
    require(!generate(2).pass(),"output coordinate reordering accepted");
    require(!generate(3).pass(),"source RGB phase drift accepted");
    require(!generate(4).pass(),"active DE outside frame accepted");
    auto truncated=generate(0,2,3);
    // The real capture contract needs three COMPLETE output frames.
    require(!truncated.pass(),"missing output frame accepted");
    std::cout<<"PASS NEOOSSC_V44_OUTPUT_FRAME_CAPTURE_SYNTHETIC_ONLY"
             <<" completed="<<ok.complete_frames
             <<" pixels="<<ok.oracle.samples
             <<" ignored_prefix="<<ok.ignored_prefix
             <<" output_vs_falls="<<ok.vs_falling_edges
             <<" real_RTL_executed=false NOT_QUALIFIED\n";
}
