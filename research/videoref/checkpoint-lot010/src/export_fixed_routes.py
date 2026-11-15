"""Export example fixed-path transfers. No LUT/FF/video function is modeled."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'results/routes_polarity'
def export():
 code=['/* Fixed routing examples under pinned Mistral, not hardware validated. */','#include <stdint.h>'];proof=[]
 for key in ['ce','pro']:
  for i,r in enumerate(json.loads((OUT/f'{key}_examples.json').read_text())):
   name=f'rea_{key}_fixed_route_{i}';parity=r['parity'];code.append(f'uint8_t {name}(uint8_t x) {{ return (uint8_t)((x & 1u) ^ {parity}u); }}')
   proof.append({'variant':key,'function':name,'source':r['source'],'destination':r['destination'],'parity':parity,'boundary':r['boundary'],'source_driver_excluded':True,'hardware_verified':False})
 (OUT/'fixed_routes.c').write_text('\n'.join(code)+'\n');(OUT/'fixed_routes.json').write_text(json.dumps(proof,indent=2)+'\n')
if __name__=='__main__':export()
