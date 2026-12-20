/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "neogeo_userdata.h"

int main(void)
{
    ude_hdr hdr = {0};
    uint8_t *raw = (uint8_t *)&hdr;

    assert(sizeof(hdr) == 24); /* RV32E and host harness use -fshort-enums. */
    memcpy(hdr.userdata_key, "USRDATA", 8);
    memcpy(hdr.name, "AES profile", 12);
    hdr.type = UDE_PROFILE;
    hdr.num_items = 1;
    assert(neogeo_userdata_header_status(&hdr, UDE_PROFILE) == 0);
    assert(neogeo_userdata_header_status(&hdr, UDE_INITCFG) ==
           NEOGEO_USERDATA_BAD_HEADER);

    memset(&hdr, 0, sizeof(hdr));
    memcpy(hdr.userdata_key, "USRDATA", 8);
    raw[8] = 1;
    raw[9] = 12;
    raw[10] = UDE_PROFILE;
    raw[23] = 72; /* Could masquerade as an item count without the guard. */
    assert(neogeo_userdata_header_status(&hdr, UDE_PROFILE) ==
           NEOGEO_USERDATA_STOCK112);

    for (unsigned i = 0; i < sizeof(hdr); i++)
        raw[i] = neogeo_userdata_reverse8(raw[i]);
    assert(neogeo_userdata_header_status(&hdr, UDE_PROFILE) ==
           NEOGEO_USERDATA_STOCK112);
    for (unsigned i = 0; i < sizeof(hdr); i++)
        raw[i] = neogeo_userdata_reverse8(raw[i]);

    raw[9] = 0;
    raw[10] = UDE_INITCFG;
    assert(neogeo_userdata_header_status(&hdr, UDE_INITCFG) ==
           NEOGEO_USERDATA_STOCK112);
    for (unsigned i = 0; i < sizeof(hdr); i++)
        raw[i] = neogeo_userdata_reverse8(raw[i]);
    assert(neogeo_userdata_header_status(&hdr, UDE_INITCFG) ==
           NEOGEO_USERDATA_STOCK112);

    memset(&hdr, 0, sizeof(hdr));
    memcpy(hdr.userdata_key, "USRDATA", 8);
    memset(hdr.name, 'X', sizeof(hdr.name));
    hdr.type = UDE_PROFILE;
    hdr.num_items = 1;
    assert(neogeo_userdata_header_status(&hdr, UDE_PROFILE) ==
           NEOGEO_USERDATA_BAD_HEADER);
    hdr.name[13] = 0;
    hdr.num_items = 0;
    assert(neogeo_userdata_header_status(&hdr, UDE_PROFILE) ==
           NEOGEO_USERDATA_BAD_HEADER);
    hdr.userdata_key[0] = 'X';
    assert(neogeo_userdata_header_status(&hdr, UDE_PROFILE) ==
           NEOGEO_USERDATA_BAD_KEY);
    puts("PASS: stock 1.12 profile/init headers rejected; native header accepted");
    return 0;
}
