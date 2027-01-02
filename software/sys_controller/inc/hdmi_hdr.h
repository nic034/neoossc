// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef NEOOSSC_HDMI_HDR_H
#define NEOOSSC_HDMI_HDR_H
#include <stdint.h>
// Persisted menu codes are separate from CTA-861 EOTF codes.
enum { HDMI_HDR_OFF, HDMI_HDR_HLG, HDMI_HDR_PQ };
static inline uint8_t hdmi_hdr_eotf(unsigned mode)
{
    return mode == HDMI_HDR_HLG ? 3 : mode == HDMI_HDR_PQ ? 2 : 0;
}
#endif
