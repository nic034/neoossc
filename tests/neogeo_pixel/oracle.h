// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <algorithm>
#include <cmath>
static unsigned level_oracle(unsigned v,unsigned mode){
 switch(mode){case 1:return v+(255-v)/32;case 2:return v<=8?0:std::min(255u,(v-8)*17/16);case 3:return (v*15+8)/16;default:return v;}
}
static unsigned gamma_oracle(unsigned v,unsigned mode){
 if(!mode||v==255)return v;
 const double exponents[]={1,0.85,1.15,1.35};
 auto knot=[&](unsigned i){return unsigned(std::lround(255*std::pow(std::min(255u,i*16)/255.,exponents[mode])));};
 return (knot(v/16)*(16-v%16)+knot(v/16+1)*(v%16)+8)/16;
}
static unsigned color_oracle(unsigned v,unsigned cfg){return gamma_oracle(level_oracle(v,(cfg>>2)&3),cfg&3);}
