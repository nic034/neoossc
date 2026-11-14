"""Design synthetic LUT4 experiments; no Cyclone V or Mistral hardware claims.

Hypothesis: physical address bit j receives logical input perm[j] XOR inv[j];
the raw output is optionally complemented. Actual bitstream encoding is unknown.
"""
import itertools

def transform(mask, perm, inv, out):
    if not 0 <= mask <= 0xffff or sorted(perm) != list(range(4)) or not 0 <= inv < 16 or out not in (0, 1):
        raise ValueError('invalid hypothesis')
    result = 0
    for physical in range(16):
        logical = 0
        for j in range(4):
            logical |= (((physical >> j) & 1) ^ ((inv >> j) & 1)) << perm[j]
        result |= (((mask >> logical) & 1) ^ out) << physical
    return result

def hypotheses():
    return [(p, i, o) for p in itertools.permutations(range(4)) for i in range(16) for o in range(2)]

def candidates(observations):
    """Pairs of (logical truth table, observed raw table); retain all matches."""
    return [h for h in hypotheses() if all(transform(m, *h) == raw for m, raw in observations)]

if __name__ == '__main__':
    fixtures = [0x6996, 0x8e2d, 0x4b17, 0xaaaa]
    remaining = candidates([(m, m) for m in fixtures])
    print('Fixtures:', ', '.join(f'0x{x:04x}' for x in fixtures))
    print('Synthetic identity-compatible hypotheses:', len(remaining))
    print('No observed bitstream or hardware mapping is inferred.')
