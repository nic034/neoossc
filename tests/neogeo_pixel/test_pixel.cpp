// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vneogeo_pixel.h"
#include "verilated.h"
#include "oracle.h"
#include <array>
#include <iostream>
#include <stdexcept>
#include <fstream>
#include <vector>
using RGB=std::array<unsigned,3>;
int main(int argc,char**argv){
 Verilated::commandArgs(argc,argv);Vneogeo_pixel d;
 RGB prev={0,0,0},older=prev;unsigned count=0,oldcfg=0,cases=0;
 auto sample=[&](RGB input,unsigned cfg,bool visible,bool reset){
  d.clk=0;d.config_i=cfg;d.visible_i=visible;d.reset_n=reset;
  d.R_i=input[0];d.G_i=input[1];d.B_i=input[2];d.eval();
  unsigned n=(!reset||!visible||cfg!=oldcfg)?0:count,soft=cfg>>4;
  RGB converted,expected;
  for(unsigned c=0;c<3;c++){
   unsigned v=color_oracle(input[c],cfg);converted[c]=v;
   expected[c]=(n==0||soft==0)?v:soft==1?(3*v+prev[c]+2)/4:
       (soft==2||n==1)?(v+prev[c]+1)/2:(v+2*prev[c]+older[c]+2)/4;
  }
  RGB actual={d.R_o,d.G_o,d.B_o};
  if(actual!=expected){std::cerr<<"mismatch cfg="<<cfg<<" n="<<n<<" input="<<input[0]<<" actual="<<actual[0]<<" expected="<<expected[0]<<"\n";throw std::runtime_error("pixel mismatch");}
  d.clk=1;d.eval();oldcfg=cfg;
  if(!reset||!visible){count=0;prev={0,0,0};older=prev;}
  else{count=std::min(2u,n+1);older=prev;prev=converted;}
  cases++;return actual;
 };
 sample({0,0,0},0,false,false);
 if(argc==2){
  std::vector<unsigned char> image(640*384*3);
  for(unsigned id=0;id<4;id++)for(unsigned y=0;y<192;y++){
   unsigned cfg=id==3?48:id;sample({0,0,0},cfg,false,true);
   for(unsigned x=0;x<320;x++){
    unsigned v=x*255/319;RGB pixel={v,v,v};
    if(y>=64&&y<128)pixel=((x/4+y/4)&1)?RGB{255,255,255}:RGB{0,0,0};
    if(y>=128)pixel={x<160?255u:0u,((x/8)&1)?255u:0u,((x/2)&1)?255u:0u};
    RGB out=sample(pixel,cfg,true,true);
    unsigned dest=((y+(id/2)*192)*640+x+(id%2)*320)*3;
    for(unsigned c=0;c<3;c++)image[dest+c]=out[c];
   }
  }
  std::ofstream f(argv[1],std::ios::binary);f<<"P6\n640 384\n255\n";
  f.write(reinterpret_cast<const char*>(image.data()),image.size());
  if(!f)throw std::runtime_error("pixel preview write failed");
  std::cout<<"PASS new pixel-block preview: 245760 RGB pixels checked\n";return 0;
 }
 for(unsigned cfg=0;cfg<64;cfg++){
  // Every input code with three unequal channels. No history for transfer checks.
  for(unsigned v=0;v<256;v++)sample({v,255-v,(v*53)%256},cfg,false,true);
  // Row starts, edges, DC, impulse and configuration transitions.
  for(unsigned row=0;row<12;row++){
   sample({255,0,255},cfg,false,true);
   for(unsigned x=0;x<64;x++){
    unsigned v=row<4?row*85:row<8?(x==19?255:0):(x<32?0:255);
    sample({v,(x*37+row*17)%256,(x+row)%2?255u:0u},cfg,true,true);
   }
  }
 }
 // Sudden config changes and reset while a row remains visible.
 for(unsigned n=0;n<4096;n++)sample({n%256,(n*11)%256,(n*7)%256},n%64,true,n%97!=0);
 for(unsigned mode=0;mode<4;mode++){
  unsigned last=0;
  for(unsigned v=0;v<256;v++){unsigned y=gamma_oracle(v,mode);if(y<last)throw std::runtime_error("nonmonotone gamma");last=y;}
  if(gamma_oracle(0,mode)!=0||gamma_oracle(255,mode)!=255)throw std::runtime_error("gamma endpoints");
 }
 std::cout<<"PASS pixel RTL: "<<cases<<" RGB samples, 64 combinations, transfer codes, row boundaries, impulses, config changes and reset\n";
}
