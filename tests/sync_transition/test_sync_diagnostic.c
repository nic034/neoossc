// SPDX-License-Identifier: GPL-3.0-or-later

#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "sync_diagnostic.h"

int main(void)
{
    const sync_diag_sample_t stable = {
        .v_total = 264,
        .field_ticks = 0x6e9c0,
        .hsync_ticks = 109,
        .h_total = 445,
        .line_tolerance = 96,
        .flags = SYNC_DIAG_AV1 | SYNC_DIAG_VALID | SYNC_DIAG_WIDE_LOCK |
                 SYNC_DIAG_WIDE_ENABLED,
    };
    sync_diag_sample_t loss = stable;
    loss.flags = SYNC_DIAG_AV1 | SYNC_DIAG_WIDE_ENABLED;
    loss.v_total = 263;
    loss.field_ticks = 0x6ea11;
    loss.hsync_ticks = 0;
    sync_diag_capture_t capture = {0};
    char text[SYNC_DIAG_TEXT_LEN + 1];
    uint8_t tiles[SYNC_DIAG_TILES][SYNC_DIAG_TILES];

    assert(!sync_diag_make_qr(&capture, text, tiles));
    sync_diag_observe(&capture, 1, &loss);
    assert(capture.have_sample && !capture.have_stable && !capture.lost);

    sync_diag_observe(&capture, 1, &stable);
    assert(!capture.have_stable);
    sync_diag_observe(&capture, 1, NULL);
    sync_diag_observe(&capture, 1, &stable);
    assert(!capture.have_stable);
    sync_diag_observe(&capture, 1, &stable);
    assert(capture.have_stable && capture.stable.flags == stable.flags);

    sync_diag_sample_t recovered = stable;
    recovered.flags |= SYNC_DIAG_RECOVERED;
    sync_diag_observe(&capture, 1, &recovered);
    assert(!capture.lost && capture.stable.flags == stable.flags);
    sync_diag_observe(&capture, 1, &loss);
    sync_diag_observe(&capture, 1, &stable);
    assert(capture.lost && capture.latest.flags == loss.flags &&
           capture.latest.field_ticks == loss.field_ticks && capture.stable.flags == stable.flags);

    assert(sync_diag_make_qr(&capture, text, tiles));
    assert(strcmp(text, "N2-4AIHN2QRAAN5YDCCDOTQDN") == 0);
    for (unsigned pos = 0; pos < SYNC_DIAG_TILES; ++pos) {
        assert(tiles[0][pos] == 15 && tiles[1][pos] == 15);
        assert(tiles[SYNC_DIAG_TILES-1][pos] == 15 && tiles[SYNC_DIAG_TILES-2][pos] == 15);
        assert(tiles[pos][0] == 15 && tiles[pos][1] == 15);
        assert(tiles[pos][SYNC_DIAG_TILES-1] == 15 && tiles[pos][SYNC_DIAG_TILES-2] == 15);
    }
    // At the top-left finder corner, only the lower right module is white.
    assert(tiles[2][2] == 8);
    capture = (sync_diag_capture_t){0};
    sync_diag_observe(&capture, 1, &stable);
    sync_diag_observe(&capture, 1, &stable);
    const sync_diag_sample_t unavailable = { .flags = SYNC_DIAG_AV3, .line_tolerance = 96 };
    sync_diag_observe(&capture, 2, &unavailable);
    assert(capture.have_sample && !capture.have_stable && !capture.lost);
    assert(sync_diag_make_qr(&capture, text, tiles));
    assert(strcmp(text, "N2-AEAAAAAAAAAAYAAAAAAAAA") == 0);

    capture = (sync_diag_capture_t){0};
    sync_diag_observe(&capture, 1, &stable);
    sync_diag_observe(&capture, 1, &stable);
    sync_diag_sample_t unlocked = stable;
    unlocked.flags &= ~SYNC_DIAG_WIDE_LOCK;
    sync_diag_observe(&capture, 1, &unlocked);
    assert(capture.lost && (capture.latest.flags & SYNC_DIAG_VALID));

    // QR freezes on the first loss. The status panel must keep counting.
    capture=(sync_diag_capture_t){0};
    sync_diag_observe(&capture,1,&stable);
    sync_diag_observe(&capture,1,&stable);
    assert(sync_health_stable(&capture.health));
    sync_diag_observe(&capture,1,&loss);
    sync_diag_observe(&capture,1,&loss);
    sync_diag_observe(&capture,1,&stable);
    sync_diag_observe(&capture,1,&loss);
    assert(capture.health.drops==2 && !sync_health_stable(&capture.health));
    const unsigned refs[][2]={{264,456192},{264,453024},{312,539136},{312,535392},{262,452736}};
    for (unsigned i=0;i<5;i++) {
        unsigned lines=refs[i][0],ticks=refs[i][1],bound=ticks/(4*lines);
        sync_diag_sample_t a=stable;
        a.field_ticks=ticks; a.v_total=lines;
        capture=(sync_diag_capture_t){0};
        sync_diag_observe(&capture,1,&a);
        assert(!sync_health_stable(&capture.health));
        a.field_ticks+=bound;
        sync_diag_observe(&capture,1,&a);
        assert(sync_health_stable(&capture.health));
        assert(sync_health_reference(&capture.health,lines,ticks));
        assert(!sync_health_reference(&capture.health,lines+1,ticks));
        ++a.field_ticks;
        sync_diag_observe(&capture,1,&a);
        assert(!sync_health_stable(&capture.health));
        assert(!sync_health_reference(&capture.health,lines,ticks));
    }
    puts("Sync diagnostic capture and single QR report: passed");
    return 0;
}
