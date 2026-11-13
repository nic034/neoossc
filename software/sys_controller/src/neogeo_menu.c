/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "menu.h"
#include "neogeo_menu.h"
#include "neogeo_presets.h"

extern avconfig_t tc;

static int neogeo_pixels(void)
{
    return neogeo_crt_apply(&tc, NEOGEO_CRT_PIXELS);
}

static int neogeo_arcade(void)
{
    return neogeo_crt_apply(&tc, NEOGEO_CRT_ARCADE);
}

static int neogeo_rgb_grille(void)
{
    return neogeo_crt_apply(&tc, NEOGEO_CRT_RGB_GRILLE);
}

/* These are actions, not a persisted mode selector: after a manual adjustment
 * no stale preset name is displayed as though it still described the output.
 * Every action fits the 16-column LCD and the existing OSD navigation model.
 */
MENU(menu_neogeo_crt, P99_PROTECT({ \
    { "<Clean pixels>", OPT_FUNC_CALL, { .fun = { neogeo_pixels, NULL } } },
    { "<Arcade lines>", OPT_FUNC_CALL, { .fun = { neogeo_arcade, NULL } } },
    { "<RGB grille>",   OPT_FUNC_CALL, { .fun = { neogeo_rgb_grille, NULL } } },
}))
