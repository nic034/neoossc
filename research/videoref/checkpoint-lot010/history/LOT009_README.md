# REA Videoref 4K — checkpoint 2026-11-14, lot 009

## Résultat

Reprise de `REA_VIDEOREF_checkpoint_20261114_lot008.zip`, SHA256
`24d83e7a4a9df3cb3c195f276214c51170406d75310c2121f90e2d3790dd4b09`.
Son manifeste est valide. Les trois fichiers de `videoref_196.zip` correspondent
toujours exactement aux copies du checkpoint.

Ce lot traite le blocage LUT4 sans inventer de sémantique matérielle. Le code
nextpnr épinglé inverse les entrées et le masque, mais marque lui-même ces deux
choix `TODO`. Aucun outil Quartus ni fixture indépendante générée par Quartus
n'est disponible dans l'environnement contrôlé. Il serait donc incorrect de
choisir la convention nextpnr comme vérité Cyclone V.

## Port C paramétrique

`src/lut4_hypothesis_model.c` fournit trois opérations portables :

- évaluation d'un vecteur logique ;
- décodage masque brut → table de vérité ;
- encodage inverse table de vérité → masque brut.

Le modèle représente explicitement les 768 conventions possibles retenues :
24 permutations des quatre entrées, 16 motifs d'inversion d'entrée et deux
polarités de sortie. Il valide strictement les paramètres et n'écrit pas la
sortie en cas d'erreur. Ce code est une reconstruction d'analyse, **pas** du
source original du Videoref 4K.

## Inventaire invariant

`src/classify_lut4_hypotheses.py` classe les 16 bits bas de chaque enregistrement
`LUT_MASK` sous le groupe complet des 768 hypothèses. Une forme canonique permet
de faire des rapprochements stables sans choisir la polarité ni l'ordre des
ports. Le degré algébrique, le nombre d'entrées essentielles et le poids à
complément près sont également invariants.

| Inventaire brut | CE / A5 | Pro / A7 |
|---|---:|---:|
| Enregistrements `LUT_MASK` | 29080 | 56480 |
| Masques 64 bits distincts | 8554 | 13210 |
| Tables basses 16 bits distinctes | 1488 | 1852 |
| Occurrences basses non constantes | 19758 | 37309 |
| Classes sous 768 hypothèses | 66 | 78 |

Soixante classes sont communes, six seulement observées côté CE et dix-huit
seulement côté Pro. Cela constitue un index de comparaison, pas la preuve que
chaque enregistrement est actif. Les modes LUT, les tranches supérieures, les
multiplexeurs de sortie et la logique séquentielle ne sont pas déduits ici.

Pour les deux fragments asymétriques déjà sélectionnés :

| Variante | Masque brut | Canonique | Orbite | Degré ANF | Entrées essentielles |
|---|---:|---:|---:|---:|---:|
| CE | `f5f4` | `001f` | 384 | 4 | 4 |
| Pro | `ff6a` | `001e` | 384 | 3 | 4 |

Ces propriétés sont démontrées pour les tables brutes sous les ambiguïtés
déclarées. La fonction matérielle et la fonction vidéo restent non identifiées.

## Validation

- 768 hypothèses comparées entre l'implémentation C et un oracle Python pour
  quatre masques asymétriques ;
- roundtrip C exhaustif des 65536 masques pour trois conventions asymétriques ;
- évaluation exhaustive des 16 vecteurs sur 128 cas pseudo-aléatoires ;
- invariants vérifiés sur les orbites complètes des fragments ;
- catalogue reproductible depuis les CSV d'extraction ;
- suite complète de non-régression : **56 tests réussis**.

Reproduction :

```sh
python3 src/classify_lut4_hypotheses.py
python3 -m unittest discover -s tests -v
python3 src/validate_lot009.py
```

## Limites

Une extraction de bitstream n'est pas une netlist récupérée ; le routage et les
tables dérivés ne sont pas le source applicatif ; ce modèle paramétrique n'est
pas encore une reconstruction fonctionnelle complète. Aucun C/Verilog original,
aucune fonction de scaler, synchronisation, masque CRT ou interface n'a été
récupéré. `videorefup.bin` reste opaque : architecture CPU et chiffrement éventuel
ne sont pas établis.

Le modèle et le niveau de raisonnement demandés par Nicolas ne sont pas
confirmés par l'environnement. Aucun flash et aucune publication externe n'ont
été effectués.
