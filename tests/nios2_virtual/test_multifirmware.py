#!/usr/bin/env python3
"""Multi-firmware loader tests, synthetic samples only (not official firmware)."""
from __future__ import annotations
import hashlib, importlib.util, importlib.machinery, json, struct, subprocess, sys, tempfile, zipfile, zlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
BENCH=ROOT/'tools'/'neoossc_nios2_bench.pyw'
ldr=importlib.machinery.SourceFileLoader('neoossc_lab_v6',str(BENCH))
spec=importlib.util.spec_from_loader(ldr.name,ldr)
m=importlib.util.module_from_spec(spec)
sys.modules[ldr.name]=m
ldr.exec_module(m)


def update_img(payload, major=1, minor=12, suffix='aud'):
    h=bytearray(512)
    h[:4]=b'OSSC';h[4]=major;h[5]=minor
    h[6:6+len(suffix)]=suffix.encode('ascii')
    struct.pack_into('>III',h,14,26,len(payload),zlib.crc32(payload)&0xffffffff)
    struct.pack_into('>I',h,508,zlib.crc32(h[:26])&0xffffffff)
    return bytes(h)+payload


def bundle(path, **kwargs):
    raw=kwargs.pop('raw',None)
    updater=kwargs.pop('updater',None)
    version=kwargs.pop('version','1.12')
    meta={'schema':'NeoOSSC-Firmware-Bundle/1','board':m.V6_BOARD_ID,
          'hardware_profile':m.V6_PROFILE_ID,'version':version,
          'note':'SYNTHETIC TEST ONLY; not official 1.12'}
    blobs={}
    if raw is not None:
        blobs['cpu.raw']=raw
        meta['cpu_image']={'path':'cpu.raw','kind':'nios2-raw','sha256':hashlib.sha256(raw).hexdigest(),
                           'load_address':m.N2_RESET}
    if updater is not None:
        blobs['update.bin']=updater
        meta['update_image']={'path':'update.bin','kind':'ossc-update','sha256':hashlib.sha256(updater).hexdigest()}
    meta.update(kwargs)
    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('manifest.json',json.dumps(meta,sort_keys=True))
        for name,body in blobs.items():z.writestr(name,body)
    return path


def check():
    with tempfile.TemporaryDirectory() as t:
        d=Path(t)
        tiny=bytes(range(64))
        good=update_img(tiny)
        p=d/'reference_1.12_fixture.bin';p.write_bytes(good)
        img=m.v6_parse_update(good)
        assert img['version']=='1.12' and img['suffix']=='aud'
        assert img['payload_length']==64 and img['cpu_executable_in_update']=='NOT_EXTRACTED'
        lab=m.FirmwareLabV6()
        info,_=lab.inspect(p)
        assert not info['executable_cpu_available'] and info['sections']['update_image']['update']['payload_crc_valid']
        run=lab.run(p)
        assert run['status']=='INSPECTED_ONLY' and not run['flash_permission']
        assert run['full_original_firmware_booted'] is False
        assert lab.compare(p,p)['summary']['identical_input_sha256']
        failures=0
        for desc,bad in (
            ('bad-hdr-crc',good[:7]+b'Z'+good[8:]),
            ('bad-data-crc',good[:-1]+b'Z'),
            ('short-header',good[:200]),
            ('short-payload',good[:-1]),
            ('oss2-container',b'OSS2'+good[4:]),
            ('bad-length',good[:18]+b'\xff'*4+good[22:]),
            ('non-erased-trailer',good+b'\x00X'),
        ):
            try:m.v6_parse_update(bad)
            except m.Nios2Fault:failures+=1
            else:raise AssertionError('Accepted corrupt '+desc)
        assert failures==7
        # Different version is identified, not asserted to match the stock firmware.
        newer=d/'v1.13.bin';newer.write_bytes(update_img(bytes(64),minor=13))
        vers=lab.compare(p,newer)
        assert vers['a']['status']=='INSPECTED_ONLY' and vers['b']['status']=='INSPECTED_ONLY'
        assert not vers['summary']['identical_input_sha256']
        # Synthetic guest with real Nios II instructions, not stock firmware.
        rom=b''.join(struct.pack('<I',w) for w in m.n2_guest_lcd_program())
        rom2=b''.join(struct.pack('<I',w) for w in m.n2_guest_tvp_program())
        a=bundle(d/'guest_A.nfb',raw=rom,updater=good)
        b=bundle(d/'guest_B.nfb',raw=rom2,updater=good)
        result=lab.run(a,1000)
        assert result['status']=='EMULATED_PARTIAL',result
        assert result['guest']['lcd'][0].startswith('NIOS II GUEST')
        assert result['guest']['instructions']>100
        assert result['firmware']['executable_cpu_available']
        assert result['firmware']['update_and_cpu_proven_same_build'] is False
        assert lab.prepare(a)[0].pc==m.N2_RESET
        ab=lab.compare(a,b,1000)
        assert ab['summary']['both_guest_ran'] and not ab['summary']['same_lcd']
        assert not ab['summary']['flash_permission']
        ev=lab.run(a,1000,[{'at_instruction':0,'action':'ir','key':'MENU','repeat':1},
                          {'at_instruction':1,'action':'release'}])
        assert ev['status']=='EMULATED_PARTIAL',ev
        assert any('virtual_remote' in str(x) for x in ev['guest']['mmio_tail']) is False # bounded tail
        # A bad hardware map, untrusted digest or bundle version must fail closed.
        corrupt=bytearray(rom);corrupt[10]^=0xff
        wrong=bundle(d/'wrong.nfb',raw=rom,hardware_profile='other-board')
        try:lab.inspect(wrong)
        except m.Nios2Fault as exc:assert 'Board/profile mismatch' in str(exc)
        else:raise AssertionError('Accepted wrong hardware map')
        broken=bundle(d/'broken.nfb',raw=rom)
        with zipfile.ZipFile(broken,'a') as z:z.writestr('../escape.txt','evil')
        try:lab.inspect(broken)
        except m.Nios2Fault:pass
        else:raise AssertionError('Accepted zip-slip bundle')
        # Standalone raw machine bytes and FPGA bitstream must not execute by guessing.
        (d/'raw.bin').write_bytes(rom)
        try:lab.inspect(d/'raw.bin')
        except m.Nios2Fault:pass
        else:raise AssertionError('Accepted unknown raw .bin without manifest')
        (d/'guest.raw').write_bytes(rom)
        try:lab.inspect(d/'guest.raw')
        except m.Nios2Fault:pass
        else:raise AssertionError('Raw requires explicit address')
        (d/'not_cpu.rbf').write_bytes(rom)
        assert lab.run(d/'not_cpu.rbf')['status']=='INSPECTED_ONLY'
        # CLI is the same API used in GUI and automated bench.
        proc=subprocess.run([sys.executable,str(BENCH),'--firmware-compare',str(a),str(b),
                             '--run-steps','1000'],capture_output=True,text=True,timeout=35)
        assert proc.returncode==0,proc.stderr+'\n'+proc.stdout[-800:]
        j=json.loads(proc.stdout)
        assert j['summary']['both_guest_ran']
        proc=subprocess.run([sys.executable,str(BENCH),'--firmware-run',str(p),
                             '--require-qualified'],capture_output=True,text=True,timeout=35)
        assert proc.returncode==3
        proc=subprocess.run([sys.executable,str(BENCH),'--firmware-run',str(d/'raw.bin')],
                             capture_output=True,text=True,timeout=35)
        assert proc.returncode==2 and json.loads(proc.stdout)['status']=='BLOCKED'
        return {'result':'PASS','corrupt_image_cases_rejected':failures,
                'ossc_update_112':'crc verified; FPGA only; no Nios II extracted',
                'two_firmware_guest_execution':'PASS with synthetic Nios II guests',
                'multi_firmware_comparison':'PASS',
                'zip_slip_wrong_board_raw_without_manifest':'REJECTED',
                'require_qualified_exit':3,
                'original_ossc_112_booted':False,'flash_permission':False}


if __name__=='__main__':
    print(json.dumps(check(),indent=2,ensure_ascii=False))
