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
    // Phase is inferred, not assumed to be synthetic dx=56.
    SpatialOracle alternate;
    for (int y=0;y<224;++y)for(int x=0;x<320;++x)
        alternate.observe(encode_position(unsigned(x+28),unsigned(y+24)),
                          unsigned(x),unsigned(y));
    require(alternate.pass(320*224,50000),"valid source phase dx=28 was rejected");
    // A SINGLE syntactically valid but spatially incorrect RGB must fail.
    SpatialOracle one_bad;
    for (int y=0;y<224;++y)for(int x=0;x<320;++x) {
        const uint32_t rgb=(x==150 && y==120) ?
            encode_position(unsigned(x+57),unsigned(y+24)) :
            encode_position(unsigned(x+56),unsigned(y+24));
        one_bad.observe(rgb,unsigned(x),unsigned(y));
    }
    require(!one_bad.pass(320*224,50000),"single wrong valid RGB was accepted");
    // A correctly labeled two-frame replay passes; repeated frame ID or
    // even a one-pixel global inter-frame drift is rejected.
    SpatialOracle two_good,two_bad;
    for(unsigned frame=0;frame<2;++frame)
        for(unsigned y=0;y<224;++y)for(unsigned x=0;x<320;++x) {
            const uint32_t rgb=encode_position(x+56,y+24);
            two_good.observe(rgb,x,y,frame);
            two_bad.observe(rgb,x,y,0);
        }
    require(two_good.pass(2u*320*224,50000,2),"two valid frames were rejected");
    require(!two_bad.pass(2u*320*224,50000,2),"repeated frame tag was accepted");
    SpatialOracle unstable;
    for(unsigned frame=0;frame<2;++frame)
        for(unsigned y=0;y<224;++y)for(unsigned x=0;x<320;++x)
            unstable.observe(encode_position(x+56+frame,y+24),x,y,frame);
    require(!unstable.pass(2u*320*224,50000,2),"one-pixel inter-frame phase drift was accepted");
    std::cout << "PASS NEOOSSC_V43_SPATIAL_CHECKER_SYNTHETIC_ONLY"
              << " input_coordinates="<<count
              << " frame_pixels="<<good.samples
              << " unique="<<good.unique_source.size()
              << " dominant_dx="<<good.dominant_offset().first
              << " dominant_dy="<<good.dominant_offset().second
              << " real_RTL_executed=false NOT_QUALIFIED\n";
}
