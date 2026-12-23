// SPDX-License-Identifier: GPL-3.0-or-later
// Private to neo_tune_io.h. Only the measurement block sees the other taps.
// A local comparison cannot prove that the current phase is globally optimal.
enum { PC_IDLE, PC_BUSY, PC_OK, PC_TRY, PC_WEAK, PC_MOVING, PC_UNSURE, PC_NA };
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
    // A manual scan owns the meter exclusively. Require distinct neighbors.
    if ((sys_ctrl & NT_ENABLE) || tune_prepare()!=NT_MORE || tune_skip<2) return;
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
        if (phase_step<3) search.bins[slot][j]=bins[j];
        else diff+=nt_dist(search.bins[slot][j],bins[j]);
    }
    if (sum<8192) return PC_WEAK;
    if (diff>sum/100) return PC_MOVING;
    search.scores[phase_step++]=sum;
    if (phase_step<7) return PC_BUSY;

    // Require a repeatable advantage in BOTH passes. Differences inside
    // the dead band do not justify either a recommendation or an OK.
    const uint32_t *s=search.scores;
    unsigned margin0=s[0]/16, margin1=s[6]/16;
    unsigned better=0;
    for (unsigned k=1; k<=2; ++k) {
        if (s[k]>s[0]+margin0 && s[6-k]>s[6]+margin1) return PC_TRY;
        if (s[k]+margin0<s[0] && s[6-k]+margin1<s[6]) ++better;
    }
    return better==2 ? PC_OK : PC_UNSURE;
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
