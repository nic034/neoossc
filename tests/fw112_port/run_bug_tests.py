#!/usr/bin/env python3
"""Execute actual controller fragments with sanitizers and an independent oracle."""
import argparse,os,re,subprocess,tempfile
from pathlib import Path

def loop(text):
 start=text.index('    for (i=0; i<10; i++) {');end=start;depth=0
 for end in range(text.index('{',start),len(text)):
  depth+=(text[end]=='{')-(text[end]=='}')
  if depth==0:return text[start:end+1]
 raise ValueError('unclosed loop')
def harness(root):
 text=(root/'software/sys_controller/ossc/av_controller.c').read_text()
 if '/* NG112_DIV_BEGIN */' in text:division=text.split('/* NG112_DIV_BEGIN */')[1].split('/* NG112_DIV_END */')[0]
 else:division=re.search(r'    clkcnt = pcnt_field/\(totlines>>!progressive\);',text)[0]
 return r'''
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
struct config { uint8_t sl_type,sl_str,sl_cust_c_str[6]; };
struct regs { uint32_t low,high,overlay; };
static unsigned divide(unsigned totlines,unsigned progressive,unsigned pcnt_field) {
 unsigned clkcnt;
 typedef uint32_t alt_u32;
DIVISION
 return clkcnt;
}
static struct regs columns(struct config *avconfig,unsigned interval) {
 unsigned i;
 struct { uint32_t sl_c_str_arr_l; } sl_config2={0};
 struct { uint32_t sl_c_str_arr_h,sl_c_overlay,sl_iv_x; } sl_config3={0,0,interval};
LOOP
 return (struct regs){sl_config2.sl_c_str_arr_l,sl_config3.sl_c_str_arr_h,sl_config3.sl_c_overlay};
}
int main(int argc,char**argv) {
 if(argc>1) {
  int bug=atoi(argv[1]);struct config c={0};
  if(bug==0){volatile unsigned y=divide(0,1,123);(void)y;}
  if(bug==1){c.sl_type=3;volatile struct regs r=columns(&c,0);(void)r;}
  if(bug==2){c.sl_str=15;volatile struct regs r=columns(&c,0);(void)r;}
  return 0;
 }
 unsigned dc=0,cc=0;
 for(unsigned t=0;t<=1024;t++)for(unsigned p=0;p<2;p++)for(unsigned k=0;k<3;k++) {
  unsigned value=k==0?0:k==1?123456:UINT32_MAX,den=t>>!p;
  assert(divide(t,p,value)==(den?value/den:0));dc++;
 }
 for(unsigned n=0;n<1024;n++) {
  struct config c={0};c.sl_type=n%4;c.sl_str=(n/4)%16;
  for(unsigned j=0;j<6;j++)c.sl_cust_c_str[j]=(n+j*7)%17;
  unsigned interval=n%10;struct regs r=columns(&c,interval),expected={0};
  for(unsigned j=0;j<10;j++) {
   unsigned strength=0;
   if(c.sl_type==3) {
    if(j>=6)continue;
    strength=(c.sl_cust_c_str[j]+15)%16;
    if(c.sl_cust_c_str[j])expected.overlay+=1u<<j;
   } else strength=c.sl_str;
   if(j<8)expected.low+=strength*(1u<<(4*j));else expected.high+=strength*(1u<<(4*(j-8)));
  }
  if(c.sl_type==1||c.sl_type==2)expected.overlay=(1u<<((interval+1)/2))-1;
  assert(r.low==expected.low&&r.high==expected.high&&r.overlay==expected.overlay);cc++;
 }
 printf("PASS controller bug bench: %u divider cases, %u column configurations\n",dc,cc);
}
'''.replace('DIVISION',division).replace('LOOP',loop(text))
def main():
 p=argparse.ArgumentParser();p.add_argument('--candidate',type=Path,required=True);p.add_argument('--baseline',type=Path,required=True);a=p.parse_args()
 env=os.environ.copy();env['ASAN_OPTIONS']=env.get('ASAN_OPTIONS','')+':detect_leaks=0'
 with tempfile.TemporaryDirectory(prefix='ng112-bugs-') as folder:
  t=Path(folder)
  for name,root in [('before',a.baseline),('after',a.candidate)]:
   (t/(name+'.c')).write_text(harness(root))
   subprocess.run(['gcc','-std=c11','-O0','-g','-Wall','-Wextra','-Werror','-Wno-unused-local-typedefs','-fsanitize=address,undefined','-fno-sanitize-recover=all',str(t/(name+'.c')),'-o',str(t/name)],check=True)
  for bug,signature in [(0,'division by zero'),(1,'out of bounds'),(2,'left shift')]:
   r=subprocess.run([str(t/'before'),str(bug)],env=env,capture_output=True,text=True)
   if r.returncode==0 or not any(x in r.stderr for x in ([signature,'stack-buffer-overflow'] if bug==1 else [signature])):raise RuntimeError('baseline did not reproduce '+signature+'\n'+r.stderr)
   print('REPRODUCED before: '+signature)
   subprocess.run([str(t/'after'),str(bug)],env=env,check=True)
  subprocess.run([str(t/'after')],env=env,check=True)
if __name__=='__main__':main()
