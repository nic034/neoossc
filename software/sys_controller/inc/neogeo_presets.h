/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef NEOGEO_PRESETS_H_
#define NEOGEO_PRESETS_H_

#include "avconfig.h"

typedef enum {
    NEOGEO_CRT_PIXELS = 0,
    NEOGEO_CRT_ARCADE,
    NEOGEO_CRT_RGB_GRILLE,
    NEOGEO_CRT_PRESET_COUNT
} neogeo_crt_preset_t;

/* Visual starting points, not measured CRT or RetroTINK emulations.
 * Invalid requests return -1 without writing to config. Successful requests
 * change only effects settings; source timing, sampling, audio and TX stay put.
 * Saving uses the normal OSSC profile mechanism; no new persistent field.
 */
int neogeo_crt_apply(avconfig_t *config, neogeo_crt_preset_t preset);

/* Reconstructed RGBS profiles: reference tolerance/coast triplets from
 * validation/v122/neoossc_122n3.json. No analog amplitude calibration. */
typedef enum {
    NEOGEO_SYNC_STANDARD = 0, NEOGEO_SYNC_AES_CD, NEOGEO_SYNC_MVS,
    NEOGEO_SYNC_COUNT
} neogeo_sync_preset_t;
int neogeo_sync_apply(avconfig_t *config, neogeo_sync_preset_t preset);

#endif
