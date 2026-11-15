from importlib.machinery import SourceFileLoader
from pathlib import Path
import json, sys
path=Path(__file__).parents[2]/'tools'/'neoossc_nios2_bench.pyw'
m=SourceFileLoader('neoossc_v7_gui',str(path)).load_module()
app=m.NeoOSSCBenchV2()
app.update()
assert app.v7_last_frame['status']=='FUNCTIONAL_HOST_VIDEO_PREVIEW'
# Scenario loss of sync, user-readable diagnostics.
app.v7_source.set('No input signal');app._update_monitor();app.update()
assert app.v7_last_frame['status']=='NO_SYNC'
# Guest-only mode must stop cleanly instead of drawing host model in disguise.
app.v7_source.set('AES NTSC RGBS');app.v7_control.set('Registres FPGA Nios II')
app._update_monitor();app.update()
assert app.v7_last_frame['status']=='NO_GUEST_VIDEO_CONFIGURATION'
# Exercise GUI button that executes real Nios II guest code and writes SC_CONFIG.
app._load_v7_fpga_guest_demo();app.update()
assert app.v7_last_frame['status']=='FUNCTIONAL_HOST_VIDEO_PREVIEW'
assert app.cpu.bus.sc_written=={6,7,11,12}
# Run guest OSD demo to populate screen, then show modeled video for visibility.
app._load_lcd_guest_demo();app._cpu_run(220);app.update()
assert any(app.cpu.bus.osd_rows(0))
app.v7_control.set('Menu 1.12 (modèle)')
app.v7_source.set('AES NTSC RGBS')
app.v7_pattern.set('Grid / gradient')
app.menu_controller.set_value('sl_mode',2)
app.menu_controller.set_value('sl_str',5)
app.menu_controller.set_value('shmask_mode',1)
app._update_monitor();app.update()
assert app.v7_last_frame['status']=='FUNCTIONAL_HOST_VIDEO_PREVIEW'
import os
if os.getenv('NEOOSSC_CAPTURE_GUI'):
    from PIL import ImageGrab
    app.update_idletasks()
    x,y=app.winfo_rootx(),app.winfo_rooty()
    ImageGrab.grab(bbox=(x,y,x+app.winfo_width(),y+app.winfo_height())).save(os.getenv('NEOOSSC_CAPTURE_GUI'))
print(json.dumps({'status':'PASS','monitor_first_tab':True,'signal_loss':True,
                  'guest_unknown_rejected':True,'guest_sc_executed':True,
                  'osd_guest_present':True,'window_size':[app.winfo_width(),app.winfo_height()],
                  'full_fpga_rtl_verified':False,'hdmi_tmds_generated':False},indent=2))
app.destroy()
