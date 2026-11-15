#!/usr/bin/env python3
"""Fail-closed qualification tests; never interpret these as hardware proof."""
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
BENCH=ROOT/'tools'/'neoossc_nios2_bench.pyw'
loader=importlib.machinery.SourceFileLoader('nios2_lab_for_qualification',str(BENCH))
spec=importlib.util.spec_from_loader(loader.name,loader)
m=importlib.util.module_from_spec(spec)
sys.modules[loader.name]=m
loader.exec_module(m)


def check():
    cpu=m.Nios2CPU()
    try: cpu.step()
    except m.Nios2Fault as exc:
        assert 'uninitialized Nios II RAM' in str(exc)
    else: raise AssertionError('Uninitialized RAM silently treated as valid instructions')

    d=m.Nios2DebugSession()
    assert d.qualification()['status']=='NOT_QUALIFIED'
    assert d.qualification()['flash_permission'] is False
    assert not any(d.qualification()['criteria'].values())
    with tempfile.TemporaryDirectory() as temp:
        temp=Path(temp)
        report=temp/'qualification.json'
        snap=temp/'checkpoint.nbstate'
        cmd=[sys.executable,str(BENCH),'--debug-demo','lcd','--run-steps','1000',
             '--debug-save',str(snap),'--qualification-report',str(report)]
        p=subprocess.run(cmd,capture_output=True,text=True,timeout=45)
        assert p.returncode==0, p.stderr+'\n'+p.stdout
        q=json.loads(report.read_text(encoding='utf-8'))
        assert q['status']=='NOT_QUALIFIED' and not q['flash_permission']
        assert len(q['criteria'])>=10
        # State restoration preserves which RAM locations were backed by an image.
        d.load_checkpoint(snap)
        assert sum(d.cpu.bus.ram_loaded)>4
        loaded=next(i for i,b in enumerate(d.cpu.bus.ram_loaded) if b)
        assert d.cpu.bus.read(m.N2_RESET+loaded,1)>=0
        assert d.qualification()['status']=='NOT_QUALIFIED'
        # Release gate MUST fail even when all synthetic tests pass.
        p=subprocess.run([sys.executable,str(BENCH),'--debug-demo','lcd',
                          '--run-steps','1000','--require-qualified'],
                         capture_output=True,text=True,timeout=45)
        assert p.returncode==3,(p.returncode,p.stdout[-400:],p.stderr[-400:])
        # Missing flash/FPGA hardware evidence never auto-promotes the gate.
        assert json.loads(p.stdout)['full_firmware_1_12_booted'] is False
        # Corrupted executable coverage mask is rejected without changing state.
        import zipfile, hashlib
        altered=temp/'bad.nbstate'
        with zipfile.ZipFile(snap) as z:
            entries={n:z.read(n) for n in z.namelist()}
        bad=bytearray(entries['ram_loaded.bin']); bad[0]=2
        entries['ram_loaded.bin']=bytes(bad)
        metadata=json.loads(entries['manifest.json'])
        metadata['digests']['ram_loaded.bin']=hashlib.sha256(bad).hexdigest()
        entries['manifest.json']=json.dumps(metadata).encode('utf-8')
        with zipfile.ZipFile(altered,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for n,c in entries.items():z.writestr(n,c)
        old_cycles=d.cpu.cycles
        try:d.load_checkpoint(altered)
        except m.Nios2Fault as exc: assert 'provenance' in str(exc)
        else:raise AssertionError('Accepted invalid coverage mask in checkpoint')
        assert d.cpu.cycles==old_cycles
    return {'result':'PASS','unknown_executable_ram':'reject','snapshot_provenance':'preserved and integrity checked',
            'qualification_status':'NOT_QUALIFIED','require_qualified_exit_code':3,
            'official_firmware_112_executed':False,'hardware_equivalence_proven':False}


if __name__=='__main__':
    print(json.dumps(check(),ensure_ascii=False,indent=2))
