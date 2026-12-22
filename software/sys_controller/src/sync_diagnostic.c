// SPDX-License-Identifier: GPL-3.0-or-later

#include "sync_diagnostic.h"
#include "qrcodegen.h"

static bool matching_timing(const sync_diag_sample_t *a, const sync_diag_sample_t *b)
{
    if (a->flags != b->flags || a->v_total != b->v_total || a->h_total != b->h_total)
        return false;

    const unsigned lines = a->v_total >> !!(a->flags & SYNC_DIAG_INTERLACED);
    const uint32_t difference = a->field_ticks > b->field_ticks
        ? a->field_ticks - b->field_ticks : b->field_ticks - a->field_ticks;
    return lines && difference <= a->field_ticks / (4u * lines);
}

void sync_diag_observe(sync_diag_capture_t *capture, uint32_t source,
                       const sync_diag_sample_t *sample)
{
    if (capture->lost)
        return;
    if (capture->source != source)
        *capture = (sync_diag_capture_t){ .source = source };
    if (!sample) {
        capture->previous_valid = false;
        return;
    }

    const bool valid = sample->flags & SYNC_DIAG_VALID;
    const bool lost_wide_lock = (capture->stable.flags & SYNC_DIAG_WIDE_LOCK) &&
                                !(sample->flags & SYNC_DIAG_WIDE_LOCK);
    const bool stable_candidate = valid && !(sample->flags & SYNC_DIAG_RECOVERED);
    capture->lost = capture->have_stable && (!valid || lost_wide_lock);

    if (stable_candidate && capture->previous_valid && matching_timing(&capture->latest, sample)) {
        capture->stable = *sample;
        capture->have_stable = true;
    }
    capture->latest = *sample;
    capture->have_sample = true;
    capture->previous_valid = stable_candidate;
}

typedef struct {
    char *next;
    uint32_t bits;
    unsigned available;
} base32_writer_t;

static void append_bits(base32_writer_t *writer, uint32_t value, unsigned length)
{
    static const char alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
    writer->bits = (writer->bits << length) | (value & ((1u << length) - 1));
    writer->available += length;
    while (writer->available >= 5) {
        writer->available -= 5;
        *writer->next++ = alphabet[(writer->bits >> writer->available) & 31u];
    }
}

bool sync_diag_make_qr(const sync_diag_capture_t *capture,
                       char text[SYNC_DIAG_TEXT_LEN + 1],
                       uint8_t tiles[SYNC_DIAG_TILES][SYNC_DIAG_TILES])
{
    if (!capture->have_sample)
        return false;

    const sync_diag_sample_t *sample = &capture->latest;
    const sync_diag_sample_t *stable = &capture->stable;
    uint8_t qr[qrcodegen_BUFFER_LEN_FOR_VERSION(1)];
    uint8_t scratch[qrcodegen_BUFFER_LEN_FOR_VERSION(1)];
    base32_writer_t text_writer = { .next = text + 3 };

    text[0] = 'N';
    text[1] = '2';
    text[2] = '-';
    append_bits(&text_writer, capture->lost, 1);
    append_bits(&text_writer, capture->have_stable, 1);
    append_bits(&text_writer, sample->flags, 7);
    append_bits(&text_writer, sample->v_total, 11);
    append_bits(&text_writer, sample->field_ticks, 20);
    append_bits(&text_writer, sample->hsync_ticks, 8);
    append_bits(&text_writer, sample->h_total, 12);
    append_bits(&text_writer, sample->line_tolerance, 7);
    append_bits(&text_writer, stable->flags >> 2, 4);
    append_bits(&text_writer, stable->v_total, 11);
    append_bits(&text_writer, stable->field_ticks, 20);
    append_bits(&text_writer, stable->hsync_ticks, 8);
    *text_writer.next = '\0';

    // The full 25-character report fits in a single Version 1-L symbol.
    if (!qrcodegen_encodeText(text, scratch, qr, qrcodegen_Ecc_LOW, 1, 1,
                              qrcodegen_Mask_AUTO, false))
        return false;

    // Each 8 x 8 cell carries four 4 x 4 modules. Out-of-range positions
    // are white, including the four-module quiet zone around the QR.
    for (int row = 0; row < SYNC_DIAG_TILES; ++row) {
        for (int col = 0; col < SYNC_DIAG_TILES; ++col) {
            uint8_t white = 0;
            for (int bit = 0; bit < 4; ++bit) {
                const int x = 2 * col + (bit & 1) - 4;
                const int y = 2 * row + (bit >> 1) - 4;
                if (!qrcodegen_getModule(qr, x, y))
                    white |= 1u << bit;
            }
            tiles[row][col] = white;
        }
    }
    return true;
}
