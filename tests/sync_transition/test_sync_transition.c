// SPDX-License-Identifier: GPL-3.0-or-later
#include <assert.h>
#include <stdio.h>
#include "sync_transition.h"

static void check_stable_sd_changes(void)
{
    sync_ip_guard_t guard = {0};
    unsigned n;

    for (n = 0; n < 4; ++n)
        assert(sync_ip_guard_vote(&guard, 264, 1, 525 + (n & 1), 0) == SYNC_IP_HOLD);
    assert(sync_ip_guard_vote(&guard, 264, 1, 525, 0) == SYNC_IP_ACCEPT);
    assert(guard.votes == 0);

    for (n = 0; n < 4; ++n)
        assert(sync_ip_guard_vote(&guard, 312, 1, 625, 0) == SYNC_IP_HOLD);
    assert(sync_ip_guard_vote(&guard, 312, 1, 625, 0) == SYNC_IP_ACCEPT);

    for (n = 0; n < 4; ++n)
        assert(sync_ip_guard_vote(&guard, 525, 0, 263 + (n & 1), 1) == SYNC_IP_HOLD);
    assert(sync_ip_guard_vote(&guard, 525, 0, 264, 1) == SYNC_IP_ACCEPT);
}

static void check_false_transition_and_loss(void)
{
    sync_ip_guard_t guard = {0};

    assert(sync_ip_guard_vote(&guard, 264, 1, 525, 0) == SYNC_IP_HOLD);
    assert(sync_ip_guard_vote(&guard, 264, 1, 264, 1) == SYNC_IP_BYPASS);
    assert(guard.votes == 0);
    assert(sync_ip_guard_vote(&guard, 264, 1, 525, 0) == SYNC_IP_HOLD);
    sync_ip_guard_reset(&guard);  // The controller calls this on sync loss/input switch.
    assert(sync_ip_guard_vote(&guard, 264, 1, 525, 0) == SYNC_IP_HOLD);
    assert(guard.votes == 1);
}

static void check_scope_and_bounded_hold(void)
{
    sync_ip_guard_t guard = {0};
    unsigned n;

    assert(sync_ip_guard_vote(&guard, 264, 1, 265, 1) == SYNC_IP_BYPASS);
    assert(sync_ip_guard_vote(&guard, 750, 1, 1125, 0) == SYNC_IP_BYPASS);
    assert(sync_ip_guard_vote(&guard, 264, 1, 625, 0) == SYNC_IP_BYPASS);

    for (n = 0; n < SYNC_IP_MAX_HOLD_POLLS - 1; ++n) {
        unsigned lines = (n & 1) ? 520 : 530;
        assert(sync_ip_guard_vote(&guard, 264, 1, lines, 0) == SYNC_IP_HOLD);
    }
    assert(sync_ip_guard_vote(&guard, 264, 1, 520, 0) == SYNC_IP_ACCEPT);
}

int main(void)
{
    check_stable_sd_changes();
    check_false_transition_and_loss();
    check_scope_and_bounded_hold();
    puts("SD I/P transition guard: passed");
    return 0;
}
