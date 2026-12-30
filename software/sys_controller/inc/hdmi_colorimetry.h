#ifndef HDMI_COLORIMETRY_H
#define HDMI_COLORIMETRY_H

#include <stdbool.h>
#include <stdint.h>

enum {
    HDMI_YCBCR_AUTO = 0,
    HDMI_YCBCR_BT601 = 1,
    HDMI_YCBCR_BT709 = 2,
};

/* Choose from the HDMI output raster, not the 240p source geometry.
 * The IT6613 CSC matrix and AVI InfoFrame must use the same choice. */
static inline bool hdmi_ycbcr_use_bt709(uint8_t setting, uint16_t active_lines)
{
    return setting == HDMI_YCBCR_BT709 ||
           (setting != HDMI_YCBCR_BT601 && active_lines >= 720);
}

#endif
