/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "neogeo_presets.h"

int neogeo_crt_apply(avconfig_t *config, neogeo_crt_preset_t preset)
{
    if (!config || (unsigned int)preset >= NEOGEO_CRT_PRESET_COUNT)
        return -1;

    /* Match the existing menu/register encodings. Auto scanlines suppress
     * overlays in passthrough. Keep custom sub-line/column definitions intact.
     * Strength 7 means 8/16 (50%); strength 5 means 6/16 (37.5%).
     */
    config->sl_mode = (preset == NEOGEO_CRT_PIXELS) ? 0 : 1;
    config->sl_type = 0;          /* Horizontal */
    config->sl_method = 0;        /* Multiplication */
    config->sl_altern = 0;        /* Stable alignment */
    config->sl_id = 0;            /* Top */
    config->sl_str = (preset == NEOGEO_CRT_RGB_GRILLE) ? 5 : 7;
    config->sl_hybr_str = (preset == NEOGEO_CRT_PIXELS) ? 0 : 8;
    config->reverse_lpf = 0;      /* No inherited sharpening */
    config->shmask_mode = (preset == NEOGEO_CRT_RGB_GRILLE) ? 1 : 0;
    config->shmask_str = 7;       /* Half-strength existing A-Grille pattern */

    return 0;
}
