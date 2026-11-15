# NeoOSSC v0.25 — identification de `main()` et recherche M9K alignée

**Cible** : OSSC Bitfunx Classic PCB 1.8, image officielle 1.12-aud ; le firmware installé physiquement reste inconnu. **Statut : NON QUALIFIÉ, aucune écriture flash.**

## Preuves binaires et correspondance aux sources 1.12

La RAM extraite `validation/m9k_v19/candidate_000.bin` (8192 octets, SHA256 `98f2e737742e46831fd9db5254612a984b49a9e8b447ce18376c334b5b770005`) contient :

| PC | Opcode | Désassemblage | Destination |
|---|---|---|---|
| `0x10080` | `0x0100006f` | `jal x0, +0x10` | `0x10090` — handler reset |
| `0x100D6` | `0x004000ef` | `jal x1, +0x4` | `0x100DA` — `alt_main` |
| `0x100FA` | `0x06d0406f` | `jal x0, +0x486C` | **`0x14966`** — saut de fin de `alt_main` |

Les sources officielles épinglées à [OSSC v1.12 `429b0f7`](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536) montrent :

- [`crt0.boot_E.S`](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller/crt0.boot_E.S) : initialisation des registres, de la pile, de la BSS, puis appel de `alt_main`.
- [`alt_main.c`](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller_bsp/HAL/src/alt_main.c) : initialisation HAL et appel à `main(alt_argc,alt_argv,alt_envp)`.
- [`av_controller.c`](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller/ossc/av_controller.c) : `int main()` démarre le timestamp logiciel (`alt_timestamp_start()`), puis `init_hw()` et la boucle de gestion.

Ces preuves identifient **avec une forte confiance** `0x14966` comme point d'entrée du `main()` de ce *binaire extrait*. Elles ne prouvent ni que le CPU a atteint cette adresse dans une exécution complète de la carte, ni le contenu du bloc manquant.

## Correction de phase de recherche

`0x14966 - 0x14000 = 0x966`, soit **601 mots entiers + 2 octets**. Le tout premier demi-mot de `main()` se situe **dans les 16 bits hauts** du mot M9K n° 601.

- **Ancienne priorité v0.22** : recherche structurée principalement sur les octets `group0(row), group1(row)` (demi-mot bas de chaque mot).
- **Recherche v0.25** : examine `group2(row), group3(row)` en premier, puis `group0(row+1), group1(row+1)`. Une instruction RV32E de 32 bits à `0x14966` traverse ainsi deux mots physiques.
- La v0.25 classe les hypothèses via le décodage *linéaire* RV32EMC à partir de l'adresse exacte. Aucune décision de contrôle de flux n'est suivie durant ce classement ; il s'agit d'une **heuristique** et non d'une désassemblage certifié.
- La recherche est en faisceau limité, pas exhaustive. **Un candidat absent du classement n'est pas réfuté.** Tous les résultats ont `verified=false`, `reconstructed_main=false`, `firmware_booted=false` et `flash_permission=false`.

## Lancer l'analyse sur les fichiers réels du clone

```sh
python research/ep4ce15_m9k/main_entry_oracle.py --repo . --output validation/m9k_v25/main_entry_hypotheses.json
```

Pour reclasser les hypothèses déjà produites par v0.22, sans la nouvelle phase de génération :

```sh
python research/ep4ce15_m9k/main_entry_oracle.py --repo . --hypotheses validation/m9k_v22/hypotheses.json --output validation/m9k_v25/main_entry_v22_comparison.json
```

L'outil exige tous les octets de la configuration FPGA v0.19, leur mapping et polarité calibrés (SHA256), plus les trois blocs physiques connus. Il refuse le contenu inconnu, les réutilisations de banques, les mappings contradictoires et l'écrasement d'un rapport existant. Il ne génère **aucun `.bin`**.

## Vérification et limites

- 15 tests v0.25 : appel `jal`/reset, demi-mot haut et passage de frontière à 32 bits, rang candidat sur banque synthétique, refus d'une preuve absente.
- 21 tests de base v0.21/v0.22 rejoués en parallèle (6 + 15) : **36 tests réussis localement**, sur des données de test contrôlées.
- Validation croisée des trois opcodes faite directement sur la copie binaire GitHub de `candidate_000.bin` (8192 octets).
- **Non fait** : lancer le nouveau solveur sur la région compressée M9K authentique dans cet environnement. Le code et les tests sont prêts à rejouer sur un clone local disposant de ces octets. Aucun bloc exécutable inédit n'est certifié.
- Les essais du banc monofichier v0.24 complet sur Windows restent à effectuer ; les runners GitHub Actions du dépôt échouent avant les étapes.

## Prochain travail

1. Exécuter le nouveau classement sur les fichiers v0.19 du clone ; capturer le rapport, les banques candidates et les temps de recherche.
2. Produire un **oracle indépendant du début de `main()`**, en reconstruisant les instructions depuis les sources exactes 1.12 (compilateur, ABI RV32E, flags `-Os` et provenance du linker clairement enregistrés).
3. Associer un bloc M9K candidat à l'oracle et résoudre **l'ensemble des 32 plans de bits**, avec contrôles de collision et empreinte de chaque bloc.
4. Seulement alors, charger le programme dans l'émulateur et vérifier la progression au-delà de `0x14966`, puis reproduire l'initialisation des puces et l'OSD réel.

**État :** `FW112_BOOTED=false` · `FPGA/ADC/HDMI_COMPLETE=false` · `NOT_QUALIFIED` · `flash_permission=false`.
