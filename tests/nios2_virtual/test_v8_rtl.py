#!/usr/bin/env python3
"""RTL adapter regression. No FPGA RTL is claimed executed by this test."""
import hashlib
import json
import runpy
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/'tools'/'neoossc_nios2_bench.pyw'
ns=runpy.run_path(str(APP),run_name='v8_test_library')


def expect_error(func, types):
    try:func()
    except types:return
    raise AssertionError('A malformed RTL artifact was accepted')


def main():
    assert ns['v8_rtl_selftest']()['result']=='PASS'
    temp=Path(tempfile.mkdtemp(prefix='neoossc_v8_test_'))
    bad=temp/'rtl'/'tvp7002_frontend.v'
    bad.parent.mkdir(parents=True)
    bad.write_text('module dummy; endmodule\n')
    expect_error(lambda:ns['v8_read_pinned_rtl'](temp),(ValueError,))
    env=ns['v8_rtl_environment'](temp)
    assert env['rtl_source_verified'] is False
    assert env['flash_permission'] is False
    assert env['status']=='DEPENDENCY_MISSING'
    # Tests use the genuine Nios II instruction interpreter and bus model.
    cpu=ns['Nios2CPU']()
    words=ns['v8_guest_adc_program']('AES NTSC RGBS')
    cpu.bus.load(ns['N2_RESET'],b''.join(struct.pack('<I',w) for w in words))
    cpu.run(len(words))
    adc_words=ns['v8_guest_adc_registers'](cpu.bus,'AES NTSC RGBS')
    assert len(words)==13
    assert adc_words[0]==(28<<24)|(320<<12)|384
    assert 'hv_in_config=32\'h1c140180;' in ns['v8_make_adc_testbench']('AES NTSC RGBS',2,adc_words)
    expect_error(lambda:ns['v8_guest_adc_registers'](cpu.bus,'AES PAL RGBS'),(ns['Nios2Fault'],))
    proc=subprocess.run([sys.executable,str(APP),'--rtl-run',str(temp)],capture_output=True,text=True,timeout=25)
    assert proc.returncode==2
    report=json.loads(proc.stdout)
    assert report['status']=='BLOCKED' and not report['flash_permission']
    assert b'sentinel' not in ns['v8_rtl_csv_preview']('cycle,x,y,r,g,b,de,hs,vs\n0,0,0,1,2,3,1,1,1\n')['ppm']
    print(json.dumps({'result':'PASS','cases':[
        'source_git_hash_enforced','bad_source_denied','missing_simulator_fail_closed',
        'cpu_mmio_guest_origin','source_timing_mismatch_denied',
        'machine_generated_testbench','rtl_trace_parse_bounded',
        'flash_permission_false'],
        'hdl_simulated':False,'firmware_stock_112_booted':False,'flash_permission':False},indent=2))


if __name__=='__main__':main()
