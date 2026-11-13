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

#endif
