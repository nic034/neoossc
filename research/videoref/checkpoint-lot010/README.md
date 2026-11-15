# REA Videoref 4K — checkpoint 2026-11-15, lot 010

## Résultat

Reprise du dernier checkpoint Library,
`REA_VIDEOREF_checkpoint_20261114_lot009.zip`, SHA256
`1f2022c005b3d97776b206433a64006bcc23943673329baf63da4e3f7a6eabd0`.
Son manifeste est valide. Les trois fichiers de `videoref_196.zip` correspondent
octet pour octet aux copies du checkpoint.

La fixture Quartus indépendante demandée au plan n'est toujours pas disponible.
Le lot poursuit donc la piste utile suivante : rechercher des LUT4-A homologues
entre les bitstreams CE/A5 et Pro/A7 sans choisir l'une des 768 conventions de
ports et de polarité encore possibles.

## Rapprochement A5/A7

`src/match_lut_homologues.py` construit une empreinte conservatrice pour les LUT
LAB dont :

- le mode A est `E_0`, `D_E` ou `D_F` ;
- la sortie `FFT0` est configurée `NLUT` ;
- les quatre entrées modélisées et la sortie possèdent chacune une unique arête
  de frontière avec provenance ;
- la table basse 16 bits n'est pas constante.

L'empreinte contient la classe canonique LUT sous les 768 hypothèses, le mode,
les quatre couples type-de-bloc/port source ordonnés et le couple type-de-bloc/
port consommateur. Les coordonnées physiques et indices d'ALM sont ignorés :
l'unicité annoncée vaut uniquement dans cette abstraction déclarée.

| Inventaire qualifié | CE / A5 | Pro / A7 |
|---|---:|---:|
| LUT non constantes avec frontière complète | 575 | 988 |
| Empreintes structurelles distinctes | 556 | 979 |

Résultat croisé :

- 13 groupes d'empreintes communs ;
- **11 couples strictement un-à-un** dans les deux variantes ;
- 2 groupes restent ambigus et ne sont pas appariés arbitrairement ;
- au moins 14 emplacements sont appariables dans les groupes communs.

Chaque couple strict conserve les lignes exactes et SHA256 des trois réglages
(`LUT_MASK`, mode, sélection de sortie), des quatre arêtes d'entrée et de
l'arête de sortie. Les masques CE et Pro sont reliés par 12 à 96 transformations
possibles selon le couple ; aucune transformation n'est sélectionnée comme
vérité matérielle.

Exemples :

| CE | Pro | Classe | Hypothèses de transformation |
|---|---|---:|---:|
| `LAB.064.058.1 / fffc` | `LAB.067.046.8 / ffcf` | `0003` | 12 |
| `LAB.022.005.7 / c0c0` | `LAB.075.012.6 / c0c0` | `000f` | 16 |
| `LAB.018.044.2 / a55a` | `LAB.027.059.2 / a55a` | `3cc3` | 96 |

## Port C et validation

`src/lut4_equivalence_model.c` ajoute au moteur C du lot 009 un compteur de
transformations équivalentes. Il énumère les 768 hypothèses sans dépendre de
Python et sans assimiler équivalence de table à équivalence matérielle.

Contrôles réalisés :

- inventaire déterministe régénéré depuis les deux bases IR ;
- provenance exacte contrôlée ligne par ligne pour les 11 couples stricts ;
- compteur C comparé à l'oracle Python pour tous les couples ;
- groupes ambigus explicitement laissés non appariés ;
- compilation C stricte `-Wall -Wextra -Werror` ;
- suite complète de non-régression : **61 tests réussis**.

Reproduction :

```sh
python3 src/match_lut_homologues.py
python3 -m unittest discover -s tests -v
python3 src/validate_lot010.py
```

## Limites

Ces couples sont des candidats structurels, pas une netlist équivalente prouvée
ni du RTL commun récupéré. Une extraction de bitstream, une représentation IR,
une reconstruction fonctionnelle et le source original restent quatre niveaux
distincts. Registres, horloges, resets, enables, tranches supérieures du masque,
MLAB/LUTRAM et timing ne sont pas inclus.

Aucune fonction vidéo, scaler, synchronisation, masque CRT ou interface n'est
encore identifiée. `videorefup.bin` reste opaque ; architecture CPU et chiffrement
éventuel ne sont pas établis. Le modèle SOL et le niveau de raisonnement demandés
ne sont pas confirmés par l'environnement. Aucun flash et aucune publication
externe n'ont été effectués.
