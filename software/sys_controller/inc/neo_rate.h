// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef NEO_RATE_H
#define NEO_RATE_H
#include "av_controller.h"
#include "sync_acquisition.h"

// Explicit reference clocks only. Line count alone cannot identify a board.
enum { RATE_OFF, RATE_AES, RATE_CPS2 };
enum { RATE_READY, RATE_NEED_SYNC, RATE_WRONG_LINES, RATE_WRONG_PRESET,
       RATE_BAD_GEOMETRY, RATE_BAD_MODE };
typedef struct {
    uint8_t id, input, active, original_phase, original_adj, original_selector;
    uint16_t lines, original_total, total;
    uint32_t field;
    uint8_t *selector;
} neo_rate_plan;

static inline int rate_source(const neo_rate_plan *p, const avmode_t *s)
{
    uint32_t diff=s->pcnt_field>p->field ? s->pcnt_field-p->field : p->field-s->pcnt_field;
    return s->sync_active && s->progressive && s->avinput==p->input &&
        s->totlines==p->lines && diff<=p->field/500;
}

// Prepare a reversible RAM edit. Do not write flash, change line multiplier,
// alter sync policy or repurpose an unrelated timing slot.
// A NULL plan runs the same validation without staging any changes.
static inline int rate_stage(neo_rate_plan *p, unsigned target, const avmode_t *s,
                             avconfig_t *config, mode_data_t *modes,
                             const mode_data_t *defaults, int count)
{
    if ((p && p->active) || (target!=RATE_AES && target!=RATE_CPS2)) return RATE_BAD_MODE;
    if (!s->sync_active || !s->progressive || s->id<0 || s->id>=count ||
        (s->avinput!=AV1_RGBs && s->avinput!=AV3_RGBs)) return RATE_NEED_SYNC;
    const unsigned cps=target==RATE_CPS2;
    const unsigned lines=cps?262:264, total=cps?512:384, width=cps?384:320;
    // 27 MHz reference, 64 us line +/- 2%. Includes 24 and 24.1678 MHz AES.
    if (s->totlines!=lines || s->pcnt_field<1694u*lines ||
        s->pcnt_field>1762u*lines) return RATE_WRONG_LINES;
    if (cps ? config->ng_wide_sync!=NG_ARCADE :
        (config->ng_wide_sync!=NG_WIDE_OFF && config->ng_wide_sync!=NG_WIDE_264))
        return RATE_WRONG_PRESET;
    unsigned mult=config->pm_240p;
    if (mult>5 || (cps && !mult)) return RATE_BAD_MODE;
    uint8_t *selector=NULL;
    if (cps) {
        uint8_t *choices[]={&config->l2_mode,&config->l3_mode,&config->l4_mode,
                            &config->l5_mode,&config->l6_mode};
        selector=choices[mult-1];
    }
    for (int i=0;i<count;++i) {
        const sync_timings_t *ref=&defaults[i].timings;
        if (ref->v_total!=lines || ref->h_total!=total || ref->h_active!=width) continue;
        mode_data_t *mode=&modes[i];
        sync_timings_t *t=&mode->timings;
        if (mode->group!=GROUP_240P || mode->flags!=defaults[i].flags ||
            t->interlaced || t->v_total!=lines || t->h_active!=width ||
            t->h_synclen+t->h_backporch+width>=total ||
            t->v_active<200 || t->v_active>288 ||
            t->v_synclen+t->v_backporch+t->v_active>=lines ||
            mode->sampler_phase>31) return RATE_BAD_GEOMETRY;

        if (!p) return RATE_READY;
        *p=(neo_rate_plan){.id=i, .input=s->avinput, .field=s->pcnt_field,
            .lines=lines, .total=total, .original_total=t->h_total,
            .original_adj=t->h_total_adj, .original_phase=mode->sampler_phase,
            .selector=selector, .original_selector=selector?*selector:0};
        unsigned next=mult==2?3:2; // The Line3x list has two generic entries.
        if (s->id!=i || t->h_total!=total || t->h_total_adj || (selector && *selector!=next)) {
            p->active=1;
            t->h_total=total;
            t->h_total_adj=0;
            if (selector) *selector=next;
        }
        return RATE_READY;
    }
    return RATE_BAD_MODE;
}

static inline void rate_undo(neo_rate_plan *p, mode_data_t *modes)
{
    if (!p->active) return;
    mode_data_t *mode=&modes[p->id];
    mode->timings.h_total=p->original_total;
    mode->timings.h_total_adj=p->original_adj;
    mode->sampler_phase=p->original_phase;
    if (p->selector) *p->selector=p->original_selector;
    p->active=0;
}
#endif
