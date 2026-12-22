// SPDX-License-Identifier: GPL-3.0-or-later
#include <assert.h>
#include "mask_reader.h"

int main(void)
{
    uint16_t values[16] = {0};
    assert(mask_record("1,16", values, 2, 10) && values[0] == 1 && values[1] == 16);
    assert(mask_record(" 0xA, 00fF ,FFFF, 0000 ", values, 4, 16));
    assert(values[0] == 10 && values[1] == 255 && values[2] == 65535 && !values[3]);
    assert(mask_record("1,2,3,4,5,6,7,8,9,a,b,c,d,e,f,10", values, 16, 16));
    assert(values[15] == 16);
    const char *invalid[] = {"0,1", "17,1", "2,17", "-2,3", "ff,ff", "2,2,2", "1,", "1,,2"};
    for (unsigned i = 0; i < sizeof(invalid)/sizeof(*invalid); ++i)
        assert(!mask_record(invalid[i], values, 2, 10));
    assert(!mask_record("10000", values, 1, 16));
    assert(!mask_record("0x", values, 1, 16));
    assert(!mask_record("ff", values, 17, 16));
    assert(!mask_record("ff", values, 2, 16));
    assert(!mask_record("ffff!", values, 1, 16));
    assert(!mask_record("", values, 1, 16));
    return 0;
}
