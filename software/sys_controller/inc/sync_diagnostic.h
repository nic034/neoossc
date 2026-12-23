// SPDX-License-Identifier: GPL-3.0-or-later

#ifndef SYNC_DIAGNOSTIC_H_
#define SYNC_DIAGNOSTIC_H_

#include <stdbool.h>
#include <stdint.h>

#define SYNC_DIAG_TILES 15
#define SYNC_DIAG_TEXT_LEN 25

enum {
    SYNC_DIAG_AV1 = 0,
    SYNC_DIAG_AV2 = 1,
    SYNC_DIAG_AV3 = 2,
    SYNC_DIAG_INTERLACED = 1u << 2,
    SYNC_DIAG_VALID = 1u << 3,
    SYNC_DIAG_WIDE_LOCK = 1u << 4,
    SYNC_DIAG_RECOVERED = 1u << 5,
    SYNC_DIAG_WIDE_ENABLED = 1u << 6,
};

typedef struct {
    uint32_t field_ticks;
    uint16_t v_total, h_total;
    uint8_t hsync_ticks, line_tolerance, flags;
} sync_diag_sample_t;

// Window statistics stay local. The N2 packet still freezes on the first loss.
typedef struct {
    sync_diag_sample_t last_valid;
    uint32_t min_ticks, max_ticks, good, drops;
    bool interrupted, incomplete, varied, recovered, unlocked, interlaced;
} sync_health_t;

typedef struct {
    sync_health_t health;
    sync_diag_sample_t latest, stable;
    uint32_t source;
    bool previous_valid, have_sample, have_stable, lost;
} sync_diag_capture_t;

bool sync_health_stable(const sync_health_t *h);
bool sync_health_reference(const sync_health_t *h, unsigned lines, unsigned ticks);
void sync_diag_observe(sync_diag_capture_t *capture, uint32_t source,
                       const sync_diag_sample_t *sample);
bool sync_diag_make_qr(const sync_diag_capture_t *capture,
                       char text[SYNC_DIAG_TEXT_LEN + 1],
                       uint8_t tiles[SYNC_DIAG_TILES][SYNC_DIAG_TILES]);

void sync_diag_sample_input(sync_diag_capture_t *capture);

#endif
