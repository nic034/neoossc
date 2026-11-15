"""Build official v1.12 crt0 with a SYNTHETIC alt_main, without libc or FPGA."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
COMMIT = '429b0f720178f98e96b7ab63ff79934ed6026536'


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--upstream',type=Path,required=True)
    p.add_argument('--toolchain',type=Path,required=True)
    p.add_argument('--output',type=Path,default=ROOT/'validation/riscv_p1/startup_fixture')
    a=p.parse_args()
    upstream,toolchain,out=(v.resolve() for v in (a.upstream,a.toolchain,a.output))
    if subprocess.check_output(['git','rev-parse','HEAD'],cwd=upstream,text=True).strip()!=COMMIT:
        p.error('Wrong upstream commit')
    if subprocess.check_output(['git','diff','--name-only','HEAD'],cwd=upstream,text=True).strip():
        p.error('Official tracked files have changed')
    out.mkdir(parents=True,exist_ok=True)
    prefix=str(toolchain/'usr/bin/riscv64-unknown-elf-')
    official=upstream/'software/sys_controller'
    probe=ROOT/'tests/riscv_startup/alt_main_fixture.S'
    commands=[
        [prefix+'gcc','-march=rv32emc','-mabi=ilp32e','-c',str(official/'crt0.boot_E.S'),'-I'+str(official),'-o',str(out/'crt0.o')],
        [prefix+'gcc','-march=rv32emc','-mabi=ilp32e','-c',str(probe),'-o',str(out/'probe.o')],
        [prefix+'ld','-m','elf32lriscv','-e','0x10080','-T',str(official/'link.common.ld'),str(out/'crt0.o'),str(out/'probe.o'),'-o',str(out/'startup.elf')],
        [prefix+'objcopy','--change-addresses','-0x10000','-O','binary','--gap-fill','0',str(out/'startup.elf'),str(out/'startup.bin')],
        ['gcc',str(upstream/'tools/bin2hex.c'),'-o',str(out/'bin2hex')],
        [str(out/'bin2hex'),'4',str(out/'startup.bin'),str(out/'startup.hex')],
    ]
    logs=[]
    for cmd in commands:
        r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        logs.append(json.dumps(cmd)+'\n'+r.stdout)
        if r.returncode:
            (out/'build.log').write_text('\n'.join(logs))
            raise SystemExit(r.returncode)
    (out/'build.log').write_text('\n'.join(logs))
    disasm=subprocess.check_output([prefix+'objdump','-d',str(out/'startup.elf')],text=True)
    (out/'startup.disasm.txt').write_text(disasm)
    manifest=dict(format='OSSC_WORD_IHEX32',cpu_isa='RV32EMC',cpu_abi='ilp32e',
                  load_address=0x10000,reset_vector=0x10080,ram_size=0xa400,
                  provenance_level='SYNTHETIC',build_commit=COMMIT,
                  toolchain={'gcc':subprocess.check_output([prefix+'gcc','--version'],text=True).splitlines()[0]},
                  image_source='Official crt0.boot_E.S plus SYNTHETIC alt_main_fixture.S; not OSSC main',
                  memory_sha256=hashlib.sha256((out/'startup.bin').read_bytes()).hexdigest())
    (out/'startup.hex.json').write_text(json.dumps(manifest,indent=2)+'\n')
    inputs={str(v.relative_to(upstream)) if v.is_relative_to(upstream) else 'tests/riscv_startup/alt_main_fixture.S':hashlib.sha256(v.read_bytes()).hexdigest()
            for v in (official/'crt0.boot_E.S',official/'pulpino.h',official/'link.common.ld',upstream/'tools/bin2hex.c',probe)}
    (out/'inputs.json').write_text(json.dumps(inputs,indent=2)+'\n')
    print('Built startup probe: SYNTHETIC, not the complete firmware.')


if __name__=='__main__':
    main()
