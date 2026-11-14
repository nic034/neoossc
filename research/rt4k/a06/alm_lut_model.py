"""Raw combinational ALM LUT-mode diagram hypothesis, before FF/arith muxes.
Mask is a normalized table representation, not unqualified MLAB CRAM data.
No input/output electrical polarity or undocumented register mapping is assumed.
"""
TOP_MODES=('E_0','F_0','D_E','D_F')
BOTTOM_MODES=('E_1','F_1','C_E','C_F')
PINS=('A','B','C','D','E0','E1','F0','F1','TF','BF')
def evaluate(mask,pins,top_mode,bottom_mode):
 if type(mask) is not int or not 0<=mask<(1<<64):raise ValueError('uint64 mask required')
 if len(pins)!=10 or any(type(v) is not int or v not in (0,1) for v in pins):raise ValueError('ten binary pins required')
 if top_mode not in TOP_MODES or bottom_mode not in BOTTOM_MODES:raise ValueError('unsupported mode')
 a,b,c,d,e0,e1,f0,f1,tf,bf=pins
 ta,ts={'E_0':(e0,0),'F_0':(tf,0),'D_E':(d,e0),'D_F':(d,tf)}[top_mode]
 ba,bs={'E_1':(e1,1),'F_1':(bf,1),'C_E':(c,e1),'C_F':(c,bf)}[bottom_mode]
 abc=a+2*b+4*c;abd=a+2*b+4*d
 cells=[(mask>>(abc+8*ta))&1,(mask>>(32+abd+8*ba))&1,
        (mask>>(16+8*ta+abc))&1,(mask>>(48+8*ba+abd))&1]
 return cells[ts+2*f0],cells[bs+2*f1]

def register_hypotheses(cell):
 # The schematic labels the PKREG mux at FFT0 as TPKREG0; the nextpnr
 # writer explicitly uses TPKREG1 for FFT0. Preserve disagreement.
 return {name:('EF_input' if int(cell[field]['raw'],16) else 'ALM_comb_output')
         for name,field in [('nextpnr','tpkreg1'),('schematic','tpkreg0')]}

def partial_evaluate(mask,pins,top_mode,bottom_mode):
 """Unknown pins stay unconstrained; return None unless every completion agrees."""
 import itertools
 if len(pins)!=10 or any(v is not None and (type(v) is not int or v not in (0,1)) for v in pins):raise ValueError('pins must be binary or None')
 results=[set(),set()]
 for values in itertools.product(*[(0,1) if v is None else (v,) for v in pins]):
  pair=evaluate(mask,values,top_mode,bottom_mode)
  for i,v in enumerate(pair):results[i].add(v)
 return tuple(next(iter(s)) if len(s)==1 else None for s in results)
