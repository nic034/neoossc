// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vscanconverter.h"
#include "verilated.h"
#include <array>
#include <deque>
#include <iostream>
#include <stdexcept>
#include <cstdint>
#include <algorithm>
#include <fstream>
#include <string>
#include <vector>
#include "../neogeo_pixel/oracle.h"
#ifndef INPUT_RGB_LATENCY
#define INPUT_RGB_LATENCY 8
#endif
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
// A settled-pixel preview: real arithmetic, externally supplied spatial words.
// This does not model the shadow-mask RAM or its raster-address latency.
static void preview(Vscanconverter& d,const char* source,const char* destination){
 struct Mask {unsigned w,h;std::vector<unsigned> words;};
 std::array<Mask,4> masks; masks[0]={1,1,{0}};
 std::ifstream in(source);if(!in)throw std::runtime_error("mask input missing");
 for(unsigned id=1;id<4;id++){
  auto& m=masks[id];in>>m.w>>m.h;
  if(!in||m.w<1||m.w>16||m.h<1||m.h>16)throw std::runtime_error("invalid mask dimensions");
  for(unsigned n=0;n<m.w*m.h;n++){unsigned word;in>>word;if(!in||word>0x7ff)throw std::runtime_error("invalid mask word");m.words.push_back(word);}
 }
 std::ofstream out(destination,std::ios::binary);if(!out)throw std::runtime_error("preview output unavailable");
 out<<"P6\n640 384\n255\n";
 for(unsigned y=0;y<384;y++)for(unsigned x=0;x<640;x++){
  unsigned id=(y/192)*2+x/320,px=x%320,py=y%192;auto& m=masks[id];
  unsigned word=m.words[(py%m.h)*m.w+px%m.w];
  RGB p={px*255/319,px*255/319,px*255/319};
  if(py>=64&&py<128)p=((px/4+py/4)&1)?RGB{255,255,255}:RGB{0,0,0};
  if(py>=128){static const RGB bars[]={{255,0,0},{0,255,0},{0,0,255},{255,255,0},{0,255,255},{255,0,255},{255,255,255},{0,0,0}};p=bars[px/40];}
  config(d,0,0,0,false,id!=0,(word>>8)&7,(word>>4)&15,word&15);input(d,p);
  for(unsigned n=0;n<20;n++)tick(d);
  unsigned wait=0;while(!d.DE_o&&wait++<2048)tick(d);
  if(!d.DE_o)throw std::runtime_error("preview has no active output");
  RGB pixel=read(d),expected=oracle(p,0,0,0,false,id!=0,(word>>8)&7,(word>>4)&15,word&15);
  if(pixel!=expected)throw std::runtime_error("preview arithmetic mismatch");
  for(unsigned c:pixel)out.put(static_cast<char>(c));
 }
 if(!out)throw std::runtime_error("preview write failed");
 std::cout<<"PASS settled-pixel mask preview: 245760 actual RTL pixels checked\n";
}

static void check_no_signal_card(const char* destination)
{
 constexpr unsigned width = 720, height = 480, frame_clocks = 858 * 525;
 Vscanconverter d;
 d.reset_n = 1;
 d.hv_out_config = 858u | (width << 12) | (62u << 24);
 d.hv_out_config2 = 60u | (525u << 9) | (height << 20);
 d.hv_out_config3 = 6u | (30u << 4);
 d.xy_out_config = 4095u | (2047u << 12);
 d.testpattern_enable = 1;
 std::vector<RGB> pixels;
 pixels.reserve(width * height);
 unsigned frame_starts = 0, last_start = 0;
 bool old_vsync = false;
 for (unsigned clock = 0; clock < 4 * frame_clocks; ++clock) {
  // An old ADC frame strobe must not reset the free-running card.
  d.frame_change_i = clock % 12345 == 10;
  tick(d);
  if (old_vsync && !d.VSYNC_o) {
   ++frame_starts;
   if (frame_starts >= 3 && clock - last_start != frame_clocks)
    throw std::runtime_error("no-signal 480p timing changed");
   if (frame_starts == 3)
    break;
   last_start = clock;
  }
  old_vsync = d.VSYNC_o;
  if (frame_starts == 2 && d.DE_o)
   pixels.push_back(read(d));
 }
 if (frame_starts != 3 || pixels.size() != width * height)
  throw std::runtime_error("no-signal raster did not produce 720x480 active pixels");

 constexpr RGB bars[] = {{191,191,191}, {191,191,0}, {0,191,191}, {0,191,0},
                         {191,0,191}, {191,0,0}, {0,0,191}, {0,0,0}};
 unsigned title_pixels = 0;
 for (unsigned y = 0; y < height; ++y) {
  for (unsigned x = 0; x < width; ++x) {
   const auto& pixel = pixels[y * width + x];
   const bool panel = x >= 72 && x < 648 && y >= 184 && y < 296;
   const bool title = x >= 144 && x < 576 && y >= 220 && y < 260;
   if (title && pixel == RGB{255,255,255})
    ++title_pixels;
   else if (pixel != (panel ? RGB{0,0,0} : bars[x/90]))
    throw std::runtime_error("incorrect no-signal raster at " + std::to_string(x) + "," + std::to_string(y));
  }
 }
 if (title_pixels < 4000)
  throw std::runtime_error("no-signal title missing");
 if (destination) {
  std::ofstream out(destination, std::ios::binary);
  out << "P6\n720 480\n255\n";
  for (const auto& pixel : pixels)
   for (const auto color : pixel)
    out.put(static_cast<char>(color));
  if (!out)
   throw std::runtime_error("no-signal preview write failed");
 }
 std::cout << "PASS 720x480 free-running no-signal card, eight bars and centered title\n";
}

static void check_frame_grid()
{
 Vscanconverter d;
 d.ext_sync_mode=1;
 d.testpattern_enable=0;
 d.hv_out_config=80u | (64u<<12) | (4u<<24);
 d.hv_out_config2=4u | (40u<<9) | (32u<<20);
 d.hv_out_config3=1u | (1u<<4);
 d.xy_out_config=40u | (24u<<12) | (4u<<23);
 d.xy_out_config2=8u;
 d.misc_config=1u<<24;
 input(d,{50,60,70});
 d.reset_n=0;tick(d);d.reset_n=1;
 d.ext_frame_change_i=1;tick(d);d.ext_frame_change_i=0;
 struct Sample {unsigned x,y;RGB expected;bool seen=false;};
 std::array<Sample,4> sample={{{2,16,{255,32,32}},
                              {8,12,{255,208,32}},
                              {16,12,{0,192,255}},
                              {20,20,{50,60,70}}}};
 for(unsigned n=0;n<3*80*40;n++){
  tick(d);
  if(!d.DE_o)continue;
  for(auto& s:sample)if(d.xpos_o==s.x&&d.ypos_o==s.y){
   if(read(d)!=s.expected)throw std::runtime_error("frame grid color or position mismatch");
   s.seen=true;
  }
 }
 for(const auto& s:sample)if(!s.seen)throw std::runtime_error("frame grid sample missing");
 std::cout<<"PASS live frame guide: raster, picture outline, grid, source\n";
}

int main(int argc,char** argv){
 Verilated::commandArgs(argc,argv);
 check_frame_grid();
 if (argc == 3 && std::string(argv[1]) == "--no-signal-preview") {
  check_no_signal_card(argv[2]);
  return 0;
 }
 Vscanconverter d;
 d.ext_sync_mode=1; d.reset_n=1;
 d.hv_out_config=64 | (32<<12) | (4<<24);
 d.hv_out_config2=4 | (16<<9) | (8<<20);
 d.hv_out_config3=1 | (1<<4);
 d.xy_out_config=4095 | (2047<<12); d.xy_out_config2=0;
 d.ext_frame_change_i=1;tick(d);d.ext_frame_change_i=0;
 // Reach a full raster before checking; uninitialized and border cycles excluded.
 for(int n=0;n<2048;n++)tick(d);
 if(argc==4&&std::string(argv[1])=="--mask-preview"){
  preview(d,argv[2],argv[3]);return 0;
 }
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
   if(queue.size()>INPUT_RGB_LATENCY){auto expected=queue.front();queue.pop_front();
    if(n>32 && d.DE_o){if(read(d)!=expected){std::cerr<<"stream mismatch mode="<<mode<<" n="<<n<<"\n";return 1;}stream++;}
   }
  }
 }
 unsigned color_stream=0;
 for(unsigned cfg=0;cfg<16;cfg++){
  config(d,7,8,0,true,true,4,7,8);d.misc_config|=cfg<<25;
  std::deque<RGB> queue;
  for(unsigned n=0;n<2048;n++){
   RGB p={next()%256,next()%256,next()%256};input(d,p);tick(d);
   for(auto& c:p)c=color_oracle(c,cfg);
   queue.push_back(oracle(p,7,8,0,true,true,4,7,8));
   if(queue.size()>INPUT_RGB_LATENCY){auto expected=queue.front();queue.pop_front();
    if(n>32&&d.DE_o){if(read(d)!=expected)throw std::runtime_error("integrated color/mask/scanline alignment");color_stream++;}
   }
  }
 }
 // Compose the history-dependent FIR with the actual pipeline, cropping,
 // mask arithmetic and both scanline methods. Expected history advances on
 // delayed source samples using public output coordinates/DE.
 unsigned fir_stream=0,row_starts=0,border_pixels=0;
 for(unsigned cfg=0;cfg<64;cfg++)for(unsigned crop=0;crop<2;crop++){
  unsigned method=crop,soft=cfg>>4;
  config(d,7,8,method,true,true,4,7,8);d.misc_config|=cfg<<25;
  d.xy_out_config=crop ? (24u | (6u<<12) | (1u<<23)) : (4095u | (2047u<<12));
  d.xy_out_config2=crop ? 4 : 0;
  RGB prev={0,0,0},older=prev;unsigned count=0;
  std::deque<RGB> queue;
  for(unsigned n=0;n<4096;n++){
   RGB p={next()%256,next()%256,next()%256};input(d,p);tick(d);queue.push_back(p);
   if(queue.size()<=INPUT_RGB_LATENCY)continue;
   p=queue.front();queue.pop_front();
   bool border=crop&&(d.xpos_o<4||d.xpos_o>=28||d.ypos_o<1||d.ypos_o>=7);
   bool visible=d.DE_o&&!border;
   RGB converted,filtered;
   for(unsigned c=0;c<3;c++){
    unsigned v=color_oracle(p[c],cfg);converted[c]=v;
    filtered[c]=(count==0||soft==0)?v:soft==1?(3*v+prev[c]+2)/4:
       (soft==2||count==1)?(v+prev[c]+1)/2:(v+2*prev[c]+older[c]+2)/4;
   }
   auto expected=border?RGB{0,0,0}:oracle(filtered,7,8,method,true,true,4,7,8);
   if(n>128&&d.DE_o){
    if(read(d)!=expected){std::cerr<<"FIR pipeline mismatch cfg="<<cfg<<" crop="<<crop
     <<" x="<<d.xpos_o<<" y="<<d.ypos_o<<" n="<<n
     <<" count="<<count<<" actual="<<d.R_o+0<<","<<d.G_o+0<<","<<d.B_o+0
     <<" expected="<<expected[0]<<","<<expected[1]<<","<<expected[2]<<"\n";return 1;}
    fir_stream++;if(visible&&count==0)row_starts++;if(border)border_pixels++;
   }
   if(!visible){count=0;prev={0,0,0};older=prev;}
   else{count=std::min(2u,count+1);older=prev;prev=converted;}
  }
 }
 if(!row_starts||!border_pixels||fir_stream<100000)throw std::runtime_error("missing FIR integration coverage");
 std::cout<<"PASS integrated FIR: "<<fir_stream<<" pixels, "<<row_starts
  <<" row/crop starts, "<<border_pixels<<" borders; 64 settings and two crop/method modes\n";
 std::cout<<"PASS integrated color: "<<color_stream<<" streaming pixels, 16 gamma/level combinations before masks and scanlines\n";
 std::cout<<"PASS production scanconverter: "<<steady<<" steady cases, "<<stream
 <<" streaming pixels; external RGB -> output latency " << INPUT_RGB_LATENCY << " clocks\n";
 check_no_signal_card(nullptr);
 std::cout<<"SCOPE: modeled LPM, external source; capture/linebuffer/HDMI/board excluded\n";
}

