"""Synthetic successes must never qualify the declared Bitfunx 1.8 target."""
import json
from pathlib import Path
import runpy
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[2]
n=runpy.run_path(str(ROOT/'tools/neoossc_nios2_bench.pyw'),run_name='target_test')

def main():
    q=n['v9_target_qualification']()
    assert q['declared_target']['vendor']=='Bitfunx'
    assert q['status']=='NOT_QUALIFIED' and not q['cpu_architecture_matches']
    assert q['installed_image_matches_official_download'] is None
    assert not q['flash_permission'] and not q['stock_firmware_boot_verified']
    # Even a successful synthetic machine program cannot remove target blockers.
    lab=n['FirmwareLabV6']()
    sample=ROOT/'examples/synthetic_A_LCD.nfb'
    report=lab.run(sample,1000)
    assert report['status']=='EMULATED_PARTIAL', report
    info=report['firmware']
    assert info['hardware_profile'].startswith('synthetic-')
    assert info['target_qualification']==q
    assert info['version_profile_compatibility']=='CPU_ARCHITECTURE_MISMATCH'
    assert n['Nios2DebugSession']().qualification()['target_compatibility']==q
    # Previously mislabeled 1.12/Nios II bundles require explicit repackaging.
    with tempfile.TemporaryDirectory() as td:
        with zipfile.ZipFile(sample) as z: blobs={p:z.read(p) for p in z.namelist()}
        m=json.loads(blobs['manifest.json'])
        m['hardware_profile']='ossc-classic-1.8-stock-1.12-niosiir1'
        blobs['manifest.json']=json.dumps(m).encode()
        bad=Path(td)/'legacy.nfb'
        with zipfile.ZipFile(bad,'w') as z:
            for p,b in blobs.items():z.writestr(p,b)
        assert lab.run(bad)['status']=='BLOCKED'
    print(json.dumps({'status':'PASS','synthetic_run':'PASS',
                      'bitfunx_stock_112':'NOT_QUALIFIED','architecture_mismatch_explicit':True,
                      'legacy_mislabelled_bundle':'REJECTED','flash_permission':False}))

if __name__=='__main__':main()
