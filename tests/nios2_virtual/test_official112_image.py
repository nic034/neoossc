"""Validate the pinned public 1.12-aud container, never claim a CPU boot."""
import json
from pathlib import Path
import runpy
import sys

ROOT=Path(__file__).resolve().parents[2]
n=runpy.run_path(str(ROOT/'tools/neoossc_nios2_bench.pyw'),run_name='official112_test')

def main():
    if len(sys.argv)!=2:
        raise SystemExit('Usage: python test_official112_image.py /path/ossc_1.12-aud.bin')
    lab=n['FirmwareLabV6']()
    info,_=lab.inspect(sys.argv[1])
    assert info['sha256']=='c469d3f519b76eea2c6ca994087891a0e5bff22e99be5f1e20642f88bdf8f481'
    assert info['bytes']==322817 and info['declared_version']=='1.12'
    update=info['sections']['update_image']['update']
    assert update['header_crc_valid'] and update['payload_crc_valid']
    assert update['payload_length']==322305 and update['data_offset']==512
    result=lab.run(sys.argv[1])
    assert result['status']=='INSPECTED_ONLY'
    assert not result['flash_permission'] and not result['full_original_firmware_booted']
    assert info['version_profile_compatibility']=='CPU_ARCHITECTURE_MISMATCH'
    assert info['target_qualification']['installed_image_matches_official_download'] is None
    report={'status':'PASS','scope':'pinned public update integrity and explicit non-execution',
            'sha256':info['sha256'],'bytes':info['bytes'],
            'header_crc_valid':True,'payload_crc_valid':True,
            'cpu_boot':'NOT_EXECUTED','bitfunx_hardware':'NOT_VERIFIED',
            'qualification':'NOT_QUALIFIED','flash_permission':False}
    target=ROOT/'validation/nios2_virtual/official112_container_v9.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__': main()
