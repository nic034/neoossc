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
    config->sl_mode = (preset == NEOGEO_CRT_PIXELS ||
                       preset == NEOGEO_CRT_LCD_RGB ||
                       preset == NEOGEO_CRT_LCD_BGR) ? 0 : 1;
    config->sl_type = (preset == NEOGEO_CRT_BEAM_GRILLE ||
                       preset == NEOGEO_CRT_BEAM_SLOT) ? SL_TYPE_BEAM : 0;
    config->sl_method = 0;        /* Multiplication */
    config->sl_altern = 0;        /* Stable alignment */
    config->sl_id = 0;            /* Top */
    config->sl_str = (preset == NEOGEO_CRT_RGB_GRILLE) ? 5 : 7;
    config->sl_hybr_str = (preset == NEOGEO_CRT_PIXELS ||
                           preset == NEOGEO_CRT_LCD_RGB ||
                           preset == NEOGEO_CRT_LCD_BGR) ? 0 : 8;
    config->reverse_lpf = 0;      /* No inherited sharpening */
    config->shmask_mode = (preset == NEOGEO_CRT_RGB_GRILLE ||
                           preset == NEOGEO_CRT_BEAM_GRILLE ||
                           preset == NEOGEO_CRT_LCD_RGB) ? SHMASK_NG_RGB :
                          (preset == NEOGEO_CRT_BEAM_SLOT) ? SHMASK_NG_SLOT :
                          (preset == NEOGEO_CRT_LCD_BGR) ? SHMASK_NG_BGR : 0;
    config->shmask_str = 7;       /* Half-strength existing A-Grille pattern */

    return 0;
}

/* Set line-length tolerance and H-PLL coast. The TVP7002 data sheet defines
 * register 3Dh as 7-bit (0..127). 96 widens the AES starting point of 65
 * without using the uncalibrated maximum. Other settings stay unchanged. */
int neogeo_sync_apply(avconfig_t *config, neogeo_sync_preset_t preset)
{
    static const unsigned char values[NEOGEO_SYNC_COUNT][3] = {
        {6, 1, 0}, {65, 3, 3}, {96, 3, 3}
    };
    if (!config || (unsigned)preset >= NEOGEO_SYNC_COUNT)
        return -1;
    config->linelen_tol = values[preset][0];
    config->pre_coast = values[preset][1];
    config->post_coast = values[preset][2];
    config->ng_wide_sync = (preset == NEOGEO_SYNC_AES_WIDE);
    return 0;
}

/* Profiles written before the wide setting existed have no explicit choice.
 * Upgrade only the old AES defaults; retain manually tuned analog profiles. */
void neogeo_sync_upgrade_legacy(avconfig_t *config, int wide_field_present)
{
    if (!config || wide_field_present || config->linelen_tol != 65 ||
        config->pre_coast != 3 || config->post_coast != 3)
        return;
    config->linelen_tol = 96;
    config->ng_wide_sync = 1;
}
