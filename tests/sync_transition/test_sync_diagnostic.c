// SPDX-License-Identifier: GPL-3.0-or-later

#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "sync_diagnostic.h"

int main(int argc, char **argv)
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
    const sync_diag_context_t context = {
        .hdr_selected = 3, .hlg_request = 1, .tvp_hpll2x = 1,
        .duration_s = 60, .sampler_phase = 12, .wide_sync = 1,
        .h_active = 960, .v_active = 720, .h_total = 1140, .v_total = 792,
        .pixel_clock_khz = 53600, .h_backporch = 76, .v_backporch = 28,
        .h_synclen = 64, .v_synclen = 4, .tx_mode = 1,
        .ycbcr_setting = 0, .ycbcr_bt709 = 1, .output_live = 1,
        .edid_valid = 1, .cta_valid = 1, .cta_ycbcr444 = 1,
        .edid_manufacturer = 0x41ac,
        .edid_product = 0x8545, .preferred_width = 3840,
        .preferred_height = 2160, .preferred_hz_x100 = 6000,
        .pq_supported = 1, .firmware_major = 1, .firmware_minor = 22,
        .firmware_tag = 0x1234,
    };
    char text[SYNC_DIAG_TEXT_LEN + 1];
    sync_diag_qr_t qr;
    uint8_t tiles[SYNC_DIAG_TILES][SYNC_DIAG_TILES];

    assert(!sync_diag_make_qr(&capture, &context, text, &qr));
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

    assert(sync_diag_make_qr(&capture, &context, text, &qr));
    for (int row = 0; row < SYNC_DIAG_TILES; ++row)
        for (int col = 0; col < SYNC_DIAG_TILES; ++col)
            tiles[row][col] = sync_diag_tile(&qr, col, row);
    assert(strlen(text) == SYNC_DIAG_TEXT_LEN);
    assert(strncmp(text, "N4-4AIHN2QRAAN5YDCCDOTQDN", 25) == 0);
    puts(text);
    if (argc == 2) {
        FILE *grid = fopen(argv[1], "w");
        assert(grid);
        const char footer[2][32] = {"  please provide this qrcode", "  to the author for diagnosis"};
        for (unsigned row = 0; row < SYNC_DIAG_TILES + 3; ++row) {
            for (unsigned col = 0; col < 32; ++col) {
                unsigned ch = 0;
                if (row < SYNC_DIAG_TILES && col >= 4 && col < 4 + SYNC_DIAG_TILES)
                    ch = tiles[row][col-4];
                else if (row > SYNC_DIAG_TILES)
                    ch = (unsigned char)footer[row-SYNC_DIAG_TILES-1][col];
                fprintf(grid, "%u%c", ch, col == 31 ? '\n' : ' ');
            }
        }
        assert(!fclose(grid));
    }
    for (unsigned pos = 0; pos < SYNC_DIAG_TILES; ++pos) {
        assert(tiles[0][pos] == 15 && tiles[1][pos] == 15);
        assert(tiles[SYNC_DIAG_TILES-1][pos] == 15 && tiles[SYNC_DIAG_TILES-2][pos] == 15);
        assert(tiles[pos][0] == 15 && tiles[pos][1] == 15);
        assert(tiles[pos][SYNC_DIAG_TILES-1] == 15 && tiles[pos][SYNC_DIAG_TILES-2] == 15);
    }
    // At the top-left finder corner, only the lower right module is white.
    assert(tiles[2][2] == 8);
    sync_diag_context_t at_limit = context;
    at_limit.frame_x = at_limit.frame_y = 32;
    at_limit.crop_left = at_limit.crop_right = 16;
    at_limit.v_synclen = 15;
    at_limit.preferred_hz_x100 = 24000;
    at_limit.h_active = 1920;
    at_limit.h_total = 4320;
    at_limit.h_backporch = 1024;
    at_limit.h_total_adj = 19;
    assert(sync_diag_make_qr(&capture, &at_limit, text, &qr));
    puts(text);
    capture = (sync_diag_capture_t){0};
    sync_diag_observe(&capture, 1, &stable);
    sync_diag_observe(&capture, 1, &stable);
    const sync_diag_sample_t unavailable = { .flags = SYNC_DIAG_AV3, .line_tolerance = 96 };
    sync_diag_observe(&capture, 2, &unavailable);
    assert(capture.have_sample && !capture.have_stable && !capture.lost);
    assert(sync_diag_make_qr(&capture, &context, text, &qr));
    assert(strncmp(text, "N4-AEAAAAAAAAAAYAAAAAAAAA", 25) == 0);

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
    // A changed source must not enter the statistics of the frozen loss.
    const unsigned good = capture.health.good;
    sync_diag_observe(&capture, 2, &stable);
    assert(capture.health.good == good && capture.health.incomplete);
    assert(capture.source == 1 && capture.lost && capture.health.interrupted);
    sync_diag_observe(&capture, 1, &stable);
    assert(capture.health.good == good + 1 && !capture.health.interrupted);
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
