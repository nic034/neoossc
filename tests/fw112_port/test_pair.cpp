#include "Vpair.h"
#include "verilated.h"
#include "../neogeo_pixel/oracle.h"
#include <array>
#include <deque>
#include <algorithm>
#include <iostream>
#include <stdexcept>
using RGB=std::array<unsigned,3>;
static unsigned rng=112;
static unsigned next(){rng^=rng<<13;rng^=rng>>17;rng^=rng<<5;return rng;}
static void tick(Vpair& d){d.PCLK_OUT_i=0;d.eval();d.PCLK_OUT_i=1;d.eval();}
int main(int argc,char**argv){
 Verilated::commandArgs(argc,argv);Vpair d;
 d.reset_n=1;d.ext_sync_mode=1;
 d.hv_out_config=64|(32<<12)|(4<<24);d.hv_out_config2=4|(16<<9)|(8<<20);d.hv_out_config3=1|(1<<4);
 d.xy_out_config=4095|(2047<<12);d.ext_frame_change_i=1;tick(d);d.ext_frame_change_i=0;
 for(unsigned n=0;n<2048;n++)tick(d);
 unsigned bypass=0,processed=0,starts=0;
 // Exercise the 1.12 built-in mask IDs and legacy low register fields.
 // Both instances receive the same input; with zero new bits every public
 // timing/coordinate/RGB output must remain identical.
 for(unsigned trial=0;trial<128;trial++){
  d.misc_config=(next()&0x03ffffffu); // includes all legacy bits, no new fields
  d.sl_config=next();d.sl_config2=next();d.sl_config3=next()&0x3fffffffu;
  // Reserved line overlay intervals can index outside production tables;
  // restrict to documented row/column ranges for a meaningful comparison.
  d.sl_config3=(d.sl_config3&~((7u<<18)|(15u<<21)))|((next()%6)<<18)|((next()%10)<<21);
  for(unsigned n=0;n<1024;n++){
   d.ext_R_i=next()%256;d.ext_G_i=next()%256;d.ext_B_i=next()%256;tick(d);
   if(n>32){
    if(d.R_o!=d.R_o_baseline||d.G_o!=d.G_o_baseline||d.B_o!=d.B_o_baseline||d.DE_o!=d.DE_o_baseline||d.HSYNC_o!=d.HSYNC_o_baseline||d.VSYNC_o!=d.VSYNC_o_baseline||d.xpos_o!=d.xpos_o_baseline||d.ypos_o!=d.ypos_o_baseline)
     throw std::runtime_error("1.12 bypass regression");
    bypass++;
   }
  }
 }
 // All new controls with actual 1.12 timing/crop pipeline, old effects off.
 for(unsigned cfg=0;cfg<64;cfg++)for(unsigned crop=0;crop<2;crop++){
  d.misc_config=cfg<<26;d.sl_config=0;d.sl_config2=0;d.sl_config3=0;
  d.xy_out_config=crop?(24u|(6u<<12)|(1u<<23)):(4095u|(2047u<<12));d.xy_out_config2=crop?4:0;
  std::deque<RGB> queue;RGB prev={0,0,0},older=prev;unsigned count=0;
  for(unsigned n=0;n<4096;n++){
   RGB p={next()%256,next()%256,next()%256};d.ext_R_i=p[0];d.ext_G_i=p[1];d.ext_B_i=p[2];tick(d);queue.push_back(p);
   if(queue.size()<=8)continue;p=queue.front();queue.pop_front();
   bool border=crop&&(d.xpos_o<4||d.xpos_o>=28||d.ypos_o<1||d.ypos_o>=7),visible=d.DE_o&&!border;
   RGB converted,expected;
   for(unsigned c=0;c<3;c++){
    unsigned v=color_oracle(p[c],cfg),soft=cfg>>4;converted[c]=v;
    expected[c]=(count==0||soft==0)?v:soft==1?(3*v+prev[c]+2)/4:(soft==2||count==1)?(v+prev[c]+1)/2:(v+2*prev[c]+older[c]+2)/4;
   }
   if(border)expected={0,0,0};
   if(n>128&&d.DE_o){
    if(RGB{d.R_o,d.G_o,d.B_o}!=expected)throw std::runtime_error("1.12 color/FIR/crop mismatch");
    processed++;if(visible&&count==0)starts++;
   }
   if(!visible){count=0;prev={0,0,0};older=prev;}else{count=std::min(2u,count+1);older=prev;prev=converted;}
  }
 }
 std::cout<<"PASS 1.12 bypass: "<<bypass<<" cycles compared with original RTL\n";
 std::cout<<"PASS 1.12 color/FIR: "<<processed<<" pixels; "<<starts<<" row/crop starts\n";
 std::cout<<"SCOPE: RGB external, linebuffer zero stub, modeled LPM; no boot, ADC or flash qualification\n";
}
