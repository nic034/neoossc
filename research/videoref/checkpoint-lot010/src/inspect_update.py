"""Factual container inspection; entropy is not an encryption detector."""
import collections,hashlib,json,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def entropy(b):
 c=collections.Counter(b);n=len(b)
 return -sum(v/n*math.log2(v/n) for v in c.values()) if n else 0
b=(ROOT/'firmware/videorefup.bin').read_bytes();p=b[512:];blocks=collections.Counter(p[i:i+16] for i in range(0,len(p)-15,16))
r={'file_sha256':hashlib.sha256(b).hexdigest(),'header_size':512,'payload_size':len(p),'payload_sha256':hashlib.sha256(p).hexdigest(),'stored_sha256':b[0xc0:0xe0].hex(),'sha256_valid':hashlib.sha256(p).digest()==b[0xc0:0xe0],'magic':b[:64].split(b'\0')[0].decode(),'version':b[64:128].split(b'\0')[0].decode(),'nonzero_header_offsets':[i for i,v in enumerate(b[:512]) if v],'payload_entropy_bits_per_byte':entropy(p),'aligned_16byte_duplicate_excess':sum(v-1 for v in blocks.values()),'entropy_4096byte_windows':[{'offset':512+i,'length':len(p[i:i+4096]),'entropy':entropy(p[i:i+4096])} for i in range(0,len(p),4096)],'limits':'No encryption, compression format, CPU architecture or application semantics established.'}
(ROOT/'results/update_header.bin').write_bytes(b[:512]);(ROOT/'results/update_payload.bin').write_bytes(p)
(ROOT/'results/update_analysis.json').write_text(json.dumps(r,indent=2)+'\n')
print(json.dumps({k:v for k,v in r.items() if k not in ('entropy_4096byte_windows','nonzero_header_offsets')},indent=2))
