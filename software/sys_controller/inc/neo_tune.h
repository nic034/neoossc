// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef NEO_TUNE_H
#define NEO_TUNE_H
#include <stdint.h>

// NeoOSSC policy. The CE evidence only covers the measurement, not this search.
enum { NT_MORE, NT_APPLY, NT_KEEP, NT_WEAK, NT_MOVING, NT_SIGNAL, NT_TIMEOUT,
       NT_ADC, NT_CANCEL, NT_COUNT = 26 };
typedef struct {
    uint32_t bins[8][8], scores[8];
    uint8_t phases[8], initial, phase, step, best;
    uint32_t peak, floor, baseline;
} neo_search;

static inline void nt_init(neo_search *s, unsigned phase)
{
    s->initial = s->phase = phase;
    s->step = s->best = 0;
    s->peak = 0;
    s->floor = UINT32_MAX;
    for (unsigned i=0; i<8; ++i) s->phases[i] = (phase+4*i)&31;
}

static inline unsigned nt_dist(uint32_t a, uint32_t b)
{
    return a>b ? a-b : b-a;
}

// Sweep in opposite directions to reject scene changes. Repeat at +/-2,
// then +/-1. Recheck both the starting point and the winner before applying.
static inline int nt_submit(neo_search *s, const uint32_t *bins)
{
    unsigned step=s->step, k=step<16 ? step : (step-16)%4;
    unsigned n=step<16 ? 8 : 2;
    unsigned slot=k<n ? k : 2*n-1-k;
    unsigned sum=0, diff=0;
    if (step>=24) slot=step==24 ? 0 : s->best;
    else if (step>=16) slot+=1;
    for (unsigned j=0; j<8; ++j) {
        sum+=bins[j];
        if (k<n && step<24) s->bins[slot][j]=bins[j];
        else diff+=nt_dist(s->bins[slot][j],bins[j]);
    }
    if (sum<8192) return NT_WEAK;
    if (step>=24 || k>=n) {
        if (diff>sum/20) return NT_MOVING;
        unsigned score=(s->scores[slot]+sum)/2;
        if (step<24) {
            if (score<s->floor) s->floor=score;
            if (score>s->peak) { s->peak=score; s->best=slot; }
        }
    } else s->scores[slot]=sum;
    if (step==24) s->baseline=sum;
    ++s->step;
    if (step==25)
        return s->peak > s->scores[0]+s->scores[0]/25 &&
               sum > s->baseline+s->baseline/25 ? NT_APPLY : NT_KEEP;
    if (step==15 || step==19 || step==23) {
        if (step==15 && s->peak-s->floor<s->peak/10) return NT_WEAK;
        // Reserve slot 0 for the original and 7 for the current winner.
        if (s->best!=7) {
            for (unsigned j=0; j<8; ++j) s->bins[7][j]=s->bins[s->best][j];
            s->scores[7]=s->scores[s->best];
            s->phases[7]=s->phases[s->best];
            s->best=7;
        }
        unsigned d=step==15 ? 2 : 1;
        s->phases[1]=(s->phases[7]+32-d)&31;
        s->phases[2]=(s->phases[7]+d)&31;
    }
    unsigned next=s->step;
    if (next>=24) s->phase=next==24 ? s->initial : s->phases[7];
    else if (next>=16) s->phase=s->phases[1+((next%4==1 || next%4==2)?1:0)];
    else s->phase=s->phases[next<8 ? next : 15-next];
    return NT_MORE;
}
#endif
