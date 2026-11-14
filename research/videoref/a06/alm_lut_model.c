/* SPDX-License-Identifier: GPL-3.0-or-later
 * Conditional model of pinned Mistral ALM diagrams, combinational LUT mode.
 * Not a recovered VIDEOREF video effect; excludes arithmetic, FF, timing/polarity.
 * pins: A B C D E0 E1 F0 F1 TF BF. Modes top/bottom enumerate 0..3.
 */
#include <stdint.h>
int rea_alm_lut_model(uint64_t mask,const uint8_t pins[10],unsigned tm,unsigned bm)
{
 if (!pins || tm>3 || bm>3) return -1;
 for (unsigned i=0;i<10;i++) if(pins[i]>1) return -1;
 unsigned a=pins[0],b=pins[1],c=pins[2],d=pins[3];
 unsigned e0=pins[4],e1=pins[5],f0=pins[6],f1=pins[7],tf=pins[8],bf=pins[9];
 unsigned ta=tm==0?e0:tm==1?tf:d,ts=tm<2?0:tm==2?e0:tf;
 unsigned ba=bm==0?e1:bm==1?bf:c,bs=bm<2?1:bm==2?e1:bf;
 unsigned abc=a+2*b+4*c,abd=a+2*b+4*d;
 unsigned cells[4]={ (unsigned)((mask>>(abc+8*ta))&1),
  (unsigned)((mask>>(32+abd+8*ba))&1),
  (unsigned)((mask>>(16+8*ta+abc))&1),
  (unsigned)((mask>>(48+8*ba+abd))&1)};
 return (int)(cells[ts+2*f0]|(cells[bs+2*f1]<<1));
}
/* Three-state interface: 0/1/2 (unknown). Unknowns are unconstrained, not zero. */
int rea_alm_lut_partial(uint64_t mask,const uint8_t pins[10],unsigned tm,unsigned bm,uint8_t out[2])
{
 if (!pins || !out || tm>3 || bm>3) return -1;
 for (unsigned i=0;i<10;i++) if(pins[i]>2) return -1;
 unsigned possible[2]={0,0};
 for(unsigned bits=0;bits<1024;bits++) {
  uint8_t concrete[10];unsigned allowed=1;
  for(unsigned i=0;i<10;i++) {
   concrete[i]=(uint8_t)((bits>>i)&1);
   if(pins[i]<2 && pins[i]!=concrete[i]) { allowed=0;break; }
  }
  if(!allowed) continue;
  unsigned pair=(unsigned)rea_alm_lut_model(mask,concrete,tm,bm);
  possible[0]|=1u<<(pair&1);possible[1]|=1u<<((pair>>1)&1);
 }
 for(unsigned i=0;i<2;i++) out[i]=(uint8_t)(possible[i]==1?0:possible[i]==2?1:2);
 return 0;
}
