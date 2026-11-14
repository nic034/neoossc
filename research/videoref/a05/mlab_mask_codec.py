"""Invert the pinned nextpnr writer's MLAB mask representation.
This algebra does NOT establish physical LUT input/output polarities, modes,
or video meaning. See nextpnr's explicit TODOs about those polarities.
"""
MASK64=(1<<64)-1
PERM=(0,1,4,5,8,9,12,13,29,28,25,24,21,20,17,16,
      2,3,6,7,10,11,14,15,31,30,27,26,23,22,19,18,
      32,33,36,37,40,41,44,45,61,60,57,56,53,52,49,48,
      34,35,38,39,42,43,46,47,63,62,59,58,55,54,51,50)
def checked(mask):
 if type(mask) is not int or not 0<=mask<=MASK64:raise ValueError('uint64 mask required')
 return mask
def encode(writer_mask):
 value=checked(writer_mask)^MASK64
 return sum(((value>>i)&1)<<dest for i,dest in enumerate(PERM))
def decode(raw_mask):
 value=checked(raw_mask)
 return sum(((value>>src)&1)<<i for i,src in enumerate(PERM))^MASK64
def supported_lut5_mode(cell):
 """Only admit the simple non-arithmetic mode emitted by the pinned writer."""
 return cell['tmode']['decoded']=='E_0' and cell['bmode']['decoded']=='E_1' and cell['arith_sel']['decoded']=='LUT'
