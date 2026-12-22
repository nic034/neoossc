// SPDX-License-Identifier: GPL-3.0-or-later
// Private to av_controller.c. Poll from the menu, never spin on a stopped PCLK.
#include "neo_tune.h"
#define NT_ENABLE (1u<<31)
#define NT_ARM    (1u<<30)
#define NT_ERROR  (1u<<29)
#define NT_READY  (1u<<28)
static neo_search search;
static uint32_t tune_start, tune_hz, tune_field;
static unsigned tune_id, tune_input, tune_lines, tune_width, tune_height;
static unsigned tune_skip, tune_total, tune_wait;

static void tune_control(uint32_t command)
{
    sys_ctrl=(sys_ctrl & 0x07ffffffu) | command;
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
}

static int tune_source(void)
{
    const fe_status_reg fe = {.data=sc->fe_status.data};
    return cm.sync_active && cm.progressive && cm.id>=0 &&
        cm.id==tune_id && cm.avinput==tune_input && (sys_ctrl & VIDGEN_OFF) &&
        (cm.avinput==AV1_RGBs || cm.avinput==AV3_RGBs) &&
        fe.sync_active && !fe.interlace_flag && fe.vtotal==tune_lines &&
        tune_field && nt_dist(sc->fe_status2.pcnt_field,tune_field)<=tune_field/500 &&
        vmode_in.timings.h_active==tune_width && vmode_in.timings.v_active==tune_height &&
        vmode_in.timings.h_total==tune_total && vm_conf.h_skip==tune_skip;
}

static int tune_phase(unsigned phase)
{
    set_sampler_phase(phase,1);
    return (tvp_readreg(TVP_HPLLPHASE)>>3)==tune_adc;
}

int neo_tune_begin(void)
{
    tune_hz=alt_timestamp_freq();
    extern const int num_video_modes_plm;
    if (cm.id<0 || cm.id>=num_video_modes_plm) return NT_SIGNAL;
    tune_id=cm.id;
    tune_input=cm.avinput;
    tune_field=cm.pcnt_field;
    tune_lines=cm.totlines;
    tune_width=vmode_in.timings.h_active;
    tune_height=vmode_in.timings.v_active;
    tune_total=vmode_in.timings.h_total;
    tune_skip=vm_conf.h_skip;
    if (!tune_hz || !tune_source() || (tune_width!=320 && tune_width!=384) ||
        tune_height<200 || tune_height>288 || tune_lines<250 || tune_lines>320)
        return NT_SIGNAL;
    nt_init(&search,vmode_in.sampler_phase);
    tune_wait=0;
    tune_control(NT_ENABLE);
    tune_start=alt_timestamp();
    return NT_MORE;
}

int neo_tune_poll(int cancel, unsigned *progress, unsigned *phase)
{
    uint32_t bins[8], elapsed=(uint32_t)alt_timestamp()-tune_start;
    int result=NT_MORE;
    *progress=search.step;
    if (cancel) result=NT_CANCEL;
    else if (!tune_source() || vmode_in.sampler_phase!=search.phase) result=NT_SIGNAL;
    else if (elapsed>tune_hz/4) result=NT_TIMEOUT;
    else if (!tune_wait) {
        if (elapsed<tune_hz/40 || (sc->rgb_meter & 0x70000000u)) return NT_MORE;
        if ((tvp_readreg(TVP_HPLLPHASE)>>3)!=tune_adc) result=NT_ADC;
        else {
            tune_control(NT_ENABLE|NT_ARM);
            tune_wait=1;
            return NT_MORE;
        }
    } else {
        uint32_t status=sc->rgb_meter;
        if (status & NT_ERROR) result=NT_SIGNAL;
        else if ((status & (NT_ARM|NT_READY))!=(NT_ARM|NT_READY)) return NT_MORE;
        else {
            for (unsigned j=0; j<8; ++j) {
                tune_control(NT_ENABLE|NT_ARM|(j<<27));
                // A stopped pixel clock must not stall the controller.
                unsigned retry=32;
                uint32_t word=0;
                do {
                    word=sc->rgb_meter;
                    if ((word>>22)==((NT_ARM|NT_READY)>>22)+j && sc->rgb_meter==word)
                        break;
                } while (--retry);
                if (!retry) { result=NT_SIGNAL; break; }
                bins[j]=word&0x3fffffu;
            }
            tune_control(NT_ENABLE);
            if (!result && tune_source()) result=nt_submit(&search,bins);
            else result=NT_SIGNAL;
            if (result==NT_MORE) {
                if (tune_phase(search.phase)) {
                    tune_start=alt_timestamp();
                    tune_wait=0;
                    return NT_MORE;
                }
                result=NT_ADC;
            }
        }
    }
    tune_control(0);
    if (result==NT_APPLY && tune_source() && (tvp_readreg(TVP_HPLLPHASE)>>3)==tune_adc)
        video_modes_plm[tune_id].sampler_phase=search.phase;
    else {
        if (result==NT_APPLY) result=NT_ADC;
        if (cm.id==tune_id && cm.avinput==tune_input && (sys_ctrl & VIDGEN_OFF) &&
            !tune_phase(search.initial)) result=NT_ADC;
    }
    *phase=vmode_in.sampler_phase;
    return result;
}
