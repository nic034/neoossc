#include "neo_screensaver.h"
#include <assert.h>
#include <stdint.h>
#include <stdio.h>

int main(void)
{
    neo_screensaver_t s = {0};
    const uint32_t hz = 27000000u;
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
    puts("PASS 60 s activation, bounce, immediate cancellation, timer rebase");
}
