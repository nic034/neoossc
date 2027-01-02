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

static void health_observe(sync_health_t *h, const sync_diag_sample_t *sample)
{
    if (!sample) {
        h->incomplete=true;
        return;
    }
    const unsigned f=sample->flags;
    if (f & SYNC_DIAG_INTERLACED) h->interlaced=true;
    if (!(f & SYNC_DIAG_VALID) || !sample->field_ticks || !sample->v_total ||
        (f & SYNC_DIAG_INTERLACED)) {
        if (h->good && !h->interrupted) ++h->drops;
        h->interrupted=h->incomplete=true;
        return;
    }
    h->interrupted=false;
    if (f & SYNC_DIAG_RECOVERED) h->recovered=true;
    if ((f & SYNC_DIAG_WIDE_ENABLED) && !(f & SYNC_DIAG_WIDE_LOCK)) h->unlocked=true;
    if (!h->good) h->min_ticks=h->max_ticks=sample->field_ticks;
    else if (sample->v_total!=h->last_valid.v_total || sample->h_total!=h->last_valid.h_total)
        h->varied=true;
    if (!sample->hsync_ticks || !sample->h_total) h->incomplete=true;
    if (sample->field_ticks<h->min_ticks) h->min_ticks=sample->field_ticks;
    if (sample->field_ticks>h->max_ticks) h->max_ticks=sample->field_ticks;
    h->last_valid=*sample;
    ++h->good;
}

// Use the existing QR tolerance (a quarter of one line) over the whole window.
bool sync_health_stable(const sync_health_t *h)
{
    return h->good>=2 && h->last_valid.v_total && !h->incomplete && !h->drops &&
        !h->varied && !h->recovered && !h->unlocked &&
        h->max_ticks-h->min_ticks<=h->min_ticks/(4u*h->last_valid.v_total);
}

bool sync_health_reference(const sync_health_t *h, unsigned lines, unsigned ticks)
{
    if (!lines || !h->good || h->last_valid.v_total!=lines) return false;
    const unsigned delta=ticks/(4u*lines);
    return h->min_ticks>=ticks-delta && h->max_ticks<=ticks+delta;
}

void sync_diag_observe(sync_diag_capture_t *capture, uint32_t source,
                       const sync_diag_sample_t *sample)
{
    if (capture->source != source) {
        // Do not attribute samples from a new path to a frozen loss.
        if (capture->lost) {
            capture->health.incomplete = true;
            return;
        }
        const bool changed=capture->have_sample || capture->health.incomplete;
        *capture=(sync_diag_capture_t){ .source=source };
        capture->health.incomplete=changed;
    }
    health_observe(&capture->health,sample);
    if (capture->lost) return;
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
    uint8_t bits, available;
    uint16_t crc;
} base32_writer_t;

static void append_bits(base32_writer_t *writer, uint32_t value, unsigned length)
{
    static const char alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
    while (length) {
        const unsigned bit = (value >> --length) & 1u;
        const unsigned carry = !!(writer->crc & 0x8000u);
        writer->crc = (uint16_t)((writer->crc << 1) ^ ((carry ^ bit) ? 0x1021u : 0));
        writer->bits = (writer->bits << 1) | bit;
        if (++writer->available == 5) {
            *writer->next++ = alphabet[writer->bits];
            writer->available = writer->bits = 0;
        }
    }
}

static uint32_t capped(uint32_t value, unsigned length)
{
    const uint32_t maximum = (1u << length) - 1u;
    return value < maximum ? value : maximum;
}

bool sync_diag_make_qr(const sync_diag_capture_t *capture,
                       const sync_diag_context_t *context,
                       char text[SYNC_DIAG_TEXT_LEN + 1],
                       sync_diag_qr_t *qr)
{
    if (!capture->have_sample || !context)
        return false;

    const sync_diag_sample_t *sample = &capture->latest;
    const sync_diag_sample_t *stable = &capture->stable;
    _Static_assert(sizeof(qr->bytes) == qrcodegen_BUFFER_LEN_FOR_VERSION(5), "QR size mismatch");
    uint8_t scratch[qrcodegen_BUFFER_LEN_FOR_VERSION(5)];
    base32_writer_t writer = { .next = text + 3, .crc = 0xffffu };

    text[0] = 'N';
    text[1] = '4';
    text[2] = '-';
    // The first 110 bits preserve the N2 sync measurement layout.
    append_bits(&writer, capture->lost, 1);
    append_bits(&writer, capture->have_stable, 1);
    append_bits(&writer, sample->flags, 7);
    append_bits(&writer, sample->v_total, 11);
    append_bits(&writer, sample->field_ticks, 20);
    append_bits(&writer, sample->hsync_ticks, 8);
    append_bits(&writer, sample->h_total, 12);
    append_bits(&writer, sample->line_tolerance, 7);
    append_bits(&writer, stable->flags >> 2, 4);
    append_bits(&writer, stable->v_total, 11);
    append_bits(&writer, stable->field_ticks, 20);
    append_bits(&writer, stable->hsync_ticks, 8);

    const sync_health_t *h = &capture->health;
    const uint8_t health = (h->interrupted ? 1u : 0) | (h->incomplete ? 2u : 0) |
        (h->varied ? 4u : 0) | (h->recovered ? 8u : 0) |
        (h->unlocked ? 16u : 0) | (h->interlaced ? 32u : 0);
    append_bits(&writer, context->duration_s, 6);
    append_bits(&writer, capped(h->good, 10), 10);
    append_bits(&writer, capped(h->drops, 10), 10);
    append_bits(&writer, health, 6);
    append_bits(&writer, h->min_ticks, 20);
    append_bits(&writer, h->max_ticks, 20);

    append_bits(&writer, context->sampler_phase, 5);
    append_bits(&writer, context->sync_vth, 5);
    append_bits(&writer, context->vsync_thold, 8);
    append_bits(&writer, context->pre_coast, 4);
    append_bits(&writer, context->post_coast, 4);
    append_bits(&writer, context->video_lpf, 3);
    append_bits(&writer, context->sync_lpf, 3);
    append_bits(&writer, context->stc_lpf, 3);
    append_bits(&writer, context->ypbpr_cs, 2);
    append_bits(&writer, context->wide_sync, 2);
    append_bits(&writer, context->sync_policy, 2);
    append_bits(&writer, context->genlock, 1);
    append_bits(&writer, context->fit_480, 2);
    append_bits(&writer, context->frame_x, 6);
    append_bits(&writer, context->frame_y, 6);
    append_bits(&writer, context->crop_left, 5);
    append_bits(&writer, context->crop_right, 5);
    append_bits(&writer, context->crop_top, 4);
    append_bits(&writer, context->crop_bottom, 4);
    append_bits(&writer, context->pm_240p, 3);
    append_bits(&writer, context->l2_mode, 3);
    append_bits(&writer, context->l3_mode, 3);
    append_bits(&writer, context->full_vs_bypass, 1);
    append_bits(&writer, context->input_h_active, 12);
    append_bits(&writer, context->input_v_active, 11);

    append_bits(&writer, context->h_active, 12);
    append_bits(&writer, context->v_active, 11);
    append_bits(&writer, context->h_total, 13);
    append_bits(&writer, context->v_total, 12);
    append_bits(&writer, capped(context->pixel_clock_khz, 18), 18);
    append_bits(&writer, context->h_synclen, 8);
    // The video pipeline clamps output V sync length to 15 lines.
    append_bits(&writer, context->v_synclen, 4);
    // Line5x can widen the output porch beyond the input timing limit.
    append_bits(&writer, context->h_backporch, 12);
    append_bits(&writer, context->v_backporch, 11);
    append_bits(&writer, context->vic, 8);
    append_bits(&writer, context->tx_mode, 2);
    append_bits(&writer, context->ycbcr_setting, 2);
    append_bits(&writer, context->ycbcr_bt709, 1);
    append_bits(&writer, context->pq_request, 1);
    append_bits(&writer, context->hdmi_ar, 2);
    append_bits(&writer, context->pixel_repeat, 2);
    append_bits(&writer, context->hdmi_itc, 1);
    append_bits(&writer, context->audio_enabled, 1);
    append_bits(&writer, context->output_live, 1);
    append_bits(&writer, context->h_total_adj, 5);
    append_bits(&writer, context->full_tx_setup, 1);
    append_bits(&writer, context->tx_pixelrep, 2);
    append_bits(&writer, context->hdmi_pr2x_disable, 1);
    append_bits(&writer, context->audio_downsample, 1);

    append_bits(&writer, context->edid_valid, 1);
    append_bits(&writer, context->cta_valid, 1);
    append_bits(&writer, context->cta_ycbcr444, 1);
    append_bits(&writer, context->cta_ycbcr422, 1);
    append_bits(&writer, context->edid_manufacturer, 16);
    append_bits(&writer, context->edid_product, 16);
    append_bits(&writer, context->edid_serial, 32);
    append_bits(&writer, context->preferred_width, 12);
    append_bits(&writer, context->preferred_height, 12);
    append_bits(&writer, context->preferred_hz_x100, 15);
    append_bits(&writer, capped(context->edid_extensions, 4), 4);
    append_bits(&writer, context->pcm_channels, 4);
    append_bits(&writer, context->pcm_rates, 7);
    append_bits(&writer, context->basic_audio, 1);
    append_bits(&writer, context->pq_supported, 1);
    append_bits(&writer, context->hlg_supported, 1);
    append_bits(&writer, context->bt2020_rgb, 1);

    append_bits(&writer, context->firmware_major, 5);
    append_bits(&writer, context->firmware_minor, 7);
    append_bits(&writer, context->firmware_tag, 16);
    append_bits(&writer, context->hdr_selected, 2);
    append_bits(&writer, context->hlg_request, 1);
    append_bits(&writer, context->tvp_hpll2x, 1);
    const uint16_t crc = writer.crc;
    append_bits(&writer, crc, 16);
    // 595 payload bits = 119 Base32 characters + the N4- prefix.
    if (writer.available || writer.next != text + SYNC_DIAG_TEXT_LEN)
        return false;
    *writer.next = '\0';

    return qrcodegen_encodeText(text, scratch, qr->bytes, qrcodegen_Ecc_MEDIUM, 5, 5,
                               qrcodegen_Mask_AUTO, false);
}

// Four modules per tile. qrcodegen treats out-of-bounds modules as white.
uint8_t sync_diag_tile(const sync_diag_qr_t *qr, int col, int row)
{
    if (col < 2 || row < 2 || col >= SYNC_DIAG_TILES-2 || row >= SYNC_DIAG_TILES-2)
        return 15;
    uint8_t white = 0;
    for (int bit = 0; bit < 4; ++bit) {
        const int x = 2 * col + (bit & 1) - 4;
        const int y = 2 * row + (bit >> 1) - 4;
        if (!qrcodegen_getModule(qr->bytes, x, y))
            white |= 1u << bit;
    }
    return white;
}
