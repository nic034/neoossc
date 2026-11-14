/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "avconfig.h"
#include "sc_config_regs.h"
void build_columns(const avconfig_t *,sl_config2_reg *,sl_config3_reg *);
int main(void) {
    unsigned cases=0;
    for(unsigned seed=0;seed<256;seed++)for(unsigned type=0;type<4;type++){
        avconfig_t c;memset(&c,0xa5,sizeof(c));
        c.sl_type=type;c.sl_str=seed&15;
        for(unsigned i=0;i<6;i++)c.sl_cust_c_str[i]=(seed+3*i)%17;
        /* These adjacent bytes must never become columns 7 through 10. */
        c.sl_cust_iv_x=4;c.sl_cust_iv_y=5;c.mask_br=13;c.mask_color=7;
        sl_config2_reg low={.data=0};sl_config3_reg high={.data=0};
        high.sl_iv_x=seed%5;
        build_columns(&c,&low,&high);
        unsigned overlay=0;
        if(type==3){
            for(unsigned i=0;i<6;i++){
                unsigned value=(low.sl_c_str_arr_l>>(4*i))&15;
                assert(value==((c.sl_cust_c_str[i]-1u)&15));
                overlay|=(c.sl_cust_c_str[i]!=0)<<i;
            }
            assert((low.sl_c_str_arr_l>>24)==0);
            assert(high.sl_c_str_arr_h==0);
        }else{
            for(unsigned i=0;i<8;i++)assert(((low.sl_c_str_arr_l>>(4*i))&15)==c.sl_str);
            for(unsigned i=0;i<2;i++)assert(((high.sl_c_str_arr_h>>(4*i))&15)==c.sl_str);
            if(type==1 || type==2)overlay=(1u<<((high.sl_iv_x+1)/2))-1;
        }
        assert(high.sl_c_overlay==overlay);cases++;
    }
    puts("PASS: 1024 production column configurations; adjacent fields never become custom columns");
    assert(cases==1024);return 0;
}
