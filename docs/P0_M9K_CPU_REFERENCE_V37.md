# P0 — OSSC stock 1.12 : provenance CPU et reconstruction M9K (v0.37)

Date : 18 novembre 2026. Cible : OSSC Classic Bitfunx PCB 1.8
/ FPGA EP4CE15E22C8 / firmware 1.12-aud. **Aucune donnée CPU inventée.**

## Sources GitHub vérifiées

- Source officielle épinglée : [marqs85/ossc v1.12 (429b0f7)](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536).
- Son [Makefile](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller/Makefile) nomme l'ELF `sys_controller.elf`, utilise `-Os`, `-flto`, `-fshort-enums` et `make generate_hex`.
- Le build précis produit : `riscv64-unknown-elf-objcopy --change-addresses -0x10000 -O binary --gap-fill 0` puis le **générateur C réel** `tools/bin2hex 4`.
- Le générateur [`tools/bin2hex.c` officiel](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/tools/bin2hex.c) est présent **sans modification** sous `tools/bin2hex.c` dans NeoOSSC. **Git blob SHA identique : `6cee25ec2c1389027ea3be297f817bafb5e4ffa4`.**
- La référence JIC/RBF d'origine est [`ossc_1.12-aud.jic`](https://www.infocult.com/m/ossc/fw/v1-series/). La v0.18 a déjà vérifié l'intégrité et les trames CRC 501330 octets, et v0.19 les cellules physiques EP4CE15 ; JIC = configuration FPGA, **pas** un ELF.
- Aucun `sys_controller.elf` ou `sys_onchip_memory2_0.hex` compilé **de ce build 1.12** n'a été identifié dans l'arborescence du commit officiel ni dans les releases GitHub consultées. La recherche GitHub globale `filename:sys_onchip_memory2_0.hex` renvoie plusieurs fichiers d'autres conceptions (notamment Nios II / CPS2), **non substituables** au 1.12.
- Le projet GitHub [14sea/Cyclone_CRAM_Mapper](https://github.com/14sea/Cyclone_CRAM_Mapper) reste centré EP4CE6 et indique que ses formules ne sont pas validées sur **EP4CE15**. Il ne peut pas authentifier l'ordre logique des 32 banques encore disponibles de notre bitstream. Les 56 banques physiques de notre projet sont, elles, **déjà** calibrées contre 16 contrôles indépendants.

## Découverte décisive de format : Intel HEX *adressé par mot*

Le `tools/bin2hex.c` officiel n'émet **pas** l'Intel HEX classique
adressé par octet. Chaque ligne `:04AAAA00XXXXXXXXCC` :

1. utilise **AAAA = index de mot de 32 bits** depuis l'adresse RAM `0x10000` ;
2. place les **quatre octets dans l'ordre inverse** de leur ordre original en mémoire RV32 little-endian ;
3. ajoute une somme de contrôle Intel HEX standard puis EOF `:00000001FF`.

Ainsi, pour le saut authentifié `0x0100006f` à PC `0x10080`, le convertisseur officiel produit `:040020000100006F6C`. Un parseur Intel HEX ordinaire échouerait sur l'adressage et reconstruirait un programme erroné.

**Code concret ajouté** : `research/ep4ce15_m9k/independent_elf_oracle.py` accepte désormais `--hex` en plus de `--elf` ; checksum/ordre/adressage sont contrôlés. Les octets candidats sont confrontés aux trois blocs M9K stockés et un **minimum de deux ancrages indépendants** doit correspondre. Puis seulement l'outil génère les masques destinés au solveur `dual_oracle.py`. Une source proche, partielle, corrompue ou mal formée est rejetée.

## Mesures et tests

Une expérience indépendante a **réellement compilé le C officiel** sous Linux
avec GCC sur des octets **synthétiques**, et vérifié :

- Entrée de 40960 octets, **10240 lignes** Intel HEX de 4 octets.
- Vecteur `0x10080` : chaîne exacte `:040020000100006F6C`.
- Checksum de chaque ligne, séquence d'adresses, reconstitution des 40960 octets à l'identique.
- SHA256 entrée synthétique : `a865520d5a45f5bb65fde6ac7d79505d45cf83c0757397a042b02952c87b3c4f`.
- SHA256 HEX synthétique : `9d909f2fa481c9bf8d35b80045e194e8cd9444f0c0ed10defa4c1a9276e1e953`.

Ces données **ne sont pas** le firmware 1.12 ; le test valide uniquement le format du convertisseur officiel. Des tests unitaires du parseur ont été ajoutés (adresses en mots, endianness, checksum, ordres, corruption, contrôles M9K). Un second test compile directement le C officiel depuis le dépôt lors de l'exécution des suites. Ces tests de dépôt ne sont **pas encore exécutés dans GitHub Actions** : depuis les commits récents, les jobs tombent avant attribution de runner (`runner_id=0`, aucune étape lancée).

## Commande du pipeline, lorsqu'un build 1.12 exact existe

```sh
python research/ep4ce15_m9k/independent_elf_oracle.py \
  --repo . \
  --hex /chemin/construction_independante/sys_onchip_memory2_0.hex \
  --outdir validation/m9k_v37/oracle_source

python research/ep4ce15_m9k/dual_oracle.py --repo . \
  --oracle-12000 validation/m9k_v37/oracle_source/oracle_12000.bin \
  --mask-12000 validation/m9k_v37/oracle_source/oracle_12000.mask.bin \
  --oracle-14000 validation/m9k_v37/oracle_source/oracle_14000.bin \
  --mask-14000 validation/m9k_v37/oracle_source/oracle_14000.mask.bin \
  --output validation/m9k_v37/dual_evidence.json
```

Le `--hex` n'accepte qu'une source externe à nos candidats M9K, idéalement
une construction reproductible du tag officiel `429b0f7` avec empreinte
de l'ELF, chaîne de compilation identifiée, options et dépendances. Une
simple recomposition du candidat M9K en HEX serait un oracle **circulaire**,
donc non recevable.

## P0 — état exact après cette intervention

| Condition de validation | Résultat |
|---|---|
| Recherche code source et outils GitHub | **Fait** : source officielle, générateur C et outils M9K existants réutilisés |
| Outil pour un HEX 1.12 indépendant exact | **Implémenté** : décodeur contrôlé, masques et contrôle des ancrages |
| Correspondance de deux blocs compilés authentiques | **Non testée** : aucun HEX/ELF stock 1.12 retrouvé |
| 32 plans de bits 0x14000 et 32 plans 0x12000 | **Non résolus** |
| Exécution au-delà de PC `0x14966` | **Non obtenue** |
| Menus stock 1.12 authentiques | **Non démarrés** |
| Flash sur carte Bitfunx 1.8 | **INTERDIT** : `flash_permission=false` |

**P0 reste bloqué pour une raison vérifiable : absence d'oracle CPU indépendant exact (ELF/HEX), et ordre logique des 16 banques nécessaires non prouvé.** Un nouveau JIC ne résoudrait pas seul le problème. Ne pas présenter les autres banques M9K restantes comme un binaire exécutable avant une preuve physique indépendante.

Prochain déverrouillage réel : obtenir une sortie de compilation officielle
`sys_onchip_memory2_0.hex` dont la correspondance aux blocs v0.19
est démontrée ; sinon faire progresser le décodage **routing/logical memory
assignment** EP4CE15 à partir des outils FPGA existants, sans supposer
que les placements de la sonde Quartus sont ceux de l'OSSC stock.
