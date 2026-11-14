"""Enumerate unresolved polarity hypotheses. No hypothesis is selected as hardware truth."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def transform(mask,input_xor,output_xor):
 if not 0<=mask<=65535 or not 0<=input_xor<16 or output_xor not in (0,1):raise ValueError('invalid polarity hypothesis')
 return sum(((((mask>>(i^input_xor))&1)^output_xor)<<i) for i in range(16))
def audit():
 records=json.loads((ROOT/'results/functional/fragments.json').read_text());out=[]
 for rec in records:
  raw=int(rec['mask16'],16);alternatives=[]
  for inv in range(16):
   for ox in range(2):
    result=transform(raw,inv,ox)
    alternatives.append({'input_xor':inv,'output_xor':ox,'truth_mask':f'{result:04x}','differing_vectors_from_raw':(result^raw).bit_count(),'hardware_verified':False})
  out.append({'variant':rec['variant'],'raw_mask':rec['mask16'],'raw_model_hardware_status':'not_established','nextpnr_style_all_in_out_inverted_example':next(a for a in alternatives if a['input_xor']==15 and a['output_xor']==1),'distinct_truth_masks':len({a['truth_mask'] for a in alternatives}),'hypotheses':alternatives,'applicability':'Sensitivity analysis only. nextpnr has TODO caveats; CE D_F is outside its simple E_0 encoding.'})
 (ROOT/'results/polarity/lut_hypotheses.json').write_text(json.dumps(out,indent=2)+'\n')
 proof={'mistral_commit':'de01f8ed2fc654c8035c9c36c4672fe071ed0045','nextpnr_commit':'5e2718b6364e189e414c35b8eef3db4d5e3c0773','claims':{'TDFF0_NLUT':'nextpnr write_alm selects NLUT for comb_out routed to FFT0; corroborated by Mistral timing classification','input_polarity':'nextpnr compute_lut_mask inverts ordinary physical input states and contains TODO check','mask_polarity':'nextpnr compute_lut_mask complements final mask and contains TODO certain paths','hardware_equivalence':'not established'},'evidence_files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'reference/polarity').iterdir() if p.is_file()}}
 (ROOT/'results/polarity/source_audit.json').write_text(json.dumps(proof,indent=2)+'\n');return out
if __name__=='__main__':audit()
