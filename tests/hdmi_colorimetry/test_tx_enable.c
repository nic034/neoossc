#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

#include "hdmi_colorimetry.h"
#include "hdmi_hdr.h"

typedef enum { TX_HDMI_RGB, TX_HDMI_YCBCR444, TX_DVI } tx_mode_t;
enum { PCLK_MEDIUM, PCLK_HIGH };
enum { COLOR_RGB444 = 0, COLOR_YUV444 = 2 };
enum { F_MODE_RGB444 = 0, F_MODE_YUV444 = 2, F_MODE_ITU709 = 16 };
enum { FALSE = 0, TRUE = 1 };

static struct { uint8_t hdmi_ycbcr_cs, hdmi_ar, hdmi_itc, hdmi_hdr_mode, tx_mode; } tc;
static struct {
    int hdmitx_pclk_level;
    struct { uint8_t hdmi_itc, hdmi_ar; } cc;
} cm;
static struct { struct { uint16_t v_active; } timings; uint8_t vic; } vmode_out;
static struct { uint8_t hdmitx_pixr_ifr; } vm_conf;
static unsigned char hdr_sent;
static bool tx_bt709_applied;
static unsigned video_input_mode, video_output_mode, avi_it709, avi_color_mode;
static unsigned video_calls, avi_calls, hdr_calls, disable_gp_calls;
static unsigned last_eotf;

static void SetAVMute(int on) { (void)on; }
static void DisableVideoOutput(void) {}
static void EnableAVIInfoFrame(int on, void *data) { (void)on; (void)data; }
static void EnableGPInfoFrame(int on, void *data) { assert(!on); (void)data; ++disable_gp_calls; }
static void HDMITX_SetHDRInfoFrame(uint8_t eotf) { last_eotf=eotf; ++hdr_calls; }
static void EnableVideoOutput(unsigned level, unsigned input, unsigned output, bool hdmi)
{
    (void)level;
    (void)hdmi;
    video_calls++;
    video_input_mode = input;
    video_output_mode = output;
}
static void HDMITX_SetAVIInfoFrame(uint8_t vic, uint8_t output, uint8_t aspect,
                                   bool it709, bool itc, uint8_t repeat)
{
    (void)vic;
    (void)aspect;
    (void)itc;
    (void)repeat;
    avi_calls++;
    avi_it709 = it709;
    avi_color_mode = output;
}
static void SetupAudio(tx_mode_t mode) { (void)mode; }

/* INSERT_PRODUCTION_TX */

static void check(tx_mode_t mode, uint8_t matrix, uint16_t lines, bool expected709)
{
    tc.hdmi_ycbcr_cs = matrix;
    vmode_out.timings.v_active = lines;
    video_calls = avi_calls = 0;
    TX_enable(mode);
    assert(video_calls == 1);
    assert(video_input_mode == (unsigned)(expected709 ? F_MODE_ITU709 : 0));
    assert(video_output_mode == (unsigned)(mode == TX_HDMI_YCBCR444 ? COLOR_YUV444 : COLOR_RGB444));
    assert(avi_calls == (unsigned)(mode != TX_DVI));
    if (mode != TX_DVI) {
        assert(avi_it709 == (unsigned)expected709);
        assert(avi_color_mode == (unsigned)(mode == TX_HDMI_YCBCR444 ? F_MODE_YUV444 : F_MODE_RGB444));
    }
    assert(tx_bt709_applied == expected709);
}

int main(void)
{
    check(TX_HDMI_YCBCR444, HDMI_YCBCR_AUTO, 480, false);
    check(TX_HDMI_YCBCR444, HDMI_YCBCR_AUTO, 720, true);
    check(TX_HDMI_YCBCR444, HDMI_YCBCR_AUTO, 1080, true);
    check(TX_HDMI_YCBCR444, HDMI_YCBCR_BT601, 720, false);
    check(TX_HDMI_YCBCR444, HDMI_YCBCR_BT709, 480, true);
    check(TX_HDMI_RGB, HDMI_YCBCR_BT709, 720, false);
    check(TX_DVI, HDMI_YCBCR_BT709, 720, false);
    // Default HLG, repeated polls with and without a live input, real TX
    // reinitialization, HLG->PQ->SDR, invalid saved code and DVI transitions.
    tc.hdmi_hdr_mode = HDMI_HDR_HLG;
    hdr_calls = disable_gp_calls = 0;
    TX_enable(TX_HDMI_RGB);
    assert(hdr_calls == 1 && last_eotf == 3 && hdmi_hdr_applied() == 3);
    for (unsigned i=0;i<1000;i++) refresh_hdr(TX_HDMI_RGB);
    assert(hdr_calls == 1 && disable_gp_calls == 1);
    assert(video_calls != 0);
    unsigned video_before = video_calls;
    tc.hdmi_hdr_mode = HDMI_HDR_PQ;
    refresh_hdr(TX_HDMI_RGB);
    assert(hdr_calls == 2 && last_eotf == 2 && hdmi_hdr_applied() == 2);
    assert(video_calls == video_before);
    refresh_hdr(TX_HDMI_RGB);
    assert(hdr_calls == 2);
    tc.hdmi_hdr_mode = HDMI_HDR_OFF;
    refresh_hdr(TX_HDMI_RGB);
    assert(hdmi_hdr_applied() == 0 && disable_gp_calls == 2);
    refresh_hdr(TX_HDMI_RGB);
    assert(disable_gp_calls == 2);
    tc.hdmi_hdr_mode = 255;
    refresh_hdr(TX_HDMI_RGB);
    assert(hdmi_hdr_applied() == 0 && hdr_calls == 2);
    tc.hdmi_hdr_mode = HDMI_HDR_HLG;
    tc.tx_mode = TX_DVI;
    TX_enable(TX_HDMI_RGB); // temporary HDMI boot, saved DVI must never request HDR
    assert(hdmi_hdr_applied() == 0 && hdr_calls == 2);
    TX_enable(TX_DVI);
    assert(hdmi_hdr_applied() == 0 && hdr_calls == 2);
    tc.tx_mode = TX_HDMI_YCBCR444;
    TX_enable(TX_HDMI_YCBCR444);
    assert(hdmi_hdr_applied() == 3 && hdr_calls == 3 && last_eotf == 3);
    TX_enable(TX_HDMI_YCBCR444);
    assert(hdr_calls == 4 && last_eotf == 3);
    puts("HDMI YCbCr colorimetry and HDR EOTF transitions: passed");
    return 0;
}
