//
// Copyright (C) 2017  Markus Hiienkari <mhiienka@niksula.hut.fi>
//
// This file is part of Open Source Scan Converter project.
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <http://www.gnu.org/licenses/>.
//

#include <stdio.h>
#include <stdint.h>
#include <unistd.h>
#include "system.h"
#include "i2c_opencores.h"
#include "pcm1862.h"

inline alt_u32 pcm1862_readreg(alt_u8 regaddr)
{
    //Phase 1
    I2C_start(I2CA_BASE, PCM1862_BASE, 0);
    I2C_write(I2CA_BASE, regaddr, 0);

    //Phase 2
    I2C_start(I2CA_BASE, PCM1862_BASE, 1);
    return I2C_read(I2CA_BASE,1);
}

inline void pcm1862_writereg(alt_u8 regaddr, alt_u8 data)
{
    I2C_start(I2CA_BASE, PCM1862_BASE, 0);
    I2C_write(I2CA_BASE, regaddr, 0);
    I2C_write(I2CA_BASE, data, 1);
}

void pcm_source_sel(pcm_input_t input) {
    alt_u8 adc_ch = 1<<input;

    pcm1862_writereg(PCM1862_ADC1L, (1<<6)|adc_ch);
    pcm1862_writereg(PCM1862_ADC1R, (1<<6)|adc_ch);
}

void pcm_set_stereo_mode(int mono_enable) {
    uint32_t gain;
    int i;
    const uint8_t chregs[] = {0, 1, 6, 7};
    uint32_t stereo_cfg[] = {0x100000, 0x0, 0x0, 0x100000};
    uint32_t mono_cfg[] = {0x0804DC, 0x0804DC, 0x0804DC, 0x0804DC};
    uint32_t *ch_cfg = mono_enable ? mono_cfg : stereo_cfg;

    pcm1862_writereg(PCM1862_PAGESEL, 1);

    for (i=0; i<sizeof(chregs); i++) {
        pcm1862_writereg(PCM1862_DSP2_ADDR, chregs[i]);
        pcm1862_writereg(PCM1862_DSP2_WDATA0, (ch_cfg[i] >> 16) & 0xff);
        pcm1862_writereg(PCM1862_DSP2_WDATA1, (ch_cfg[i] >> 8) & 0xff);
        pcm1862_writereg(PCM1862_DSP2_WDATA2, ch_cfg[i] & 0xff);
        pcm1862_writereg(PCM1862_DSP2_CFG, (1<<0));
        while ((pcm1862_readreg(PCM1862_DSP2_CFG) & ((1<<0)|(1<<2))) != 0) {}
    }

    /*for (i=0; i<12; i++) {
        pcm1862_writereg(0x02, i);
        pcm1862_writereg(0x01, (1<<1));

        while ((pcm1862_readreg(0x01) & (1<<1)) != 0) {}

        gain = pcm1862_readreg(0x08) << 16;
        gain |= pcm1862_readreg(0x09) << 8;
        gain |= pcm1862_readreg(0x0A);

        printf("ch%u gain: 0x%x\n", i, gain);
    }*/

    pcm1862_writereg(PCM1862_PAGESEL, 0);
}

void pcm_set_gain(alt_8 db_gain) {
    alt_8 gain_val = 2*db_gain;

    pcm1862_writereg(PCM1862_PGA1L, gain_val);
    pcm1862_writereg(PCM1862_PGA1R, gain_val);
}

int pcm1862_init()
{
    if (pcm1862_readreg(0x05) != 0x86)
        return 0;

    pcm1862_writereg(PCM1862_PWR_CTRL, 0x75);

    //pcm1862_writereg(0x00, 0xff);
    pcm1862_writereg(PCM1862_CLKCONFIG, 0x90);

    pcm1862_writereg(PCM1862_DSP1_CLKDIV, 0x00);
    pcm1862_writereg(PCM1862_DSP2_CLKDIV, 0x00);
    pcm1862_writereg(PCM1862_ADC_CLKDIV,  0x03);
    pcm1862_writereg(PCM1862_PLLCONFIG, 0x00);
    pcm1862_writereg(PCM1862_DSP_CTRL, 0xB0);

    pcm1862_writereg(PCM1862_PWR_CTRL, 0x70);

    return 1;
}

// PCM186x SLAS831D tables 36, 97-99. The second ADC may NEVER monitor
// either channel already selected by the primary ADC. On PCB 1.8 use
// a separate copy of AV1 audio on AV3 IN (VINL2 and VINR2).
#include "i2c_opencores_regs.h"

static int monitor_cmd(unsigned cmd, unsigned byte)
{
    if (cmd & I2C_OPENCORES_CR_WR_MSK)
        IOWR_I2C_OPENCORES_TXR(I2CA_BASE,byte);
    IOWR_I2C_OPENCORES_CR(I2CA_BASE,cmd);
    for (unsigned n=0;n<2048;n++) {
        unsigned sr=IORD_I2C_OPENCORES_SR(I2CA_BASE);
        if (sr & I2C_OPENCORES_SR_TIP_MSK) continue;
        if ((sr & I2C_OPENCORES_SR_AL_MSK) ||
            ((cmd & I2C_OPENCORES_CR_WR_MSK) && (sr & I2C_OPENCORES_SR_RXNACK_MSK))) break;
        return 0;
    }
    IOWR_I2C_OPENCORES_CR(I2CA_BASE,I2C_OPENCORES_CR_STO_MSK);
    return -1;
}

static int monitor_reg(unsigned reg, int value)
{
    const unsigned start=I2C_OPENCORES_CR_STA_MSK|I2C_OPENCORES_CR_WR_MSK;
    if (monitor_cmd(start,PCM1862_BASE<<1) ||
        monitor_cmd(I2C_OPENCORES_CR_WR_MSK,reg)) return -1;
    if (value>=0)
        return monitor_cmd(I2C_OPENCORES_CR_STO_MSK|I2C_OPENCORES_CR_WR_MSK,value);
    if (monitor_cmd(start,(PCM1862_BASE<<1)|1) ||
        monitor_cmd(I2C_OPENCORES_CR_STO_MSK|I2C_OPENCORES_CR_RD_MSK|I2C_OPENCORES_CR_NACK_MSK,0))
        return -1;
    return IORD_I2C_OPENCORES_RXR(I2CA_BASE)&255;
}

static unsigned monitor_channel;

int pcm_monitor_stop(void)
{
    if (!monitor_channel) return 0;
    if (monitor_reg(PCM1862_ADC2CONFIG,0)) return -1;
    monitor_channel=0;
    return monitor_reg(0x58,0);
}

// A channel settles for a full main loop before sampling. The latches
// are instantaneous, so these bars show relative activity, not dBFS.
int pcm_monitor_read(int *sample)
{
    if (!monitor_channel) {
        if (monitor_reg(PCM1862_PAGESEL,-1)!=0 ||
            monitor_reg(PCM1862_ADC1L,-1)!=0x48 ||
            monitor_reg(PCM1862_ADC1R,-1)!=0x48) return -1;
        monitor_channel=3;
        return monitor_reg(PCM1862_ADC2CONFIG,3) ? -1 : 0;
    }
    unsigned ch=monitor_channel;
    unsigned sel=8|(ch-1); // high-pass data, DC_CH is zero-based
    if (monitor_reg(0x58,sel) || monitor_reg(0x58,sel|16)) return -1;
    int ready=0;
    for (int n=0;n<3;n++) {
        ready=monitor_reg(0x58,-1);
        if (ready<0) return -1;
        if (ready&64) break;
    }
    if (!(ready&64)) return -1;
    int lo=monitor_reg(0x59,-1), hi=monitor_reg(0x5a,-1);
    if (lo<0 || hi<0) return -1;
    *sample=(int16_t)((hi<<8)|lo);
    monitor_channel=7-ch;
    if (monitor_reg(PCM1862_ADC2CONFIG,monitor_channel)) return -1;
    return ch-2;
}
