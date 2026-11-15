import runpy
from pathlib import Path
import os
import time
import tempfile
root=Path(__file__).resolve().parents[2]
ns=runpy.run_path(str(root/'tools/neoossc_nios2_bench.pyw'),run_name='test_probe')
Bench=ns['NeoOSSCBenchV2']
ui=Bench()
rtl_temp = tempfile.TemporaryDirectory()
ui.v8_rtl_dir.set(rtl_temp.name)
ui.update()
assert ui.v7_notebook.index('end') == 6
ui.v7_notebook.select(5)
ui.update()
assert ui.v8_last_report['status']=='NOT_RUN'
ui._v8_check_rtl()
ui.update()
assert ui.v8_last_report['status']=='DEPENDENCY_MISSING'
# Worker errors must appear in UI without crashing the window.
ui._v8_run_rtl()
deadline=time.monotonic()+10
while ui.v8_busy and time.monotonic()<deadline:
    ui.update()
    time.sleep(0.01)
ui._v8_poll()
assert not ui.v8_busy
assert ui.v8_last_report['status']=='BLOCKED'
assert ui.v8_last_report['flash_permission'] is False
ui.update()
if os.getenv('NEOOSSC_CAPTURE_GUI'):
    from PIL import ImageGrab
    x,y=ui.winfo_rootx(),ui.winfo_rooty()
    ImageGrab.grab(bbox=(x,y,x+ui.winfo_width(),y+ui.winfo_height())).save(os.environ['NEOOSSC_CAPTURE_GUI'])
print('GUI_V8_PASS',ui.v8_last_report['status'],len(ui.v7_notebook.tabs()))
ui.destroy()
rtl_temp.cleanup()
