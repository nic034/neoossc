/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "neogeo_presets.h"
#include "menu.h"
#include "neogeo_menu.h"
#include "neogeo_meter.h"

/* sysconfig.h disables printf in firmware builds; puts remains available. */
avconfig_t tc;

static const size_t owned[] = {
    offsetof(avconfig_t, sl_mode), offsetof(avconfig_t, sl_type),
    offsetof(avconfig_t, sl_hybr_str), offsetof(avconfig_t, sl_method),
    offsetof(avconfig_t, sl_str),
    offsetof(avconfig_t, sl_id),
    offsetof(avconfig_t, shmask_mode), offsetof(avconfig_t, shmask_str)
};

static void check_unowned(const avconfig_t *before, const avconfig_t *after)
{
    const unsigned char *b = (const unsigned char *)before;
    const unsigned char *a = (const unsigned char *)after;
    size_t i, j;
    for (i = 0; i < sizeof(*before); ++i) {
        for (j = 0; j < sizeof(owned)/sizeof(*owned); ++j)
            if (i == owned[j])
                break;
        if (j == sizeof(owned)/sizeof(*owned))
            assert(a[i] == b[i]);
    }
}

static void check_values(const avconfig_t *c, int p)
{
    static const unsigned char mode[] = {0, 1, 1, 1, 1, 0, 0, 1};
    static const unsigned char strength[] = {7, 7, 5, 7, 7, 7, 7, 7};
    static const unsigned char hybrid[] = {0, 8, 8, 8, 8, 0, 0, 8};
    static const unsigned char mask[] = {0, 0, SHMASK_NG_RGB, SHMASK_NG_RGB, SHMASK_NG_SLOT, SHMASK_NG_RGB, SHMASK_NG_BGR, 0};
    static const unsigned char type[] = {0, 0, 0, SL_TYPE_BEAM, SL_TYPE_BEAM, 0, 0, SL_TYPE_BEAM};
    assert(c->sl_mode == mode[p]);
    assert(c->sl_str == strength[p]);
    assert(c->sl_hybr_str == hybrid[p]);
    assert(c->shmask_mode == mask[p]);
    assert(c->sl_type == type[p] && c->sl_method == 0);
    assert(c->sl_id == 0 && c->shmask_str == 7);
    assert(c->sl_str <= SCANLINESTR_MAX);
    assert(c->shmask_str <= SCANLINESTR_MAX);
    assert(c->sl_hybr_str <= SL_HYBRIDSTR_MAX);
}

int main(void)
{
    avconfig_t before, result, twice;
    unsigned int seed;
    int p, q;
    size_t i;

    /* Every possible byte seed exercises non-default settings and all fields,
     * including custom scanlines, AFE, audio, HDMI and line multiplier options.
     */
    for (seed = 0; seed < 256; ++seed) {
        for (i = 0; i < sizeof(before); ++i)
            ((unsigned char *)&before)[i] = (unsigned char)(seed + 37*i);
        for (p = 0; p < NEOGEO_CRT_PRESET_COUNT; ++p) {
            result = before;
            assert(neogeo_crt_apply(&result, (neogeo_crt_preset_t)p) == 0);
            check_values(&result, p);
            check_unowned(&before, &result);
            twice = result;
            assert(neogeo_crt_apply(&twice, (neogeo_crt_preset_t)p) == 0);
            assert(memcmp(&twice, &result, sizeof(result)) == 0);
            for (q = 0; q < NEOGEO_CRT_PRESET_COUNT; ++q) {
                twice = result;
                assert(neogeo_crt_apply(&twice, (neogeo_crt_preset_t)q) == 0);
                check_values(&twice, q);
                check_unowned(&before, &twice);
            }
        }
    }
    puts("PASS: all eight 240p looks preserve non-effect bytes and satisfy values");
    puts("PASS: repeated applications are idempotent");
    puts("PASS: preset transitions do not inherit stale effect values");

    memset(&before, 0xa5, sizeof(before));
    for (p = NEOGEO_CRT_PRESET_COUNT; p < 256; ++p) {
        result = before;
        assert(neogeo_crt_apply(&result, (neogeo_crt_preset_t)p) == -1);
        assert(memcmp(&before, &result, sizeof(before)) == 0);
    }
    result = before;
    assert(neogeo_crt_apply(&result, (neogeo_crt_preset_t)-1) == -1);
    assert(memcmp(&before, &result, sizeof(before)) == 0);
    assert(neogeo_crt_apply(NULL, NEOGEO_CRT_PIXELS) == -1);
    puts("PASS: invalid preset IDs and NULL rejected without mutation");

    /* Call the production menu table's real function pointers. */
    assert(menu_neogeo_crt.num_items == NEOGEO_CRT_PRESET_COUNT);
    const unsigned menu_presets[] = {NEOGEO_CRT_PIXELS, NEOGEO_CRT_ARCADE,
        NEOGEO_CRT_ARCADE_BEAM, NEOGEO_CRT_RGB_GRILLE,
        NEOGEO_CRT_BEAM_GRILLE, NEOGEO_CRT_BEAM_SLOT,
        NEOGEO_CRT_LCD_RGB, NEOGEO_CRT_LCD_BGR};
    for (p = 0; p < menu_neogeo_crt.num_items; ++p) {
        const menuitem_t *item = &menu_neogeo_crt.items[p];
        assert(strlen(item->name) <= 16);
        assert(item->type == OPT_FUNC_CALL);
        assert(item->fun.arg_info == NULL);
        tc = before;
        assert(item->fun.f() == 0);
        check_values(&tc, menu_presets[p]);
        check_unowned(&before, &tc);
    }
    puts("PASS: all eight production menu actions call the intended presets");
    /* Each preset owns three ADC settings and one FPGA recovery setting. */
    const unsigned char triples[NEOGEO_SYNC_COUNT][3] = {{6,1,0},{65,3,3},{96,3,3}};
    for (unsigned seed=0; seed<256; ++seed) {
        memset(&before, seed, sizeof(before));
        for (p=0; p<NEOGEO_SYNC_COUNT; ++p) {
            result=before; twice=before;
            twice.linelen_tol=triples[p][0];
            twice.pre_coast=triples[p][1];
            twice.post_coast=triples[p][2];
            twice.ng_wide_sync=(p==NEOGEO_SYNC_AES_WIDE);
            assert(neogeo_sync_apply(&result,(neogeo_sync_preset_t)p)==0);
            assert(!memcmp(&result,&twice,sizeof(result)));
        }
        result=before;
        assert(neogeo_sync_apply(&result,NEOGEO_SYNC_COUNT)<0);
        assert(!memcmp(&result,&before,sizeof(result)));
    }
    assert(neogeo_sync_apply(NULL,NEOGEO_SYNC_AES)<0);
    puts("PASS: AES sync presets preserve other bytes");
    result=(avconfig_t){0};
    result.linelen_tol=65; result.pre_coast=result.post_coast=3;
    neogeo_sync_upgrade_legacy(&result,0);
    assert(result.linelen_tol==96 && result.ng_wide_sync==1);
    result.linelen_tol=65; result.ng_wide_sync=0;
    neogeo_sync_upgrade_legacy(&result,1);
    assert(result.linelen_tol==65 && result.ng_wide_sync==0);
    result.linelen_tol=42;
    neogeo_sync_upgrade_legacy(&result,0);
    assert(result.linelen_tol==42 && result.ng_wide_sync==0);
    puts("PASS: legacy AES defaults migrate without overwriting explicit or tuned profiles");
    /* Nominal TVP7002 gain maps a full 8-bit swing to about 0.7 Vpp. */
    assert(neogeo_meter_mvpp(255, 8, 26) == 698);
    assert(neogeo_meter_mvpp(128, 8, 26) == 351);
    assert(neogeo_meter_mvpp(255, 0, 0) == 2000);
    assert(neogeo_meter_mvpp(255, 15, 0) == 500);
    assert(neogeo_meter_mvpp(0, 8, 26) == 0);
    puts("PASS: TVP RGB swing estimate uses configured coarse/fine gains");
    return 0;
}
