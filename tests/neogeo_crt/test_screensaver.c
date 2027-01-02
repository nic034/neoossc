#include "neo_screensaver.h"
#include <assert.h>
#include <stdint.h>
#include <stdio.h>

int main(void)
{
    neo_screensaver_t s = {0};
    const uint32_t hz = 27000000u;
    for (unsigned x=0;x<4096;++x) assert((2731u*x>>13)==x/3u);
    assert(!neo_screensaver_step(&s, 100, hz, 720, 480, 1, 0));
    assert(!neo_screensaver_step(&s, 100 + 59u*hz, hz, 720, 480, 1, 0));
    uint32_t icon = neo_screensaver_step(&s, 100 + 60u*hz, hz, 720, 480, 1, 0);
    assert(icon & 0x80000000u);
    assert(((icon >> 23) & 3) == 1);
    uint32_t moved = neo_screensaver_step(&s, 100 + 60u*hz + hz/10, hz, 720, 480, 1, 0);
    assert((moved & 0xfff) > (icon & 0xfff));
    assert(!neo_screensaver_step(&s, 100 + 60u*hz + hz/10 + 1, hz, 720, 480, 1, 1));
    assert(!neo_screensaver_step(&s, 100 + 61u*hz, hz, 720, 480, 1, 0));
    assert(!neo_screensaver_step(&s, 100 + 62u*hz, hz, 720, 480, 0, 0));
    assert(!neo_screensaver_step(&s, 100 + 62u*hz + 1, hz, 1920, 1080, 1, 0));
    icon = neo_screensaver_step(&s, 100 + 122u*hz + 1, hz, 1920, 1080, 1, 0);
    assert((icon & 0x80000000u) && ((icon >> 23) & 3) == 2);
    // Simulate the timestamp counter rebasing after its scheduled restart.
    s.idle_since -= 100 + 122u*hz + 1;
    s.moved_at -= 100 + 122u*hz + 1;
    assert(neo_screensaver_step(&s, hz/10, hz, 1920, 1080, 1, 0) & 0x80000000u);

    // Check bounds for the 3x enlarged idle logo over repeated bounces.
    const uint16_t resolutions[][2]={{320,240},{720,480},{1280,720},{1920,1080},{1920,1200}};
    for (unsigned r=0;r<sizeof(resolutions)/sizeof(resolutions[0]);++r) {
        neo_screensaver_t size_test={0};
        unsigned w=resolutions[r][0],h=resolutions[r][1],scale=h>=720?2:1;
        unsigned zoom=3u<<scale;
        uint32_t when=0;
        assert(!neo_screensaver_step(&size_test,when,hz,w,h,1,0));
        when+=60u*hz;
        for(unsigned n=0;n<2000;++n,when+=hz/5) {
            if(when>0x80000000u) { size_test.idle_since-=when; size_test.moved_at-=when; when=0; }
            uint32_t word=neo_screensaver_step(&size_test,when,hz,w,h,1,0);
            assert(word>>31);
            unsigned x=(word&0xfff)*zoom, y=((word>>12)&0x7ff)*zoom;
            assert(((word>>23)&3)==scale);
            assert(x>=4u*zoom && y>=4u*zoom);
            assert(x+16u*zoom+4u*zoom<=w && y+16u*zoom+4u*zoom<=h);
        }
    }

    // Main-loop eligibility: opening the menu, acquiring sync and pressing
    // the remote each remove the icon and restart a full idle interval.
    neo_screensaver_t transitions = {0};
    uint32_t t = 0;
    assert(!neo_screensaver_step(&transitions, t, hz, 720, 480, 1, 0));
    t += 60u*hz;
    assert(neo_screensaver_step(&transitions, t, hz, 720, 480, 1, 0));
    assert(!neo_screensaver_step(&transitions, ++t, hz, 720, 480, 0, 0)); // menu opens
    assert(!neo_screensaver_step(&transitions, ++t, hz, 720, 480, 1, 0)); // menu closes
    t += 59u*hz;
    assert(!neo_screensaver_step(&transitions, t, hz, 720, 480, 1, 0));
    t += hz;
    assert(neo_screensaver_step(&transitions, t, hz, 720, 480, 1, 0));
    assert(!neo_screensaver_step(&transitions, ++t, hz, 720, 480, 0, 0)); // signal returns
    assert(!neo_screensaver_step(&transitions, ++t, hz, 720, 480, 1, 0)); // signal lost
    t += 60u*hz;
    assert(neo_screensaver_step(&transitions, t, hz, 720, 480, 1, 0));
    assert(!neo_screensaver_step(&transitions, ++t, hz, 720, 480, 1, 1)); // remote
    assert(!neo_screensaver_step(&transitions, ++t, hz, 720, 480, 1, 0));
    puts("PASS 60 s activation, bounce, menu/sync/remote transitions, timer rebase");
}
