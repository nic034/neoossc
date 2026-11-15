import runpy
import tempfile
import time
from pathlib import Path
p=Path(__file__).resolve().parents[2]/'tools'/'neoossc_nios2_bench.pyw'
ns=runpy.run_path(str(p),run_name='probe_v8')
a=ns['NeoOSSCBenchV2']()
rtl_temp=tempfile.TemporaryDirectory()
a.v8_rtl_dir.set(rtl_temp.name)
a.v7_notebook.select(5)
a._v8_guest_adc_demo()
assert a.v8_guest_mmio.get() is True
assert len(a.cpu.bus.sc_written & {3,4,5}) == 3
assert a.cpu.cycles == 13
assert a.v8_source.get() == 'AES NTSC RGBS'
a.v8_source.set('AES PAL RGBS')
a._v8_run_rtl()
assert 'incompatibles' in a.v8_status.get() or 'conflicts' in a.v8_status.get()
assert not a.v8_busy
a.v8_source.set('AES NTSC RGBS')
a._v8_run_rtl()
deadline=time.monotonic()+10
while a.v8_busy and time.monotonic()<deadline:
    a.update()
    time.sleep(0.01)
a._v8_poll()
assert not a.v8_busy
assert a.v8_last_report['status']=='BLOCKED'
assert not a.v8_last_report['flash_permission']
print('V8_GUI_GUEST_PASS 13 Nios II instructions, guest MMIO mismatch blocked, missing RTL blocked')
a.destroy()
rtl_temp.cleanup()
