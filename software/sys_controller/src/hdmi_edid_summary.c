/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <string.h>
#include "hdmi_edid_summary.h"

static int checksum_ok(const uint8_t block[128])
{
    unsigned sum = 0;
    for (unsigned i = 0; i < 128; ++i) sum += block[i];
    return (sum & 255u) == 0;
}

int hdmi_edid_parse_base(const uint8_t block[128], hdmi_edid_summary_t *out)
{
    static const uint8_t header[8] = {0, 255, 255, 255, 255, 255, 255, 0};
    if (!block || !out || memcmp(block, header, sizeof(header)) || !checksum_ok(block))
        return -1;

    memset(out, 0, sizeof(*out));
    out->extension_count = block[126];
    for (unsigned off = 54; off <= 108; off += 18) {
        const uint8_t *d = block + off;
        unsigned pixel_10khz = d[0] | ((unsigned)d[1] << 8);
        if (pixel_10khz && !out->preferred_width) {
            unsigned ha = d[2] | ((unsigned)(d[4] & 0xf0) << 4);
            unsigned hb = d[3] | ((unsigned)(d[4] & 0x0f) << 8);
            unsigned va = d[5] | ((unsigned)(d[7] & 0xf0) << 4);
            unsigned vb = d[6] | ((unsigned)(d[7] & 0x0f) << 8);
            uint32_t total = (ha + hb) * (va + vb);
            if (ha && va && total) {
                uint64_t hz100 = ((uint64_t)pixel_10khz * 1000000u + total / 2) / total;
                if (hz100 >= 1000 && hz100 <= 24000) {
                    out->preferred_width = ha;
                    out->preferred_height = va;
                    out->preferred_hz_x100 = (uint16_t)hz100;
                }
            }
        } else if (!pixel_10khz && d[3] == 0xfc) {
            unsigned n = 0;
            for (unsigned i = 5; i < 18 && n < sizeof(out->name)-1; ++i) {
                if (d[i] == 10 || d[i] == 13) break;
                out->name[n++] = d[i] >= 32 && d[i] <= 126 ? (char)d[i] : '?';
            }
            while (n && out->name[n-1] == ' ') --n;
            out->name[n] = 0;
        }
    }
    return 0;
}

int hdmi_edid_parse_cta(const uint8_t block[128], hdmi_edid_summary_t *out)
{
    if (!block || !out || block[0] != 2 || block[1] < 3 || !checksum_ok(block))
        return -1;
    unsigned end = block[2] ? block[2] : 4;
    if (end < 4 || end > 127) return -1;
    hdmi_edid_summary_t next = *out;
    next.cta_valid = 1;
    /* CTA extension byte 3: YCbCr 4:4:4 on bit 5, 4:2:2 on bit 4. */
    next.cta_ycbcr444 |= !!(block[3] & 0x20);
    next.cta_ycbcr422 |= !!(block[3] & 0x10);
    next.basic_audio |= (block[3] >> 6) & 1;
    for (unsigned pos = 4; pos < end;) {
        unsigned tag = block[pos] >> 5;
        unsigned len = block[pos] & 31;
        if (pos + 1 + len > end) return -1;
        const uint8_t *p = block + pos + 1;
        if (tag == 1) {
            for (unsigned i = 0; i + 2 < len; i += 3) {
                if ((p[i] >> 3) == 1) {
                    unsigned channels = (p[i] & 7) + 1;
                    if (channels > next.pcm_channels) next.pcm_channels = channels;
                    next.pcm_rates |= p[i+1];
                }
            }
        } else if (tag == 7 && len >= 2) {
            if (p[0] == 6 && len >= 3) {
                next.pq |= !!(p[1] & 4);
                next.hlg |= !!(p[1] & 8);
            } else if (p[0] == 5) {
                next.bt2020_rgb |= !!(p[1] & 0x80);
            }
        }
        pos += 1 + len;
    }
    *out = next;
    return 0;
}
