/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef NEOGEO_METER_H_
#define NEOGEO_METER_H_

#include <stdint.h>

/* Approximate observed peak-to-peak voltage at the TVP7002 analog input.
 * The TVP7002's nominal 1 Vpp ADC full scale, coarse gain (5 + NCG)/10 and
 * post-ADC fine gain (256 + NFG)/256 give this inverse conversion from its
 * 8-bit RGB output. This is scene-dependent and not a connector measurement.
 * The numerator stays below 653 million for every 8-bit swing. */
static inline uint16_t neogeo_meter_mvpp(uint8_t swing, uint8_t coarse_gain,
                                          uint8_t fine_gain)
{
    const uint32_t denominator = 255u * (5u + (coarse_gain & 15u)) *
                                 (256u + fine_gain);
    return (uint16_t)(((uint32_t)swing * 2560000u + denominator/2u) /
                      denominator);
}

#endif
