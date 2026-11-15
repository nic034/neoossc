# v0.22 — Invariant d'entrelacement des M9K et recherche ciblée 0x14966

15 novembre 2026. Cible : Bitfunx OSSC Classic PCB 1.8, stock **1.12-aud**, PULPino RV32EMC.
Ce lot complète v0.21 **sans flasher ni créer d'image CPU non vérifiée**.

## Découverte attestée dans le checkpoint v0.19 GitHub

En comparant les trois cartes de plans de bits du dépôt :
`candidate_results.json` (0x10000), `mode_table_block_map.json` (0x16000),
`menu_data_block_map.json` (0x18000), il apparaît que **les quatre motifs
logiques sont exactement identiques entre les trois blocs**, soit **96 plans
recoupés**. La représentation qui suit note les deux M9K d'un octet `A/B`
et les quatre bits physiques `0..3` de chacun :

| Octet du mot RV32 | Plan 0 → 7 : banque/lane |
|---|---|
| 0 | A0 B0 B1 A1 B2 A2 B3 A3 |
| 1 | A0 B0 B1 B2 A1 A2 B3 A3 |
| 2 | A0 B0 B1 A1 B2 A2 B3 A3 |
| 3 | A0 A1 B0 A2 B1 B2 A3 B3 |

Couples observés :

| Bloc de RAM | Octet 0 | Octet 1 | Octet 2 | Octet 3 |
|---|---|---|---|---|
| 0x10000 | 21/20 | 26/27 | 51/44 | 32/46 |
| 0x16000 | 22/38 | 2/16 | 54/42 | 45/48 |
| 0x18000 | 40/35 | 6/24 | 49/30 | 28/25 |

**Preuve :** vérification exacte de l'identité des structures sur les trois
cartes enregistrées (24 banques physiques). **Hypothèse à éprouver** : ces
schémas devraient s'appliquer aussi à 0x12000 et 0x14000. Aucun ordre des huit
banques inconnues n'est encore établi par cette observation.

## Nouveau code

`research/ep4ce15_m9k/rank_interleave.py` :

1. Valide la structure et l'identité des 96 plans dans les trois fichiers de
   référence, et refuse toute divergence de motifs.
2. Réutilise **le vrai** décodeur v0.21 pour contrôler les 56 M9K (SHA256
   image FPGA, carte et polarité), puis reproduit octet pour octet les 24 Kio
   de v0.19. Si une seule empreinte diverge, l'exécution s'arrête.
3. Énumère les couples ordonnés possibles parmi les 32 banques inutilisées.
   La recherche classe des **hypothèses** au moyen des opcodes légaux RV32EMC,
   des 16 registres RV32E, des formats et des fonctions RVC. Les octets
   sont pondérés dans la fenêtre autour du mot 601, cible PC 0x14966.
4. Utilise un **beam search non exhaustif et borné** : il écarte des candidats
   par score statistique, et **ne démontre aucune unicité**. Un score élevé
   n'est **ni une preuve d'authenticité, ni un critère suffisant** pour
   exécuter les octets comme du code réel.
5. Produit un rapport JSON, **jamais de binaire**, même si la première
   hypothèse atteint un score parfait. Seul le solveur à oracle indépendant
   `solve_missing.py` (v0.21) peut créer un bloc, après preuve exacte des
   32 bitplanes contre un masque de bits connu indépendamment.

Les comparaisons RVC ne sont que des filtres structurels ; elles ne valident
ni toutes les extensions PULP, ni le découpage réel des instructions traversant
les frontières de mots. Les ressources FPGA restantes peuvent appartenir à
d'autres fonctions que le programme CPU.

## Exécution

Sur un clone qui contient les vrais fichiers `validation/m9k_v19` et
`validation/jic_v18` :

```sh
python research/ep4ce15_m9k/rank_interleave.py \
  --repo . --output validation/m9k_v22/structural_hypotheses.json
python -m unittest discover -s tests/m9k_interleave -v
python -m unittest discover -s tests/m9k_missing -v
```

La recherche standard utilise 256 mots autour de l'index 601, avec
un `beam` limité (`10` couples initiaux, `6` demi-mots, `6` couples hauts).
Elle peut être élargie prudemment via `--words`, `--first-pairs`,
`--low-halves`, `--upper-first-pairs` et `--max-hypotheses`, avec
limites strictes de sécurité CPU/mémoire.

Le rapport indique explicitement `search_mode=PRUNED_BEAM_NON_EXHAUSTIVE` et
`reconstructed_missing_block=false`. Il faut confirmer les propositions
avec **un oracle indépendant** (compilation des sources stock 1.12,
empreintes de fonctions, désassemblage connu, ou mesures de la RAM réelle).

## Validation et limite actuelle

- **96/96 plans des trois cartes v0.19** : motif exact et identique, vérifié
  à partir de fichiers GitHub ; cela n'implique pas encore que les données
  sources du JIC complet ont été redécodées dans ce lot.
- **11/11 tests** du solveur v0.22 sur fixtures synthétiques, dont un parcours
  complet de 56 banques avec vérification SHA256 et contrôle de non-génération
  des images non attestées.
- Les **6 tests** de la base v0.21 doivent être lancés en plus ; ils couvrent
  la décompression XZ, la reconstruction par masque/oracle et les erreurs.
- Le matériel Windows 10/11 et le banc Python v0.20 entier ne sont pas
  qualifiés par ces tests, et les GitHub Actions du projet ne démarrent
  actuellement aucun runner.
- **L'analyse de la vraie région compressée 501330 octets depuis GitHub**
  n'a **pas encore été exécutée localement** : la région et les deux fichiers
  de calibration ne sont pas montés dans le conteneur courant, et le JIC de
  la bibliothèque n'a pas pu être matérialisé. Aucune hypothèse de banques
  cible ne doit donc être annoncée comme confirmée.

## Suite

1. Rejouer le programme avec les 24 Kio certifiés à PC=0x14966 pour conserver
   la trace 1958 instructions, puis produire le JSON v0.22 sur les fichiers
   v0.19 **réels** depuis un clone complet.
2. Recouper les meilleurs ordres de banques avec un **oracle RV32E officiel
   indépendant** (d'abord 0x14000, puis 0x12000).
3. N'ajouter 8192 octets au guest que lorsque les 32 plans du bloc ont été
   démontrés et le SHA256 de l'image enregistré.
4. Réexécuter v0.20 sur RAM prouvée, rechercher le prochain accès inconnu ;
   vérifier les tracés contre le RTL zero-riscy et l'OSSC matériel.

**Statut :** `FW112_BOOTED=false`, `NOT_QUALIFIED`,
`flash_permission=false`, `RAM_14000_UNRESOLVED`.