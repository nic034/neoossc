#!/usr/bin/env python3
"""Cycle-level software comparison of old registered output vs ROM candidate."""
from pathlib import Path
from random import Random
from generate_gamma import reference, level
ROM = tuple(int(v,16) for v in Path(__file__).with_name('gamma.hex').read_text().split())

def soft(v,p,q,mode,count):
    if not count or not mode: return v
    if mode == 1: return (3*v+p+2)//4
    if mode == 2 or count == 1: return (v+p+1)//2
    return (v+2*p+q+2)//4

class History:
    def __init__(self):
        self.prev=0; self.count=0; self.p=(0,)*3; self.q=(0,)*3
    def effective(self,c,r,v):
        return self.count if r and v and self.prev==c else 0
    def output(self,pixel,c,r,v):
        h=self.effective(c,r,v)
        return tuple(soft(x,p,q,c>>4,h) for x,p,q in zip(pixel,self.p,self.q))
    def advance(self,pixel,c,r,v):
        h=self.effective(c,r,v); self.prev=c
        if not r or not v:
            self.count=0; self.p=(0,)*3; self.q=(0,)*3
        else:
            self.count=min(h+1,2); self.q=self.p; self.p=pixel

def run():
    old=History(); new=History(); delayed=((0,)*3,0,False,False)
    rng=Random(0x4e454f); checks=0
    def check(rgb,c,r,v):
        nonlocal delayed,checks
        pixel=tuple(reference(c&3,level((c>>2)&3,x)) for x in rgb)
        expect=old.output(pixel,c,r,v); old.advance(pixel,c,r,v)
        new.advance(*delayed)
        delayed=(tuple(ROM[(c&3)*256+level((c>>2)&3,x)] for x in rgb),c,r,v)
        got=new.output(*delayed)
        assert got==expect,(checks,rgb,c,r,v,got,expect)
        checks+=1
    check((0,0,0),0,False,False)
    # All configurations, full ramps and history fill/clear.
    for c in range(64):
        check((255,0,127),c,True,False)
        for i in range(256): check((i,255-i,(17*i+9)&255),c,True,True)
    c=0
    for i in range(100000):
        if rng.randrange(13)==0: c=rng.randrange(64)
        check(tuple(rng.randrange(256) for _ in range(3)),c,rng.randrange(103)!=0,rng.randrange(11)!=0)
    print(f'PASS {checks} pixel cycles, {3*checks} channel comparisons (software model)')
    print('All 64 configurations; ramps, random pixels, reset, blanking, mode changes.')
    print('NOT HDL simulation or Quartus; integration in scanconverter remains unqualified.')
if __name__=='__main__': run()
