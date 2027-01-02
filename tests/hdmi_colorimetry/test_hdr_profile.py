#!/usr/bin/env python3
"""Compile the actual default configuration and profile sanitation routines."""
from pathlib import Path
import subprocess
import tempfile
import re

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "software/sys_controller"
source = (APP / "src/avconfig.c").read_text()
profiles = (APP / "src/userdata.c").read_text()
menus = (APP / "src/menu.c").read_text()
start = source.index("const avconfig_t tc_default = {")
initial = source[start:source.index("\n};", start)+3]
start = profiles.index("static void reset_neoossc_profile_fields(void)")
profile = profiles[start:profiles.index("\nstatic void apply_userdata",start)]
assert "UDE_ITEM(86, 124, tc.hdmi_hdr_mode)" in profiles
assert "UDE_ITEM(87, 124, tc.ng_l3_generic)" in profiles
assert "UDE_ITEM(62, 120, tc.full_tx_setup)" in profiles
assert "UDE_ITEM(20, 120, tc.tvp_hpll2x)" in profiles
assert "UDE_ITEM(60, 120, tc.reserved_profile_60)" in profiles
for name in ("hdr_desc", "compatibility_desc", "ng_l3_sampling_desc"):
    values=re.search(r"\b"+name+r"\[\] = \{([^}]+)\}",menus).group(1)
    assert all(len(v)<=16 for v in re.findall(r'"([^"]*)"', values))
for label, field, menu in (("Allow TVP HPLL2x", "tvp_hpll2x", "menu_sync"),
                            ("Full TX setup", "full_tx_setup", "menu_output"),
                            ("HDMI HDR flag", "hdmi_hdr_mode", "menu_output"),
                            ("Line3x sampling", "ng_l3_generic", "menu_lm")):
    table=menus.split(f"MENU({menu},",1)[1].split("}))",1)[0]
    assert re.search(r'"'+label+r'"[^\n]*&tc\.'+field,table)
fixture = '''#include <assert.h>
#include <string.h>
#include <stdint.h>
#include "avconfig.h"
#include "tvp7002.h"
#define DEFAULT_ON 1
avconfig_t tc;
const mode_data_t video_modes_plm_default[1];
uint8_t phase_marks[1];
static unsigned update_cur_vm;
static void invalidate_loaded_arrays(void) {}
static void neogeo_sync_upgrade_legacy(avconfig_t *config,int present) {(void)config;(void)present;}
'''+initial+'\n'+profile+'''
int main(void) {
 assert(tc_default.hdmi_hdr_mode == HDMI_HDR_HLG);
 assert(tc_default.ng_l3_generic == 0);
 assert(tc_default.full_tx_setup == 0 && tc_default.tvp_hpll2x == 0);
 tc=tc_default; tc.hdmi_hdr_mode=HDMI_HDR_OFF; tc.ng_l3_generic=1;
 reset_neoossc_profile_fields(); finish_profile(0);
 assert(tc.hdmi_hdr_mode==HDMI_HDR_HLG && tc.ng_l3_generic==0);
 // Simulate each saved setting overlay after the reset, as apply_userdata does.
 for(unsigned mode=0;mode<=2;mode++) for(unsigned a=0;a<2;a++) for(unsigned b=0;b<2;b++) {
   tc=tc_default; reset_neoossc_profile_fields(); tc.hdmi_hdr_mode=mode;
   tc.full_tx_setup=a; tc.tvp_hpll2x=b; finish_profile(1);
   assert(tc.hdmi_hdr_mode==mode && tc.full_tx_setup==a && tc.tvp_hpll2x==b);
 }
 tc.ng_l3_generic=1; finish_profile(1); assert(tc.ng_l3_generic==1);
 tc.ng_l3_generic=255; tc.hdmi_hdr_mode=255; finish_profile(1);
 assert(tc.hdmi_hdr_mode==HDMI_HDR_OFF && tc.ng_l3_generic==0);
 return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)/"profile.c";p.write_text(fixture)
    exe=Path(tmp)/"profile"
    subprocess.run(["cc","-std=gnu11","-O2","-Wall","-Wextra","-Werror", "-fgnu89-inline", "-Wno-unused-variable", "-fshort-enums",
                    *["-I"+str(x) for x in (APP/"inc",APP/"config",APP/"ic_drivers/tvp7002",APP/"ic_drivers/it6613",
                        ROOT/"software/sys_controller_bsp/HAL/inc")],str(p),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
print("PASS HDR default, compatibility options default Off, old/new profile selections, invalid HDR, menu bindings / widths")
