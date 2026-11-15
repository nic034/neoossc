"""Reproduce the tested local build without installing into system directories.
Requires git, CMake, g++, make, Python3 and system liblzma.so.5.
Usage: python3 src/build_mistral.py /absolute/path/to/build-workspace
"""
import argparse,pathlib,subprocess
p=argparse.ArgumentParser();p.add_argument('workspace',type=pathlib.Path);a=p.parse_args();w=a.workspace.resolve();w.mkdir(parents=True,exist_ok=True)
def run(args,**kw):subprocess.run(list(map(str,args)),check=True,**kw)
for name,url,commit in [('mistral','https://github.com/Ravenslofty/mistral.git','de01f8ed2fc654c8035c9c36c4672fe071ed0045'),('xz','https://github.com/tukaani-project/xz.git','a522a226545730551f7e7c2685fab27cf567746c')]:
 target=w/name
 if not target.exists():
  run(['git','init',target]);run(['git','-C',target,'remote','add','origin',url]);run(['git','-C',target,'fetch','--depth','1','origin',commit]);run(['git','-C',target,'checkout','--detach',commit])
 actual=subprocess.check_output(['git','-C',target,'rev-parse','HEAD'],text=True).strip()
 if actual!=commit:raise RuntimeError('Unexpected commit: '+actual)
patch=pathlib.Path(__file__).resolve().parent/'mistral_index_zero.patch'
target=w/'mistral/mistral-cv/main.cc'
if 'if(r == 0xffffffff)' not in target.read_text():run(['git','-C',w/'mistral','apply',patch])
route_patch=pathlib.Path(__file__).resolve().parent/'mistral_frontier_zero.patch'
route_target=w/'mistral/libmistral/cv-rmux.cc'
route_text=route_target.read_text()
if 'while(s && mode[s] != 1)' in route_text:run(['git','-C',w/'mistral','apply',route_patch])
elif 'assert(mode[s] == 1)' not in route_text:raise RuntimeError('Unexpected frontier implementation')
lib=pathlib.Path('/usr/lib/x86_64-linux-gnu/liblzma.so.5')
if not lib.exists():raise RuntimeError('Adapt system liblzma path for this platform')
local=w/'local/lib';local.mkdir(parents=True,exist_ok=True);link=local/'liblzma.so'
if not link.exists():link.symlink_to(lib)
run(['cmake','-S',w/'mistral','-B',w/'build','-DCMAKE_BUILD_TYPE=Release','-DCMAKE_CXX_FLAGS=-I'+str(w/'xz/src/liblzma/api'),'-DCMAKE_EXE_LINKER_FLAGS=-L'+str(local)])
run(['cmake','--build',w/'build','-j1'])
print(w/'build/mistral-cv/mistral-cv')
