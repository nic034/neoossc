"""Read-only analysis of EP4CE15/EPCS16 JIC versus pinned OSSC 1.12-aud.

Extracted files are research configuration data, never CPU images or updates.
"""
import argparse
import hashlib
import json
from pathlib import Path
import runpy

ROOT=Path(__file__).resolve().parents[1]


def analyze(jic, reference, output):
    m=runpy.run_path(str(ROOT/'tools/neoossc_riscv_bench.pyw'))
    if jic.stat().st_size>8*1024*1024 or reference.stat().st_size>8*1024*1024:
        raise ValueError('Input size exceeds 8 MiB')
    if output.resolve() in (jic.resolve(),reference.resolve()):
        raise ValueError('Output must be a separate directory')
    blob=jic.read_bytes()
    firmware=reference.read_bytes()
    flash,info=m['inspect_ossc_jic'](blob)
    ref=m['inspect_ossc_bin'](firmware)
    if not ref['sha256_known_112']:
        raise ValueError('Reference must match the pinned official OSSC 1.12-aud digest')
    payload=firmware[512:]
    differences=[dict(payload_offset=i,jic_file_offset=info['flash_file_offset']+i,
                      reference_file_offset=512+i,jic=flash[i],reference=value)
                 for i,value in enumerate(payload) if flash[i]!=value]
    output.mkdir(parents=True,exist_ok=True)
    report=dict(jic=info,reference=ref,differences=differences,
                comparison_bytes=len(payload),identical_bytes=len(payload)-len(differences),
                identical_after_offset_0x80=flash[128:len(payload)]==payload[128:],
                remaining_flash_all_ff=all(v==255 for v in flash[len(payload):]),
                cpu_image_extracted=False,firmware_booted=False,
                ram_mapping='BLOCKED_NOT_CALIBRATED_FOR_EP4CE15',
                qualified=False,flash_permission=False)
    (output/'flash_record.bin').write_bytes(flash)
    (output/'config_prefix_reference_length.rbf').write_bytes(flash[:len(payload)])
    if report['identical_after_offset_0x80']:
        probes=[]
        regions=[]
        for origin,data in [('official',payload),('jic',flash[:len(payload)])]:
            for start in (32,287):
                decoded,details=m['decode_sparse_nibble_candidate'](data,start)
                region,proof=m['find_config_crc_run'](decoded)
                probes.append(dict(origin=origin,decoder=details,region=proof))
                regions.append(region)
        if not all(region==regions[0] for region in regions):
            raise ValueError('Candidate decodings do not agree on the checked region')
        (output/'partial_configuration_crc_region.bin').write_bytes(regions[0])
        report.update(decoder_probes=probes,all_four_regions_identical=True,
                      decoded_region_sha256=hashlib.sha256(regions[0]).hexdigest(),
                      status='CONFIG_REGION_CRC_VERIFIED_CPU_EXTRACTION_BLOCKED')
    else:
        report['status']='JIC_INSPECTED_REFERENCE_BODY_MISMATCH'
    report['analysis_script_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    report['bench_source_sha256']=hashlib.sha256((ROOT/'tools/neoossc_riscv_bench.pyw').read_bytes()).hexdigest()
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('jic',type=Path)
    p.add_argument('--reference-bin',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    r=analyze(a.jic,a.reference_bin,a.output)
    print(json.dumps({k:r[k] for k in ('status','identical_bytes','comparison_bytes','differences','cpu_image_extracted')},indent=2))


if __name__=='__main__':
    main()
