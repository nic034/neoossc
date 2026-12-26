/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef NEOGEO_USERDATA_H_
#define NEOGEO_USERDATA_H_

#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "userdata.h"

#define NEOGEO_USERDATA_BAD_KEY    -2
#define NEOGEO_USERDATA_STOCK112   -3
#define NEOGEO_USERDATA_BAD_HEADER -4
#define NEOGEO_USERDATA_VERIFY     -5
#define NEOGEO_USERDATA_RESERVED   -6
#define NEOGEO_USERDATA_NO_SPACE   -7

/* Stock v1.12 places version {1,12} (profile) or {1,0} (init config)
 * directly after USRDATA. The 1.22 header instead places a 14-byte name
 * there. Stock flash is bit-reversed by the v1.12 driver, so accept either
 * byte order when identifying a protected legacy sector. */
static inline uint8_t neogeo_userdata_reverse8(uint8_t v)
{
    v = (uint8_t)((v >> 4) | (v << 4));
    v = (uint8_t)(((v & 0xccu) >> 2) | ((v & 0x33u) << 2));
    return (uint8_t)(((v & 0xaau) >> 1) | ((v & 0x55u) << 1));
}

static inline int neogeo_userdata_is_stock112(const uint8_t *raw,
                                               ude_type expected_type)
{
    unsigned i;
    int reversed_key = 1;
    for (i = 0; i < 8; i++) {
        if (raw[i] != neogeo_userdata_reverse8((uint8_t)"USRDATA"[i])) {
            reversed_key = 0;
            break;
        }
    }
    if (!memcmp(raw, "USRDATA", 8) && raw[8] == 1 &&
        raw[9] == (expected_type == UDE_PROFILE ? 12 : 0) &&
        raw[10] == expected_type)
        return 1;
    if (reversed_key && raw[8] == neogeo_userdata_reverse8(1) &&
        raw[9] == neogeo_userdata_reverse8(expected_type == UDE_PROFILE ? 12 : 0) &&
        raw[10] == neogeo_userdata_reverse8((uint8_t)expected_type))
        return 1;
    return 0;
}

/* Reject legacy data before interpreting any 1.22 item count/length. */
static inline int neogeo_userdata_header_status(const ude_hdr *hdr,
                                                 ude_type expected_type)
{
    const uint8_t *raw = (const uint8_t *)hdr;
    if (neogeo_userdata_is_stock112(raw, expected_type))
        return NEOGEO_USERDATA_STOCK112;
    if (memcmp(hdr->userdata_key, "USRDATA", 8))
        return NEOGEO_USERDATA_BAD_KEY;
    if (hdr->type != expected_type || hdr->num_items == 0 ||
        memchr(hdr->name, 0, sizeof(hdr->name)) == NULL)
        return NEOGEO_USERDATA_BAD_HEADER;
    return 0;
}

#endif
