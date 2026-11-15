# Banc RISC-V 0.16.1 — intégration locale I²C/LCD

15 novembre 2026. Base GitHub : `8d40148f6319cb490114c55f3f6446e4a9ced48f`.
Modifications préparées, sans commit ni push (règle AGENTS.md).

## Périmètre

Le monofichier `tools/neoossc_riscv_bench.pyw` reprend le checkpoint
`NeoOSSC_BANC_RISCV_I2C_PUCES_LCD_v16_MONOFICHIER.pyw` et ses modèles
de registres TVP7002, THS7353, PCM1862, IT6613, ainsi que le sous-ensemble LCD.
Le modèle est transactionnel, synchrone et non électrique.

## Corrections vérifiées

1. En v0.16, une commande SPI RX appelait le callback LCD avec le TXR périmé.
   Elle bloque désormais avant toute écriture LCD ou mutation du statut.
   Le test LCD v0.16 envoyait `0x3c` (RD et WR simultanés) ; il utilise maintenant
   `0x1c`, valeur de `SPI_write()` dans le HAL officiel.
2. Une écriture SPI vers SD sans modèle pouvait être signalée terminée.
   Elle bloque désormais sans ajouter de transaction réussie.
3. Les octets I²C sont contrôlés selon le sens sélectionné dans l'adresse.
   Une lecture dans une session write, ou l'inverse, bloque avant l'accès au slave.
   Les combinaisons RD+WR et START+RD seules ne sont pas prises en charge.
4. Un repeated START conserve le pointeur PCM1862 et le STOP libère la session.
   Test de la séquence exacte du wrapper `pcm1862_readreg()` ; ce test n'exécute
   pas le binaire compilé du pilote.
5. Les lignes OSD ne sont plus copiées vers l'affichage LCD invité vide.
   Des écritures SPI LCD invitées sont nécessaires pour y produire du texte.
6. Rapport CPU : profils matériel/firmware, ISA cible et niveau de preuve ;
   `model_ticks` compte les instructions retirées, `hardware_cycles=null`.
   Ces compteurs ne mesurent pas la vitesse d'un zero-riscy réel.

## Validation locale

| Vérification | Résultat |
|---|---|
| Source GitHub v0.15 | 30/30 PASS |
| Checkpoint v0.16 avant corrections | 37/37 PASS |
| Source finale v0.16.1 | 44/44 PASS |
| Compilation Python (`py_compile`) | PASS |
| GUI `--smoke-gui` | BLOCKED : aucun DISPLAY/serveur X |
| Windows / double-clic | NOT_RUN |
| CI distante | NOT_VERIFIED |

Journaux et SHA-256 : `validation/riscv_v16/`. La suite s'exécute avec
`python tools/neoossc_riscv_bench.pyw --self-test`.
Le workflow proposé ajoute un job `windows-latest` pour ces tests ; ce job ne
qualifie pas un lancement par double-clic ni le rendu de l'interface.

## Références vérifiées

Sources officielles épinglées à
`marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536` :

- `ip/i2c_opencores/HAL/src/i2c_opencores.c` : commandes STA/WR/RD/STOP,
  dernier octet NACK et distinction SPI_read/SPI_write.
- `software/sys_controller/pcm1862/pcm1862.c` : repeated-start, ID attendu
  registre 0x05 = 0x86 et polling DSP2.
- `software/sys_controller/it6613/it6613.c` : sélection de banque et accès registres.
- `software/sys_controller/spi_charlcd/lcd.c` : sélection PIO, RS, séquence
  d'initialisation et écriture des deux lignes par SPI.

Les autres valeurs héritées du checkpoint ne sont pas nouvellement certifiées
par cette revue. La réponse immédiate DSP2 reste une approximation de handshake,
sans DSP audio ni temporisation réelle. Reset des puces, contention, horodatage
cycle par cycle, DDRAM/commandes LCD complètes et effets analogiques restent à faire.

## État du démarrage

`MODEL_ONLY`, `NOT_QUALIFIED`, `flash_permission=false`.
Aucun firmware officiel 1.12 démarré, aucune image SRAM extraite du bitstream,
aucune nouvelle exécution RTL vidéo et aucune qualification matérielle.
Le lot P1/B de la feuille de route reste bloquant. Les CSR/IRQ/traps et la
variante ISA exacte ne sont pas validés par ces tests de périphériques.
