#!/usr/bin/env python3
"""Compare official 1.12 and candidate RTL; linebuffer is explicitly stubbed."""
import argparse,hashlib,os,re,shlex,subprocess,tempfile
from pathlib import Path

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--baseline',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True);a=p.parse_args()
 baseline=a.baseline.resolve();candidate=a.candidate.resolve();here=Path(__file__).resolve().parent
 raw=(baseline/'rtl/scanconverter.v').read_bytes()
 if hashlib.sha256(raw).hexdigest()!='1f28e470f44325e1f8a20fa4564ed5d544c7de7a2953e80a56d98a506aaf2980':
  raise ValueError('baseline is not the pinned official 1.12 scanconverter')
 original=raw.decode()
 # Official 1.12 declares a procedurally assigned signal as wire. Normalize
 # only this declaration in the baseline model for strict Verilator parsing.
 original=original.replace('wire bfi_frame;', 'reg bfi_frame;')
 with tempfile.TemporaryDirectory(prefix='neoossc-112-') as folder:
  t=Path(folder)
  (t/'original.v').write_text(original.replace('module scanconverter (','module scanconverter_baseline (',1))
  interface=original[original.index('module scanconverter ('):original.index('parameter EMIF_ENABLE')]
  ports=re.findall(r'(input|output)\s+(?:reg\s+)?(\[[^\]]+\]\s+)?(\w+)',interface)
  declarations=[]
  for kind,width,name in ports:
   declarations.append(f'{kind} wire {width or ""}{name}')
   if kind=='output':declarations.append(f'output wire {width or ""}{name}_baseline')
  instances=[]
  for module,suffix in [('scanconverter',''),('scanconverter_baseline','_baseline')]:
   connections=[f'.{name}({name+suffix if kind=="output" else name})' for kind,width,name in ports]
   instances.append(module+' u'+(suffix or '_candidate')+' ('+','.join(connections)+');')
  (t/'pair.sv').write_text('module pair(\n'+',\n'.join(declarations)+'\n);\n'+'\n'.join(instances)+'\nendmodule\n')
  source=(candidate/'rtl/linebuf_top.v').read_text();interface=source[source.index('module linebuf_top'):source.index('localparam EMIF_WR_MAXBURST')]
  outputs=re.findall(r'output\s+(?:reg\s+)?(?:\[[^\]]+\]\s+)?(\w+)',interface)
  (t/'linebuf_stub.sv').write_text(interface+'\n'+'\n'.join(f"assign {n} = '0;" for n in outputs)+'\nendmodule\n')
  files=[t/'pair.sv',t/'original.v',candidate/'rtl/scanconverter.v',candidate/'rtl/neogeo_pixel.v',candidate/'rtl/videogen.v',candidate/'rtl/lpm_mult_8x5_9.v',candidate/'rtl/lpm_mult_sl.v',t/'linebuf_stub.sv',here.parent/'video_rtl/lpm_mult_model.sv',here/'test_pair.cpp']
  cmd=shlex.split(os.environ.get('VERILATOR','verilator'))+['--cc','--exe','--build','-j','2','--top-module','pair','--Mdir',str(t/'obj'),'-Wno-fatal','-I'+str(candidate/'rtl')]+list(map(str,files))
  r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
  if r.returncode:print(r.stdout);return r.returncode
  return subprocess.run([str(t/'obj/Vpair')],check=False).returncode
if __name__=='__main__':raise SystemExit(main())
