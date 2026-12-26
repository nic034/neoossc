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
