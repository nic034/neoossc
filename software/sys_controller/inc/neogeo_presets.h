/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef NEOGEO_PRESETS_H_
#define NEOGEO_PRESETS_H_

#include "avconfig.h"

typedef enum {
    NEOGEO_CRT_PIXELS = 0,
    NEOGEO_CRT_ARCADE,
    NEOGEO_CRT_RGB_GRILLE,
    NEOGEO_CRT_BEAM_GRILLE,
    NEOGEO_CRT_BEAM_SLOT,
    NEOGEO_CRT_LCD_RGB,
    NEOGEO_CRT_LCD_BGR,
    NEOGEO_CRT_ARCADE_BEAM,
    NEOGEO_CRT_PRESET_COUNT
} neogeo_crt_preset_t;

/* Visual starting points, not measured CRT or Videoref emulations.
 * Invalid requests return -1 without writing to config. Successful requests
 * change only effects settings; source timing, sampling, audio and TX stay put.
 * Saving uses the normal OSSC profile mechanism; no new persistent field.
 */
int neogeo_crt_apply(avconfig_t *config, neogeo_crt_preset_t preset);

/* RGBS profiles use the TVP7002 line-length tolerance and H-PLL coast
 * registers. AES Wide is an OSSC tuning point, not VIDEOREF code or a measured
 * optimum. No analog amplitude calibration is implied. */
typedef enum {
    NEOGEO_SYNC_STANDARD = 0, NEOGEO_SYNC_AES,
    NEOGEO_SYNC_AES_WIDE,
    NEOGEO_SYNC_COUNT
} neogeo_sync_preset_t;
int neogeo_sync_apply(avconfig_t *config, neogeo_sync_preset_t preset);
void neogeo_sync_upgrade_legacy(avconfig_t *config, int wide_field_present);

#endif
