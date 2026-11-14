// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vscanconverter.h"
#include "verilated.h"
#include <array>
#include <deque>
#include <iostream>
#include <stdexcept>
#include <cstdint>
#include <algorithm>
using RGB=std::array<unsigned,3>;
static uint32_t rng=196007;
static unsigned next(){rng^=rng<<13;rng^=rng>>17;rng^=rng<<5;return rng;}
static void tick(Vscanconverter& d){d.PCLK_OUT_i=0;d.eval();d.PCLK_OUT_i=1;d.eval();}
static RGB read(Vscanconverter& d){return {d.R_o,d.G_o,d.B_o};}
static void input(Vscanconverter& d,RGB p){d.ext_R_i=p[0];d.ext_G_i=p[1];d.ext_B_i=p[2];}
static RGB oracle(RGB p,unsigned str,unsigned hybr,unsigned method,bool scan,
                  bool mask,unsigned flags,unsigned light,unsigned dark){
 unsigned y=(p[0]+2*p[1]+p[2])/4;
 auto reduction=[&](unsigned v){
  unsigned pre=v*hybr/16;
  unsigned ref=(pre/2)*(2*str)/16;
  unsigned threshold=(str+1)*16-1;
  return threshold>ref ? threshold-ref : 0;
 };
 RGB out=p;
 for(unsigned c=0;c<3;c++){
  unsigned v=mask ? std::min(255u,p[c]*((flags&(4>>c)) ? 16+light : dark)/16) : p[c];
  out[c]=!scan ? v : (method==0 ? v*(255-reduction(y))/256 :
          (v>reduction(v) ? v-reduction(v) : 0));
 }
 return out;
}
static void config(Vscanconverter& d,unsigned str,unsigned hybr,unsigned method,
                   bool scan,bool mask,unsigned flags,unsigned light,unsigned dark){
 unsigned packed=0;for(int n=0;n<6;n++)packed|=str<<(4*n);
 d.sl_config=packed | (scan ? 0x3f000000u : 0) | (method<<30);
 d.sl_config2=0; d.sl_config3=hybr<<25;
 d.misc_config=mask ? 0x8000 : 0;
 d.shmask_data=(flags<<8)|(light<<4)|dark;
}
int main(int argc,char** argv){
 Verilated::commandArgs(argc,argv); Vscanconverter d;
 d.ext_sync_mode=1; d.reset_n=1;
 d.hv_out_config=64 | (32<<12) | (4<<24);
 d.hv_out_config2=4 | (16<<9) | (8<<20);
 d.hv_out_config3=1 | (1<<4);
 d.xy_out_config=4095 | (2047<<12); d.xy_out_config2=0;
 d.ext_frame_change_i=1;tick(d);d.ext_frame_change_i=0;
 // Reach a full raster before checking; uninitialized and border cycles excluded.
 for(int n=0;n<2048;n++)tick(d);
 unsigned steady=0,stream=0;
 // Every strength, hybrid setting through the firmware maximum, both scanline methods, all RGB masks.
 for(unsigned str=0;str<16;str++)for(unsigned hybr=0;hybr<=SL_HYBRIDSTR_MAX;hybr++)
 for(unsigned method=0;method<2;method++)for(unsigned flags=0;flags<8;flags++){
  unsigned light=next()%16,dark=next()%16;
  bool scan=(next()&7)!=0,mask=(next()&3)!=0;
  config(d,str,hybr,method,scan,mask,flags,light,dark);
  RGB p={next()%256,next()%256,next()%256};
  if(steady%17==0)p={255,255,255};if(steady%19==0)p={0,0,0};
  input(d,p);for(int n=0;n<20;n++)tick(d);
  for(int n=0;!d.DE_o && n<2048;n++)tick(d);
  if(!d.DE_o) throw std::runtime_error("no active video");
  auto expected=oracle(p,str,hybr,method,scan,mask,flags,light,dark);
  if(read(d)!=expected){std::cerr<<"steady "<<steady<<" str="<<str<<" hybr="<<hybr
   <<" method="<<method<<" pixel="<<p[0]<<","<<p[1]<<","<<p[2]<<" scan="<<scan<<" mask="<<mask<<" flags="<<flags<<" gains="<<light<<","<<dark<<" actual="<<d.R_o+0<<","<<d.G_o+0<<","<<d.B_o+0
   <<" expected="<<expected[0]<<","<<expected[1]<<","<<expected[2]<<"\n";return 1;}
  steady++;
 }
 // Continuous changing RGB verifies alignment, not only constant plateaus.
 for(unsigned mode=0;mode<4;mode++){
  bool scan=mode&1,mask=mode&2;
  config(d,7,8,0,scan,mask,4,7,8);
  std::deque<RGB> queue;
  for(int n=0;n<10040;n++){
   RGB p={next()%256,next()%256,next()%256};input(d,p);tick(d);
   queue.push_back(oracle(p,7,8,0,scan,mask,4,7,8));
   if(queue.size()>8){auto expected=queue.front();queue.pop_front();
    if(n>32 && d.DE_o){if(read(d)!=expected){std::cerr<<"stream mismatch mode="<<mode<<" n="<<n<<"\n";return 1;}stream++;}
   }
  }
 }
 std::cout<<"PASS production scanconverter: "<<steady<<" steady cases, "<<stream
 <<" streaming pixels; external RGB -> output latency 8 clocks\n";
 std::cout<<"SCOPE: modeled LPM, external source; capture/linebuffer/HDMI/board excluded\n";
}
