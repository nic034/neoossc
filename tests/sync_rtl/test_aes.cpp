// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vtvp7002_frontend.h"
#include "verilated.h"
#include <iostream>
#include <stdexcept>
#include <cstdint>
#include <cmath>
struct Generator {
 uint64_t phase=0; unsigned x=0,y=0,frames=0,total; uint32_t master;
 Generator(uint32_t m,unsigned t):total(t),master(m){}
 bool pixel(){phase+=master;if(phase<108000000ull)return false;phase-=108000000ull;return true;}
 void advance(){if(++x==384){x=0;if(++y==total){y=0;frames++;}}}
};
static void tick(Vtvp7002_frontend& d,Generator& g,int fault){
 bool p=g.pixel(),h=g.x>=28,v=g.y>=8;
 // Synthetic stress pulses, not measured AES CSYNC defects.
 if(fault==1 && g.y>64 && g.y<160 && g.x==40)h=false;
 if(fault==2 && g.y>64 && g.y<160 && g.x==350)h=false;
 if(fault==3){h=true;v=true;}
 d.HS_i=d.HSYNC_i=h;d.VS_i=d.VSYNC_i=v;d.R_i=64;d.G_i=128;d.B_i=192;
 d.PCLK_i=0;d.CLK_MEAS_i=0;d.eval();d.PCLK_i=p;d.CLK_MEAS_i=1;d.eval();
 if(p)g.advance();
}
static void frames(Vtvp7002_frontend& d,Generator& g,unsigned n,int fault){
 unsigned until=g.frames+n;while(g.frames<until)tick(d,g,fault);
}
static void scenario(uint32_t master,unsigned total,const char* name){
 Vtvp7002_frontend d;Generator g(master,total);d.reset_n=1;d.vsync_i_type=1;
 d.hv_in_config=384|(320<<12)|(28u<<24);
 d.hv_in_config2=28|((total==312?256:224)<<20);d.hv_in_config3=8|(16<<4);
 frames(d,g,5,0);
 if(!d.sync_active || d.vtotal!=total || d.interlace_flag)throw std::runtime_error("nominal acquisition failed");
 double expected=double(total)*384*108000000/master;
 if(std::abs(double(d.pcnt_field)-expected)>2 || d.hsync_width<124 || d.hsync_width>126)
   throw std::runtime_error("measured period/width outside fixture tolerance");
 std::cout<<"PASS "<<name<<" nominal: vtotal="<<d.vtotal<<" field_ticks="<<d.pcnt_field<<" hs_ticks="<<unsigned(d.hsync_width)<<"\n";
 for(int fault=1;fault<=2;fault++){
  frames(d,g,4,fault);
  std::cout<<"OBSERVED "<<name<<" synthetic_glitch_"<<fault<<": vtotal="<<d.vtotal<<" active="<<unsigned(d.sync_active)<<"\n";
  frames(d,g,4,0);
  if(!d.sync_active||d.vtotal!=total)throw std::runtime_error("glitch reacquisition failed");
 }
 for(unsigned n=0;n<3000000;n++)tick(d,g,3);
 if(d.sync_active)throw std::runtime_error("missing signal not detected");
 frames(d,g,5,0);
 if(!d.sync_active||d.vtotal!=total)throw std::runtime_error("signal reacquisition failed");
 std::cout<<"PASS "<<name<<" loss/reacquisition\n";
}
int main(int argc,char**argv){Verilated::commandArgs(argc,argv);
 scenario(24167829,264,"AES_NTSC");scenario(24167829,312,"AES_PAL");
 std::cout<<"SCOPE: digital ADC-output stimulus; analog slicing, PLL, physical CSYNC and boot not modeled\n";
}
