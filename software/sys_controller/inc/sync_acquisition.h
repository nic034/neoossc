// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef NEOOSSC_SYNC_ACQUISITION_H
#define NEOOSSC_SYNC_ACQUISITION_H
#include <stdint.h>
#include <stdbool.h>

// Policy 0 keeps the saved register value. 1 uses the ordinary two-period
// detector, 2 asks the FPGA to qualify five periods before committing.
enum { NG_FIXED, NG_ADAPTIVE, NG_SLOW };
enum { NG_WIDE_OFF, NG_WIDE_264, NG_WIDE_312, NG_ARCADE };

typedef struct {
    uint8_t level, misses, family, policy;
    bool locked, recovered, started;
    uint32_t last_poll, quiet_ticks;
} ng_acquisition_t;

// All times are elapsed controller timer ticks. The recovered indication
// can stay high for 63 frames. Count its rising edge only once.
static inline uint8_t ng_tolerance(ng_acquisition_t *s, uint32_t now, uint32_t hz,
    unsigned family, unsigned policy, unsigned base, bool preset_coast,
    bool valid, bool interlaced, unsigned lines, unsigned period,
    bool locked, bool recovered)
{
    const unsigned target = family == NG_WIDE_312 ? 312 : 264;
    if ((family != NG_WIDE_264 && family != NG_WIDE_312) ||
        (policy != NG_ADAPTIVE && policy != NG_SLOW) || !preset_coast ||
        base != 96 || !valid || interlaced || lines != target ||
        period < target * 1620u || period > target * 1810u) {
        *s = (ng_acquisition_t){0};
        return base;
    }
    if (!s->started || family != s->family || policy != s->policy) {
        *s = (ng_acquisition_t){ .family = family, .policy = policy,
            .started = true, .last_poll = now, .locked = locked, .recovered = recovered };
        return base;
    }
    // alt_timestamp_start() may restart the timer between polls.
    if (now < s->last_poll)
        s->last_poll = now;
    uint32_t elapsed = now - s->last_poll;
    if (elapsed < hz / 50u)
        return base + s->level * 8u;
    s->last_poll = now;
    // Do not infer a quiet interval from a blocking operation (SD, etc.).
    if (elapsed > hz / 10u) {
        s->quiet_ticks = 0;
        s->misses = 0;
        elapsed = 0;
    }
    bool step = (s->locked && !locked) || (locked && recovered && !s->recovered);
    if (!locked && !step) {
        // Allow slow qualification to finish before widening on startup.
        step = ++s->misses >= 8;
    }
    if (locked || step)
        s->misses = 0;
    if (step && s->level < 2)
        ++s->level;
    if (!locked || recovered || step) {
        s->quiet_ticks = 0;
    } else if (s->level && (s->quiet_ticks += elapsed) >= 2u * hz) {
        --s->level;
        s->quiet_ticks = 0;
    }
    s->locked = locked;
    s->recovered = recovered;
    return base + s->level * 8u;
}
#endif
