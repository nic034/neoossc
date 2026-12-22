#!/usr/bin/env python3
"""Simulate the production scanconverter and real LPM wrappers.
The line buffer is a zero-output stub: external RGB is the tested source.
"""
from collections import Counter
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import sys
ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'tools'))
from gamma_rom_study import prepare as prepare_gamma_study

def run_status_osd(verilator, tmp):
    ip = ROOT / 'ip/osd_generator'
    font = (ip / 'bin/char_rom.hex').read_text(encoding='ascii').splitlines()[:-1]
    font_mem = tmp / 'osd-font.mem'
    font_mem.write_text(''.join(f'{record[9:-2]}\n' for record in font), encoding='ascii')
    obj = tmp / 'osd_obj'
    command = verilator + [
        '--cc', '--exe', '--build', '-j', '2', '--top-module', 'osd_generator_top',
        '--Mdir', str(obj), '-Wno-fatal', str(ip / 'osd_generator_top.sv'),
        str(HERE.parent / 'ossc122/osd_memory.sv'), str(HERE / 'test_status_osd.cpp')]
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode:
        print(result.stdout)
        raise SystemExit(result.returncode)
    subprocess.run([str(obj / 'Vosd_generator_top'), f'+neoossc_osd_font={font_mem}'], check=True)

def run():
    verilator = shlex.split(os.environ.get('VERILATOR', 'verilator'))
    header = (ROOT/'software/sys_controller/inc/avconfig.h').read_text()
    hybrid_max = int(re.search(r'^#define\s+SL_HYBRIDSTR_MAX\s+(\d+)', header, re.M)[1])
    if not 0 <= hybrid_max <= 31:
        raise ValueError('hybrid strength does not fit the RTL register')
    scanconverter = (ROOT/'rtl/scanconverter.v').read_text()
    source_length = int(re.search(r'^localparam\s+PP_SRCSEL_LENGTH\s*=\s*(\d+);', scanconverter, re.M)[1])
    rgb_latency = 8 + source_length - 1
    with tempfile.TemporaryDirectory(prefix='neoossc-video-') as directory:
        tmp = Path(directory)
        # Reuse the exact production interface, but explicitly omit buffer behavior.
        source = (ROOT/'rtl/linebuf_top.v').read_text()
        interface = source[source.index('module linebuf_top'):source.index('localparam EMIF_WR_MAXBURST')]
        outputs = re.findall(r'output\s+(?:reg\s+)?(?:\[[^\]]+\]\s+)?(\w+)', interface)
        stub = interface + '\n' + '\n'.join(f"assign {name} = '0;" for name in outputs) + '\nendmodule\n'
        (tmp/'linebuf_stub.sv').write_text(stub)
        study = os.environ.get('NEOOSSC_GAMMA_ROM_STUDY') == '1'
        rtl_inputs = prepare_gamma_study(ROOT,tmp) if study else [ROOT/'rtl/scanconverter.v']
        command = verilator + ['--cc', '--exe', '--build', '-j', '2',
            '--top-module', 'scanconverter', '--Mdir', str(tmp/'obj'),
            '-Wno-fatal', '-CFLAGS', f'-DSL_HYBRIDSTR_MAX={hybrid_max} -DINPUT_RGB_LATENCY={rgb_latency}', '-I'+str(ROOT/'rtl'),
            *map(str,rtl_inputs), str(ROOT/'rtl/neogeo_pixel.v'), str(ROOT/'rtl/videogen.v'),
            str(ROOT/'rtl/lpm_mult_8x5_9.v'), str(ROOT/'rtl/lpm_mult_sl.v'),
            str(HERE/'lpm_mult_model.sv'), str(tmp/'linebuf_stub.sv'),
            str(HERE/'test_video.cpp')]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode:
            print(result.stdout)
            raise SystemExit(result.returncode)
        categories = Counter(re.findall(r'%Warning-([A-Z0-9_]+)', result.stdout))
        print('Verilator build passed; warnings:', dict(categories), flush=True)
        args=[]
        if os.environ.get('NEOOSSC_MASK_PREVIEW'):
            folder=Path(os.environ['NEOOSSC_MASK_PREVIEW']).resolve()
            args=['--mask-preview',str(folder/'masks.txt'),str(folder/'masks.ppm')]
        subprocess.run([str(tmp/'obj/Vscanconverter'),*args], check=True, cwd=tmp if study else None)
        if os.environ.get('NEOOSSC_NO_SIGNAL_PREVIEW'):
            file = Path(os.environ['NEOOSSC_NO_SIGNAL_PREVIEW']).resolve()
            subprocess.run([str(tmp/'obj/Vscanconverter'), '--no-signal-preview', str(file)],
                           check=True, cwd=tmp if study else None)
        if not study and not args:
            run_status_osd(verilator, tmp)
        if study: print('PASS P2 scaler study (external source/model LPM; not hardware)')
if __name__ == '__main__':
    run()
