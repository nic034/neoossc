// SPDX-License-Identifier: GPL-3.0-or-later
// Host I2C fixture. The runner inserts the production IT6613 read path.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "sync_diagnostic.h"
#include "hdmi_edid_summary.h"

typedef uint8_t BYTE;
typedef int16_t SHORT;
typedef int SYS_STATUS, BOOL;
enum { FALSE = 0, TRUE = 1, ER_SUCCESS = 0, ER_FAIL = -1 };
#define ErrorF(...) ((void)0)
#define Switch_HDMITX_Bank(n) assert((n) == 0)
#define DelayMS(n) do { delays += (n); } while (0)

/* REGISTERS */
enum fault { OK, UNPLUGGED, UNPLUG_DURING_READ, CLEAR_TIMEOUT, CLEAR_ERROR,
             READ_TIMEOUT, READ_ERROR, LATE_READY, EXT_ERROR, HUNG };
static enum fault fault;
static unsigned delays, fifo_reads, reads, clears, polls, aborts, pointer, hotplugs;
static BYTE regs[256], blocks[6][128];

static void AbortDDC(void) { ++aborts; }

static BYTE HDMITX_ReadI2C_Byte(BYTE addr)
{
    switch (addr) {
    case REG_TX_SYS_STATUS:
        ++hotplugs;
        if (fault == UNPLUGGED || (fault == UNPLUG_DURING_READ && hotplugs > 1))
            return 0;
        return B_HPDETECT;
    case REG_TX_INT_STAT1:
        return (fault == HUNG && clears) ? B_INT_DDC_BUS_HANG : 0;
    case REG_TX_DDC_STATUS:
        ++polls;
        if (regs[REG_TX_DDC_CMD] == CMD_FIFO_CLR) {
            if (fault == CLEAR_TIMEOUT || fault == HUNG || (fault == LATE_READY && polls < 200))
                return 0;
            if (fault == CLEAR_ERROR)
                return B_DDC_DONE | B_DDC_NOACK;
        } else {
            if (fault == READ_TIMEOUT || (fault == LATE_READY && polls < 250))
                return 0;
            if (fault == READ_ERROR || (fault == EXT_ERROR && pointer >= 128))
                return B_DDC_DONE | B_DDC_NOACK;
        }
        return B_DDC_DONE;
    case REG_TX_DDC_READFIFO:
        ++fifo_reads;
        assert(pointer < sizeof(blocks));
        return ((BYTE *)blocks)[pointer++];
    default:
        assert(!"unmodeled register");
        return 0;
    }
}

static void HDMITX_WriteI2C_Byte(BYTE addr, BYTE data)
{
    regs[addr] = data;
    if (addr != REG_TX_DDC_CMD) return;
    polls = 0;
    if (data == CMD_FIFO_CLR) {
        ++clears;
    } else {
        assert(data == CMD_EDID_READ);
        assert(regs[REG_TX_DDC_REQCOUNT] == 32 && regs[REG_TX_DDC_HEADER] == 0xa0);
        pointer = regs[REG_TX_DDC_EDIDSEG] * 256u + regs[REG_TX_DDC_REQOFF];
        ++reads;
    }
}

/* PRODUCTION */

static void reset(enum fault scenario)
{
    fault = scenario;
    delays = fifo_reads = reads = clears = polls = aborts = pointer = hotplugs = 0;
    memset(regs, 0, sizeof(regs));
}

static void checksum(BYTE block[128])
{
    block[127] = 0;
    for (unsigned i = 0; i < 127; i++) block[127] -= block[i];
}

int main(void)
{
    hdmi_edid_summary_t sink;
    sync_diag_context_t report = {0};
    BYTE data[128] = {0};
    for (unsigned i = 1; i < 7; ++i) blocks[0][i] = 255;
    blocks[0][8] = 0x41; blocks[0][9] = 0xac;
    blocks[0][10] = 0x45; blocks[0][11] = 0x85;
    blocks[0][12] = 1; blocks[0][15] = 0xf0;
    blocks[0][126] = 5;
    checksum(blocks[0]);
    for (unsigned i = 1; i <= 5; ++i) {
        blocks[i][0] = 2;
        blocks[i][1] = 3;
        blocks[i][2] = 4;
        blocks[i][3] = i == 4 ? 0x20 : i == 5 ? 0x10 : 0;
        checksum(blocks[i]);
    }

    reset(UNPLUGGED);
    assert(!read_display_edid(&sink, &report) && !reads && !clears);
    reset(UNPLUG_DURING_READ);
    assert(!read_display_edid(&sink, &report) && !report.edid_serial);
    reset(CLEAR_TIMEOUT);
    assert(!GetEDIDData(0, data) && !reads && !fifo_reads && polls == 200);
    reset(CLEAR_ERROR);
    assert(!GetEDIDData(0, data) && !reads && !fifo_reads);
    reset(HUNG);
    assert(!GetEDIDData(0, data) && !reads && aborts == 1);
    reset(READ_TIMEOUT);
    assert(!GetEDIDData(0, data) && delays == 250 && !fifo_reads);
    reset(READ_ERROR);
    assert(!GetEDIDData(0, data) && reads == 1 && !fifo_reads);
    reset(LATE_READY);
    assert(GetEDIDData(4, data) && reads == 4 && delays == 1000);
    assert(!memcmp(data, blocks[4], sizeof(data)));
    reset(EXT_ERROR);
    assert(read_display_edid(&sink, NULL) && !sink.cta_valid && reads == 5);
    reset(OK);
    assert(read_display_edid(&sink, &report) && sink.cta_valid);
    assert(sink.cta_ycbcr444 && !sink.cta_ycbcr422 && reads == 20 && clears == 20);
    assert(report.edid_manufacturer == 0x41ac && report.edid_product == 0x8545);
    assert(report.edid_serial == 0xf0000001u);
    puts("PASS IT6613 DDC: hotplug, disconnect, timeouts, DONE+error, hang, last poll, extensions, ID");
}
