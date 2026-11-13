#!/usr/bin/env python3
"""Exhaustive raw-table C/SV checks; does NOT qualify physical LUT ports."""
import ctypes
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]

def run():
    records=json.loads((HERE/'evidence.json').read_text())['fragments']
    with tempfile.TemporaryDirectory(prefix='videoref-lut-') as directory:
        tmp=Path(directory)
        subprocess.run(['gcc','-std=c99','-Wall','-Wextra','-Werror','-shared','-fPIC',
                        str(HERE/'fragments.c'),'-o',str(tmp/'model.so')],check=True)
        lib=ctypes.CDLL(str(tmp/'model.so'))
        tb=['module tb; reg a,b,c,ta; wire ce,pro;',
            'videoref_raw_ce_lut4a uce(a,b,c,ta,ce);',
            'videoref_raw_pro_lut4a upro(a,b,c,ta,pro);', 'initial begin']
        for i in range(16):
            bits=[(i>>n)&1 for n in range(4)]
            tb.append(f'{{ta,c,b,a}}=4\'d{i}; #1;')
            for r in records:
                fn=getattr(lib,f"rea_{r['variant']}_lut4a")
                fn.argtypes=[ctypes.c_uint8]*4;fn.restype=ctypes.c_uint8
                expected=(int(r['mask16'],16)>>i)&1
                assert fn(*bits)==expected
                assert r['truth_table'][i]['y']==expected
                assert not r['deployable'] and not r['polarity_resolved']
                tb.append(f'if ({r["variant"]} !== 1\'b{expected}) $fatal(1,"raw table mismatch");')
        tb+=['$display("PASS 32 raw LUT C/SV/table comparisons; physical polarity unresolved");',
             '$finish; end endmodule']
        (tmp/'tb.sv').write_text('\n'.join(tb)+'\n')
        cmd=shlex.split(os.environ.get('VERILATOR','verilator'))
        result=subprocess.run(cmd+['--binary','--timing','--top-module','tb',
             '--Mdir',str(tmp/'obj'),str(HERE/'raw_lut4a.sv'),str(tmp/'tb.sv')],
             text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        if result.returncode:
            print(result.stdout);raise SystemExit(result.returncode)
        subprocess.run([str(tmp/'obj/Vtb')],check=True)
    assert 'raw_lut4a' not in (ROOT/'ossc.qsf').read_text()
    print('PASS research references excluded from FPGA build')
if __name__=='__main__':run()
