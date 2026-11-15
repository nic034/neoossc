"""Generate and assemble EP4CE15 M9K calibration probes. Never program hardware.

Each bank has a distinct write enable, preventing merging of identical RAMs.
Fit once; all calibration variants reuse placement via update_mif + assembler.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess

DEVICE='EP4CE15E22C8'
BANKS=56
DEPTH=2048
WIDTH=4


def write_mifs(directory, pattern):
    rng=random.Random(int(pattern[7:])) if pattern.startswith('random:') else None
    for bank in range(BANKS):
        rows=[]
        for word in range(DEPTH):
            if pattern=='zero':v=0
            elif pattern=='ones':v=15
            elif pattern.startswith('plane:'):
                plane=int(pattern[6:])
                v=sum((((bank*DEPTH*WIDTH+word*WIDTH+bit)>>plane)&1)<<bit for bit in range(WIDTH))
            elif rng is not None:v=rng.getrandbits(WIDTH)
            else:raise ValueError('Unknown pattern')
            rows.append('%03X : %X;'%(word,v))
        text='WIDTH=4;\nDEPTH=2048;\nADDRESS_RADIX=HEX;\nDATA_RADIX=HEX;\nCONTENT BEGIN\n'+'\n'.join(rows)+'\nEND;\n'
        (directory/('mem%02d.mif'%bank)).write_text(text)


def generate(directory):
    directory.mkdir(parents=True,exist_ok=True)
    ports='input clk,input [10:0] addr,input [3:0] data,input we,input [5:0] bank,output [3:0] q'
    lines=['module probe('+ports+');']
    for i in range(BANKS):
        lines += [f'wire [3:0] q{i};',
                  'altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),',
                  '.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),',
                  f'.init_file("mem{i:02d}.mif"),.outdata_reg_a("UNREGISTERED"),',
                  '.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),',
                  '.intended_device_family("Cyclone IV E"))',
                  f'ram{i:02d}(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6\'d{i}),.q_a(q{i}));']
    lines+=['assign q = '+' ^ '.join('q%d'%i for i in range(BANKS))+';','endmodule']
    (directory/'probe.v').write_text('\n'.join(lines)+'\n')
    (directory/'probe.qpf').write_text('PROJECT_REVISION = "probe"\n')
    qsf=['set_global_assignment -name FAMILY "Cyclone IV E"',
         'set_global_assignment -name DEVICE '+DEVICE,
         'set_global_assignment -name TOP_LEVEL_ENTITY probe',
         'set_global_assignment -name VERILOG_FILE probe.v',
         'set_global_assignment -name SDC_FILE probe.sdc',
         'set_global_assignment -name PROJECT_OUTPUT_DIRECTORY output_files',
         'set_global_assignment -name NUM_PARALLEL_PROCESSORS 4',
         'set_global_assignment -name SEED 1',
         'set_global_assignment -name STRATIX_DEVICE_IO_STANDARD "3.3-V LVTTL"',
         'set_global_assignment -name RESERVE_ALL_UNUSED_PINS "AS INPUT TRI-STATED"']
    # Legal GPIO pins taken from the pinned OSSC PCB design; no hardware used.
    pins=[25,99,23,126,127,52,53,54,55,58,59,60,61,88,87,86,85,83,80,77,89,76,90,91,98,72,71]
    signals=['clk']+['addr[%d]'%i for i in range(11)]+['data[%d]'%i for i in range(4)]+['we']+['bank[%d]'%i for i in range(6)]+['q[%d]'%i for i in range(4)]
    assert len(pins)==len(signals)
    qsf += ['set_location_assignment PIN_%d -to {%s}'%(pin,signal) for pin,signal in zip(pins,signals)]
    (directory/'probe.qsf').write_text('\n'.join(qsf)+'\n')
    (directory/'probe.sdc').write_text('create_clock -name clk -period 37.037 [get_ports {clk}]\n')
    write_mifs(directory,'zero')


def command(directory, log, args):
    r=subprocess.run(args,cwd=directory,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    log.write_text(r.stdout)
    if r.returncode:raise RuntimeError('Quartus command failed; see '+str(log))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory',type=Path)
    p.add_argument('--quartus-bin',type=Path)
    p.add_argument('--fit',action='store_true')
    p.add_argument('--pattern',default='zero')
    a=p.parse_args();directory=a.directory.resolve()
    if not (directory/'probe.qsf').exists():generate(directory)
    if a.quartus_bin is None:
        print('Generated calibration project for '+DEVICE);return
    binaries=a.quartus_bin.resolve()
    write_mifs(directory,a.pattern)
    name=a.pattern.replace(':','_')
    if a.fit:command(directory,directory/'fit.log',[str(binaries/'quartus_sh'),'--64bit','--flow','compile','probe'])
    else:command(directory,directory/(name+'.update.log'),[str(binaries/'quartus_cdb'),'--64bit','probe','--update_mif'])
    if not a.fit:command(directory,directory/(name+'.asm.log'),[str(binaries/'quartus_asm'),'--64bit','probe'])
    target=directory/(name+'.rbf')
    command(directory,directory/(name+'.cpf.log'),[str(binaries/'quartus_cpf'),'--64bit','-c',str(directory/'output_files/probe.sof'),str(target)])
    info=dict(device=DEVICE,banks=BANKS,width=WIDTH,depth=DEPTH,pattern=a.pattern,
              size=target.stat().st_size,sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
              source_sha256=hashlib.sha256((directory/'probe.v').read_bytes()).hexdigest(),
              no_hardware_access=True,flash_permission=False)
    target.with_suffix('.json').write_text(json.dumps(info,indent=2)+'\n')
    print(json.dumps(info),flush=True)


if __name__=='__main__':main()
