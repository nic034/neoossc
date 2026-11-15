# Banc v0.20 — contrôleur EPCQ2 et replay CPU partiel

15 novembre 2026. Base : `nic034/neoossc@3b81f18037d386a28d5a8a8a188a340f127b1bc1`.
Cible matérielle déclarée : OSSC Bitfunx PCB 1.8, firmware stock 1.12-aud.

## Preuve de la correspondance

Le [source officiel épinglé](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller_bsp/drivers/inc/altera_epcq_controller2_regs.h)
décrit `RDID_REG = 0x8` et `RDID_EPCQ16 = 0x15`. Le
[`system.h` officiel](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller_bsp/system.h)
déclare `EPCQ_CONTROLLER2_0_AVL_CSR_BASE = 0x20100`,
`IS_EPCS = 0` et une fenêtre flash de 2 Mio à `0x800000`.
Les sources 1.22 récentes du dépôt utilisent un contrôleur **différent**
(Intel Generic Serial Flash). Aucun registre 1.22 n'est extrapolé à 1.12.

Attention : un JIC étiqueté EPCS16 et un BSP prévoyant EPCQ16 ne prouvent
**pas** la référence physique de la puce installée chez Nicolas.

## Modifications livrées sur GitHub

- `tools/neoossc_riscv_bench.pyw` : intégration du modèle
  `Ossc112EpcqController2`, RDID `0x20108`, accès en octets/demi-mots,
  XIP en lecture seule depuis JIC contrôlé.
- Les accès CSR non attestés, tous les write/erase et les fetch XIP
  restent **bloquants** ; ni comportement matériel ni présence JIC ne
  sont devinés.
- `JIC FLASH (LECTURE)` dans la GUI : exige un ELF/HEX CPU déjà chargé ;
  montage sans modification du fichier ni de la RAM CPU.
- `tests/riscv_epcq/test_partial_boot.py` : charge uniquement les
  trois plages connues de v0.19, avec SHA256 épinglés ; reprend le reset
  RV32E à `0x10080` et exige de dépasser le premier blocage RDID.
- `.github/workflows/host-validation.yml` : regression CPU/RAM ajoutée
  sur Linux et Windows, aux côtés des autotests existants.

## Validation reproductible

```sh
python tools/neoossc_riscv_bench.pyw --self-test
python tests/riscv_epcq/test_partial_boot.py
python tests/riscv_startup/run_tests.py
```

Le premier lot EPCQ, préparé hors dépôt, a fait passer **8/8 tests
autonomes** du modèle et du patch sur une maquette. Ces tests **ne
valident pas encore** le replay intégré, la GUI native Windows,
le boot complet, le contrôle RTL de l'ISA ou le PCB physique.

**CI distante observée : BLOQUÉE AVANT LES TESTS.** Le run
[43738142546](https://github.com/nic034/neoossc/actions/runs/43738142546)
s'est terminé en échec, mais les quatre jobs ont `steps=[]`, les jobs
Linux/Windows en échec n'ont pas de runner assigné (`runner_id=0`) et
leurs journaux ne sont pas disponibles. Le run précédent
[43734305464](https://github.com/nic034/neoossc/actions/runs/43734305464)
présente le même symptôme. Il faut examiner la configuration/quotas
GitHub Actions du dépôt ; aucune erreur du code v0.20 n'est démontrée
par ces échecs pré-exécution, mais **aucun test intégré n'est confirmé**.
Le replay CI reste non exécuté et son prochain PC demeure inconnu.
La base v0.19, avant EPCQ2, a atteint **1903 instructions à PC 0x103EE**
puis s'est arrêtée sur `0x20108` (lecture RDID).

## Limites et suite

Le modèle RDID fournit **l'identifiant prévu par le design**, pas un
retour d'une puce physique. L'image XIP dépend du seul contrôle
d'intégrité JIC et peut ne pas correspondre au contenu installé.
La fenêtre `0x12000..0x15FFF` est inconnue ; le dernier 1 Kio
RAM n'est pas certifié. Toute lecture de mémoire inconnue reste bloquante.

Prochaine étape : lire le premier blocage **après** RDID, compléter les
deux blocs M9K manquants, confronter les traces au RTL zero-riscy
et aux pilotes officiels.

**`firmware_1_12_booted=false` • `full_fpga_hdmi=false` •
`NOT_QUALIFIED` • `flash_permission=false`**.
