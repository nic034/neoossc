"""v0.24 actual monofile non-regression, not physical firmware verification."""
from pathlib import Path
import json
import runpy

root = Path(__file__).resolve().parents[2]
bench = runpy.run_path(str(root / 'tools' / 'neoossc_riscv_bench.pyw'))
CPU, Bus = bench['RiscvPulpinoCPU'], bench['Ossc112Bus']
import struct
cpu = CPU(Bus())
cpu.load_synthetic(struct.pack('<100I', *([0x00000013]*100)))
assert cpu.run_until(100,{0x10014})['status']=='BREAKPOINT'
assert cpu.pc==0x10014 and cpu.steps==5 and len(cpu.trace)==5
assert cpu.run_until(10, {0x10014})['status']=='BREAKPOINT' and cpu.steps==5
cpu.step()
assert cpu.pc==0x10018 and cpu.steps==6
r=cpu.full_debug_report()
assert r['instruction_trace_records']==6 and not r['trace_truncated'] and not r['flash_permission']
partial = bench['load_m9k_v19_partial'](root)
report = partial.run(10000)
assert report['status']=='BLOCKED' and partial.steps==1958 and partial.pc==0x14966, report
full=partial.full_debug_report()
assert full['instruction_trace_records']==1959 and not full['trace_truncated'], full
assert full['instruction_trace'][-1]['fault'].startswith('Uninitialized instruction read at 0x00014966')
assert partial.bus.epcq.csr_reads==1
assert not full['flash_permission'] and not full['firmware_1_12_booted']
print(json.dumps({'status':'PASS','retired':partial.steps,'pc':report['pc'],'full_trace':len(full['instruction_trace'])}))
