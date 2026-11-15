"""Install M9K v0.21 and v0.22 offline tools into an exact NeoOSSC checkout.

No commit/push, no JTAG, no image writing; dry-run by default.
Refuse to replace any manually changed source file.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import shutil
import sys

PACKAGE = Path(__file__).resolve().parent
ADDITIONS = (
    'research/ep4ce15_m9k/solve_missing.py',
    'research/ep4ce15_m9k/rank_interleave.py',
    'tests/m9k_missing/test_solve_missing.py',
    'tests/m9k_interleave/test_rank_interleave.py',
    'tests/m9k_interleave/test_apply_v22.py',
    'docs/BANC_V21_M9K_SOLVER.md',
    'docs/BANC_V22_M9K_PATTERN.md',
)
MARK = '## Checkpoint v0.22 — motif M9K confirmé sur 96 bitplanes'
ROADMAP_UPDATE = f'''

{MARK}

- [x] Comparer les 3 cartes M9K connues : **4 schémas d'entrelacement
  identiques sur 96 plans** ; invariant vérifié sur les fichiers v0.19.
- [x] Ajouter un filtre RV32EMC + RV32E 16 registres et une recherche bornée
  des couples ordonnés parmi les 32 banques encore libres.
- [x] Préserver le niveau de preuve : score statistique seulement, aucun
  nouveau bloc binaire produit sans oracle indépendant.
- [x] Tester la chaîne v0.21/v0.22 sur fixtures synthétiques complètes,
  y compris 56 banques et 458752 bits avec SHA256.
- [ ] **Exécuter sur les 3 fichiers compressés réels du dépôt**, conserver
  les rapports JSON et confronter les meilleurs candidats à un oracle RV32E
  de la source officielle 1.12 (0x14000 en priorité, PC 0x14966).
- [ ] Ne certifier et rejouer les 8 Kio qu'une fois les 32 plans établis
  par données indépendantes et empreinte SHA256 contrôlée.

[Note technique v0.22](BANC_V22_M9K_PATTERN.md).
**Toujours** `FW112_BOOTED=false`, `NOT_QUALIFIED`, `flash_permission=false`.
'''


def install(checkout: Path, *, apply: bool) -> list[str]:
    checkout = checkout.resolve()
    if not (checkout/'AGENTS.md').is_file() or not (checkout/'validation'/'m9k_v19'/'candidate_results.json').is_file():
        raise ValueError('Target is not a NeoOSSC checkout with checkpoint v0.19')
    if 'Nicolas effectue lui-même les commits' not in (checkout/'AGENTS.md').read_text(encoding='utf-8'):
        raise ValueError('Commit policy differs from expected AGENTS.md; stopping')
    roadmap = checkout/'docs'/'ROADMAP_BANC_OSSC_18_FW112.md'
    content = roadmap.read_text(encoding='utf-8')
    if not content.startswith('# Plan d\'action actif —') or '0x14000' not in content:
        raise ValueError('Active roadmap differs from expected v0.20 layout')
    log = []
    # Preflight ALL files before writing any file.
    for rel in ADDITIONS:
        source = PACKAGE/rel
        dest = checkout/rel
        if not source.is_file():
            raise ValueError('Distribution is incomplete: '+rel)
        if dest.exists() and (not dest.is_file() or dest.read_bytes() != source.read_bytes()):
            raise ValueError('Would overwrite different existing file: '+rel)
        log.append(('ALREADY ' if dest.is_file() else 'INSTALL ') + rel)
    if MARK not in content:
        log.append('UPDATE  docs/ROADMAP_BANC_OSSC_18_FW112.md')
    else:
        log.append('ALREADY docs/ROADMAP_BANC_OSSC_18_FW112.md')
    if apply:
        for rel in ADDITIONS:
            source,dest=PACKAGE/rel,checkout/rel
            dest.parent.mkdir(parents=True,exist_ok=True)
            if not dest.exists():
                shutil.copy2(source,dest)
        if MARK not in content:
            roadmap.write_text(content+ROADMAP_UPDATE,encoding='utf-8')
    return log


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkout',type=Path)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args(argv)
    try:
        log=install(args.checkout,apply=args.apply)
    except (ValueError,OSError) as exc:
        print('REFUSED:',exc,file=sys.stderr)
        return 2
    print('APPLIED' if args.apply else 'DRY RUN; no changes')
    for row in log:
        print(' ',row)
    print('No commit, push or physical firmware operation performed.')
    return 0

if __name__=='__main__':
    raise SystemExit(main())