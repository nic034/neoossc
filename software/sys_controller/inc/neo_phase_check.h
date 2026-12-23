// SPDX-License-Identifier: GPL-3.0-or-later
// Private to neo_tune_io.h. Only the measurement block sees the other taps.
// A local comparison cannot prove that the current phase is globally optimal.
enum { PC_IDLE, PC_BUSY, PC_OK, PC_TRY, PC_WEAK, PC_MOVING, PC_UNSURE, PC_NA, PC_RATE };
static unsigned phase_state, phase_step, phase_initial;
static const unsigned char phase_taps[] = {0,1,2,0,2,1,0};

static void phase_stop(unsigned status)
{
    if (phase_state==PC_BUSY) tune_control(0);
    phase_state=status;
}

static void phase_begin(void)
{
    phase_stop(PC_NA);
    // A manual scan owns the meter exclusively. Require oversampling. At 2x both neighbours represent the same phase.
    if ((sys_ctrl & NT_ENABLE) || tune_prepare()!=NT_MORE || tune_skip<1) return;
    phase_initial=vmode_in.sampler_phase;
    phase_state=PC_BUSY;
    phase_step=tune_wait=0;
    tune_start=alt_timestamp();
    tune_control(NT_ENABLE);
}

static unsigned phase_sample(const uint32_t *bins)
{
    unsigned slot=phase_taps[phase_step], sum=0, diff=0;
    // The manual search always re-initializes this scratch space.
    for (unsigned j=0; j<8; ++j) {
        sum+=bins[j];
        if (phase_step>=3) diff+=nt_dist(search.bins[slot][j],bins[j]);
        search.bins[phase_step][j]=bins[j];
    }
    if (sum<2048) return PC_WEAK;
    if (diff>sum/100) return PC_MOVING;
    search.scores[phase_step++]=sum;
    if (phase_step<7) return PC_BUSY;

    // Require a repeatable advantage in BOTH passes. Differences inside
    // the dead band do not justify either a recommendation or an OK.
    const uint32_t *s=search.scores;
    unsigned margin0=s[0]/16, margin1=s[6]/16;
    // Opposing strong preferences across the screen suggest sampling
    // drift. Do not recommend a phase change on contradictory evidence.
    unsigned stronger[2]={0,0}, weaker[2]={0,0};
    for (unsigned h=0; h<2; ++h) {
        uint32_t center=nt_half(search.bins[0],h);
        uint32_t last=nt_half(search.bins[6],h);
        if (center<1024 || last<1024 || nt_half(search.bins[3],h)<1024)
            return PC_WEAK;
        for (unsigned k=1; k<=2; ++k) {
            uint32_t side=nt_half(search.bins[k],h);
            uint32_t repeat=nt_half(search.bins[6-k],h);
            // A second pass must agree on each half, not only in total.
            if (side>center+center/16 && repeat>last+last/16) stronger[h]|=1u<<k;
            if (side<center-center/16 && repeat<last-last/16) weaker[h]|=1u<<k;
        }
    }
    if ((stronger[0]&weaker[1]) || (stronger[1]&weaker[0])) return PC_RATE;
    unsigned shared=stronger[0]&stronger[1];
    if (tune_skip==1 && shared!=6) shared=0;
    unsigned better=0;
    for (unsigned k=1; k<=2; ++k) {
        if ((shared&(1u<<k)) && s[k]>s[0]+margin0 && s[6-k]>s[6]+margin1) return PC_TRY;
        if (s[k]+margin0<s[0] && s[6-k]+margin1<s[6]) ++better;
    }
    return better==2 && (weaker[0]&weaker[1])==6 ? PC_OK : PC_UNSURE;
}

static void phase_poll(int cancel)
{
    if (phase_state!=PC_BUSY) return;
    if (cancel || !tune_source() || vmode_in.sampler_phase!=phase_initial) {
        phase_stop(PC_IDLE);
        return;
    }
    uint32_t bins[8];
    // Allow PLL settling at acquisition, then just wait for request release.
    int result=tune_capture(bins,phase_taps[phase_step],phase_step?tune_hz/100:tune_hz/10);
    if (result==NT_MORE) return;
    unsigned state=result<0 ? phase_sample(bins) : PC_NA;
    if (state!=PC_BUSY) {
        phase_stop(state);
        return;
    }
    tune_control(NT_ENABLE|((uint32_t)phase_taps[phase_step]<<25));
    tune_start=alt_timestamp();
    tune_wait=0;
}
