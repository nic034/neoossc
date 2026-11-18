// SPDX-License-Identifier: GPL-3.0-or-later
// Native C++ test executable; no Verilator required. These are synthetic
// checker unit tests, NOT a validation of the production FPGA video RTL.
#include "coordinate_oracle.h"
#include <iostream>
#include <stdexcept>
using neoossc::SpatialOracle;
using neoossc::Position;
using neoossc::encode_position;
using neoossc::decode_position;

static void require(bool p, const char* message) {
    if(!p)throw std::runtime_error(message);
}
static SpatialOracle frame_test(int corrupt_mode=0) {
    SpatialOracle oracle;
    for (int y=0;y<224;++y)for(int x=0;x<320;++x) {
        int sx=x+56, sy=y+24;
        if(corrupt_mode==1 && y>=100 && y<120)sy=sy+1; // shifted lines
        if(corrupt_mode==2 && x>=100 && x<120)sx=x+55; // repeated neighbor
        uint32_t rgb=encode_position(unsigned(sx),unsigned(sy));
        if(corrupt_mode==3 && x==150 && y==120)rgb=0xff00ffu; // RGB corruption
        if(corrupt_mode==4)sx=56,sy=24,rgb=encode_position(56,24); // stuck RAM
        oracle.observe(rgb,unsigned(x),unsigned(y));
    }
    return oracle;
}
int main(){
    uint32_t count=0;
    for (unsigned y=0;y<264;++y)for(unsigned x=0;x<384;++x) {
        Position p;
        const uint32_t rgb=encode_position(x,y);
        require(decode_position(rgb,p),"encoded coordinate not reversible");
        require(p.x==int(x)&&p.y==int(y),"coordinate alias");
        ++count;
    }
    require(count==384u*264u,"wrong pixel geometry");
    const auto good=frame_test();
    require(good.pass(320*224,50000),"undistorted 320x224 frame was rejected");
    require(good.unique_source.size()==320u*224u,"unique pixels changed");
    require(good.dominant_offset()==std::make_pair(56,24),"unexpected spatial shift");
    require(!frame_test(1).pass(320*224,50000),"shifted rows were accepted");
    require(!frame_test(2).pass(320*224,50000),"repeated columns were accepted");
    require(!frame_test(3).pass(320*224,50000),"corrupt RGB was accepted");
    require(!frame_test(4).pass(320*224,50000),"frozen image was accepted");
    require(!good.pass(320*223,50000),"missing active row was accepted");
    std::cout << "PASS NEOOSSC_V42_SPATIAL_CHECKER_SYNTHETIC_ONLY"
              << " input_coordinates="<<count
              << " frame_pixels="<<good.samples
              << " unique="<<good.unique_source.size()
              << " dominant_dx="<<good.dominant_offset().first
              << " dominant_dy="<<good.dominant_offset().second
              << " real_RTL_executed=false NOT_QUALIFIED\n";
}
