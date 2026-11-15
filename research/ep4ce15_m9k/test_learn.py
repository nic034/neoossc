"""Independent synthetic oracles for the calibration solver, not chip proof."""
import importlib.util
from pathlib import Path
import random
import numpy as np

spec=importlib.util.spec_from_file_location('m9k_learn',Path(__file__).with_name('learn.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


def fixture(duplicate=False,missing=False):
    rng=random.Random(25119)
    base=bytes(rng.getrandbits(8) for _ in range(64))
    positions=rng.sample(range(512),65)
    mapping=positions[:64]
    def encode(logical):
        output=bytearray(base)
        for index,value in enumerate(logical):
            if missing and index==17:continue
            if value:
                cell=mapping[index];output[cell//8]^=1<<(cell%8)
        # A parity-dependent cell mimics a plausible calibration index but
        # disagrees with independent held-out patterns. Duplicate mode instead
        # produces a true ambiguous physical replica and must be rejected.
        extra=logical[7] if duplicate else logical[1]^logical[8]^logical[19]
        if extra:
            cell=positions[64];output[cell//8]^=1<<(cell%8)
        return bytes(output)
    zero=encode([0]*64);ones=encode([1]*64)
    planes=[encode([(i>>plane)&1 for i in range(64)]) for plane in range(6)]
    held=[]
    for _ in range(16):
        logical=np.array([rng.getrandbits(1) for _ in range(64)],dtype=np.uint8)
        held.append((encode(logical),logical))
    return mapping,zero,ones,planes,held


def run():
    mapping,zero,ones,planes,held=fixture()
    learned,polarity,report=m.fit_mapping(zero,ones,planes,held,total=64)
    assert report['full_mapping'] and report['candidate_physical_cells']==65
    assert report['accepted_cells']==64
    assert list(learned)==mapping
    assert list(polarity)==[(zero[p//8]>>(p%8))&1 for p in mapping]
    print('PASS logical permutation/polarity recovered; parity-like false cell rejected')
    for kwargs,key in [({'duplicate':True},'ambiguous_bits'),({'missing':True},'missing_bits')]:
        _,zero,ones,planes,held=fixture(**kwargs)
        learned,_,report=m.fit_mapping(zero,ones,planes,held,total=64)
        assert learned is None and not report['full_mapping'] and report[key]>0
        print('PASS '+key+' blocks map certification')
    _,zero,ones,planes,held=fixture()
    learned,_,report=m.fit_mapping(zero,ones,planes,held[:2],total=64)
    assert learned is None and not report['full_mapping']
    print('PASS insufficient held-out evidence blocks map certification')


if __name__=='__main__':run()
