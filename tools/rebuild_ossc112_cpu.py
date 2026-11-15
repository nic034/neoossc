"""Rebuild pinned OSSC v1.12 audio CPU program, never flash or run JTAG.

Requires an existing source checkout and a locally extracted Debian toolchain.
Keeps the original RAM/stack sizes and reports size failures as BLOCKED.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

COMMIT = '429b0f720178f98e96b7ab63ff79934ed6026536'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--upstream', type=Path, required=True)
    p.add_argument('--toolchain', type=Path, required=True, help='Extracted directory containing usr/')
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    upstream, toolchain, out = (x.resolve() for x in (a.upstream,a.toolchain,a.output))
    commit = subprocess.check_output(['git','rev-parse','HEAD'],cwd=upstream,text=True).strip()
    if commit != COMMIT:
        p.error('Upstream must be the pinned official v1.12 commit')
    if subprocess.check_output(['git','diff','--name-only','HEAD'],cwd=upstream,text=True).strip():
        p.error('Tracked official sources must be unchanged')
    out.mkdir(parents=True,exist_ok=True)
    prefix = str(toolchain/'usr/bin/riscv64-unknown-elf-')
    specs = toolchain/'usr/lib/picolibc/riscv64-unknown-elf/picolibc.specs'
    flags = f'--specs={specs} --picolibc-prefix={toolchain / "usr"}'
    if any(c.isspace() for c in str(toolchain)):
        p.error('This upstream Makefile requires a toolchain path without whitespace')
    # app avoids Quartus and mem_init's obsolete Nios helpers. The tracked
    # upstream RISC-V libhal_bsp.a is retained, never silently rebuilt.
    cmd = ['make','-B','app','ENABLE_AUDIO=y','CROSS_COMPILE='+prefix,
           'CFLAGS='+flags,'MAKEABLE_LIBRARY_ROOT_DIRS=',
           'APP_LDFLAGS=-Wl,--gc-sections -nostartfiles -Tlink.riscv.ld '
           '-L../sys_controller_bsp/ -Wl,-Map=sys_controller.map']
    env = dict(os.environ)
    env['PATH'] = str(toolchain/'usr/bin')+os.pathsep+env['PATH']
    r = subprocess.run(cmd,cwd=upstream/'software/sys_controller',env=env,
                       stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    (out/'rebuild.log').write_text(r.stdout)
    overflow = re.search(r'overflowed by (\d+) bytes',r.stdout)
    bsp = upstream/'software/sys_controller_bsp/libhal_bsp.a'
    report = dict(source_commit=commit,image_source='official source rebuild attempt',
                  cpu_isa='RV32EMC',cpu_abi='ilp32e',reset_vector=0x10080,
                  ram_size=0xa400,stack_reservation=1200,audio_enabled=True,
                  command=cmd,toolchain_gcc=subprocess.check_output([prefix+'gcc','--version'],text=True).splitlines()[0],
                  bsp_archive_sha256=hashlib.sha256(bsp.read_bytes()).hexdigest(),
                  bsp_archive_origin='prebuilt archive tracked in pinned official repository',
                  status='BUILD_SUCCEEDED_UNVERIFIED' if r.returncode==0 else 'BLOCKED',
                  ram_overflow_bytes=int(overflow[1]) if overflow else None,
                  exit_code=r.returncode,firmware_1_12_booted=False,flash_permission=False)
    (out/'rebuild.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    raise SystemExit(0 if r.returncode==0 else 2)


if __name__ == '__main__':
    main()
