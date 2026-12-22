// SPDX-License-Identifier: GPL-3.0-or-later
// Neo Auto Tune calibration experiment. Host only. Never writes registers.
// Input: repeated samples of a stationary one-pixel black/white comb with
// white endpoints and dark margins. No inference from live game content.
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

enum { WIDTH = 384, FRAMES = 4, BAR = 303 };
typedef uint8_t capture[FRAMES][WIDTH];
typedef struct {
    unsigned total, phase, contrast, unstable, peak;
    int center_error;
    bool valid;
} trial;

static trial measure(const capture x, unsigned total, unsigned phase)
{
    trial t = {.total=total, .phase=phase};
    unsigned left=WIDTH, right=0, sum=0;
    for (unsigned i=0; i<WIDTH; ++i) {
        unsigned lo=255, hi=0;
        for (unsigned f=0; f<FRAMES; ++f) {
            if (x[f][i]<lo) lo=x[f][i];
            if (x[f][i]>hi) hi=x[f][i];
        }
        if (hi-lo>12) ++t.unstable;
        if (hi-lo>t.peak) t.peak=hi-lo;
        if (lo>128) {
            if (left==WIDTH) left=i;
            right=i;
        }
    }
    if (t.unstable || !left || right+1>=WIDTH || right<left ||
        right-left+1!=BAR || phase>31 || total<382 || total>386) return t;
    for (unsigned i=left; i<=right; ++i) {
        if ((x[0][i]>128) != ((i-left)%2==0)) return t;
        if (i>left) sum+=abs((int)x[0][i]-x[0][i-1]);
    }
    t.contrast=sum/(BAR-1);
    t.center_error=(int)(left+right)-(WIDTH-1); // units of half a sample
    t.valid=t.contrast>=80;
    return t;
}

// Keep the best and runner-up, independent of sweep order. The caller must
// sample every distinct pair once and keep the original settings on ties.
static bool select_trial(const trial *set, unsigned n, trial *chosen)
{
    unsigned best=0, runner=0, index=0, valid=0;
    for (unsigned i=0; i<n; ++i) {
        if (!set[i].valid) continue;
        ++valid;
        unsigned score=set[i].contrast-set[i].peak;
        if (score>best) { runner=best; best=score; index=i; }
        else if (score>runner) runner=score;
    }
    if (valid<2 || best-runner<4) return false;
    *chosen=set[index];
    return true;
}

int main(void)
{
    capture x={0};
    trial sweep[5*32], result={0};
    unsigned count=0;
    assert(!measure(x,384,0).valid);
    for (int h=382; h<=386; ++h) for (int p=0; p<32; ++p) {
        int amplitude=110-10*abs(h-384)-3*abs(p-12);
        for (unsigned f=0; f<FRAMES; ++f)
            for (unsigned i=0; i<BAR; ++i)
                x[f][44+i]=128+((i%2) ? -amplitude : amplitude);
        sweep[count++]=measure(x,h,p);
    }
    assert(select_trial(sweep,count,&result));
    assert(result.total==384 && result.phase==12 && result.center_error==7);
    sweep[0]=result;
    sweep[0].phase=0;
    assert(!select_trial(sweep,count,&result));
    x[2][44]=0;
    trial fault=measure(x,384,12);
    assert(!fault.valid && fault.unstable==1);
    puts("PASS Neo Auto Tune synthetic comb: rate/phase ranking, centering, flicker, blank and tie rejection");
}
