// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef NEOOSSC_SYNC_TRANSITION_H
#define NEOOSSC_SYNC_TRANSITION_H

#include <stdint.h>

/* A bounded guard for SD progressive/interlaced changes. The five agreeing
 * classifications are inspired by the observed VIDEOREF5X controller behavior;
 * these line ranges and the timeout are specific to the OSSC frontend. */
#define SYNC_IP_REQUIRED_VOTES 5
#define SYNC_IP_MAX_HOLD_POLLS 20

typedef enum {
    SYNC_IP_BYPASS,
    SYNC_IP_HOLD,
    SYNC_IP_ACCEPT
} sync_ip_decision_t;

typedef struct {
    uint16_t candidate_lines;
    uint8_t candidate_progressive;
    uint8_t votes;
    uint8_t hold_polls;
} sync_ip_guard_t;

static inline void sync_ip_guard_reset(sync_ip_guard_t *guard)
{
    guard->candidate_lines = 0;
    guard->candidate_progressive = 0;
    guard->votes = 0;
    guard->hold_polls = 0;
}

static inline unsigned sync_ip_absdiff(unsigned a, unsigned b)
{
    return a > b ? a - b : b - a;
}

static inline int sync_ip_is_sd_transition(unsigned old_lines, unsigned old_progressive,
                                            unsigned new_lines, unsigned new_progressive)
{
    unsigned p_lines, i_lines;

    if (old_progressive == new_progressive)
        return 0;
    p_lines = old_progressive ? old_lines : new_lines;
    i_lines = old_progressive ? new_lines : old_lines;
    return p_lines >= 240 && p_lines <= 330 && i_lines >= 480 && i_lines <= 660 &&
           sync_ip_absdiff(2 * p_lines, i_lines) <= 8;
}

static inline sync_ip_decision_t sync_ip_guard_vote(sync_ip_guard_t *guard,
                                                    unsigned old_lines, unsigned old_progressive,
                                                    unsigned new_lines, unsigned new_progressive)
{
    if (!sync_ip_is_sd_transition(old_lines, old_progressive, new_lines, new_progressive)) {
        sync_ip_guard_reset(guard);
        return SYNC_IP_BYPASS;
    }

    if (guard->votes && guard->candidate_progressive == new_progressive &&
        sync_ip_absdiff(guard->candidate_lines, new_lines) <= 2) {
        if (guard->votes < SYNC_IP_REQUIRED_VOTES)
            guard->votes++;
    } else {
        guard->candidate_lines = new_lines;
        guard->candidate_progressive = new_progressive;
        guard->votes = 1;
    }
    if (guard->hold_polls < SYNC_IP_MAX_HOLD_POLLS)
        guard->hold_polls++;

    /* A noisy but valid transition must not leave the old mode selected
     * forever. After the bounded hold, use the normal OSSC mode path. */
    if (guard->votes >= SYNC_IP_REQUIRED_VOTES ||
        guard->hold_polls >= SYNC_IP_MAX_HOLD_POLLS) {
        sync_ip_guard_reset(guard);
        return SYNC_IP_ACCEPT;
    }
    return SYNC_IP_HOLD;
}

#endif
