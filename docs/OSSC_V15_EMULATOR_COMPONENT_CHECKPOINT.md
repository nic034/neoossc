# NeoOSSC — checkpoint émulation RV32E et inventaire des puces (2026-11-15)

## Profils strictement séparés

- **Matériel cible** : OSSC Classic PCB 1.8, variante Bitfunx à confirmer composant par composant.
- **Firmware cible** : OSSC 1.12-aud, code source de référence `marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536`.
- **CPU du firmware 1.12** : `pulpino_0`, `USE_ZERO_RISCY=true`, `ZERO_RV32E=true`, `ZERO_RV32M=true` d'après `sys.qsys` officiel ; **pas Nios II** pour cette version.
- FPGA de référence du schéma OSSC 1.8 : Cyclone IV E `EP4CE15E22` (voir `ossc.qsf` officiel et `marqs85/ossc_pcb` branche `v1.8`). Vérifier par lecture du composant sur la Bitfunx.

## Checkpoint code

- Banc Python **monofichier** : `tools/neoossc_riscv_bench.pyw`, dérivé de la v0.15 de laboratoire, sans dépendance Python tierce.
- Commandes de vérification : `python tools/neoossc_riscv_bench.pyw --self-test` et `xvfb-run -a python tools/neoossc_riscv_bench.pyw --smoke-gui`.
- Vérifiés localement sur Linux avec Python 3.13 : **30 tests PASS**, puis `GUI_SMOKE_PASS`. Pas encore de validation Windows native.
- Fonctionnalités expérimentales : exécution d'ELF RV32E+M, RAM FPGA, démonstration RISC-V synthétique pilotant l'OSD, lecture clavier via PIO, aperçu RGBS Neo Geo AES, timer Avalon, JTAG UART et contrôleurs I²C OpenCores.
- Les périphériques I²C non encore représentés restent **NACK** : ne pas les considérer émulés.

## Inventaire confirmé par le schéma officiel PCB v1.8 et les pilotes OSSC

| Circuit | Bus / adresse 7 bits | Sources exploitables | État v0.15 |
| --- | --- | --- | --- |
| TI TVP7002 (ADC RGB) | I²C0, `0x5c` | `software/sys_controller/tvp7002/tvp7002.c`, `tvp7002_regs.h` ; pilote Linux V4L2 | **Non émulé** : NACK ; frontal RGBS synthétique indépendant |
| TI THS7353 (sélecteur et filtre analogique) | I²C0, `0x2c` | `software/sys_controller/ths7353/ths7353.c`, `ths7353.h` | **Non émulé** : NACK |
| TI PCM1862 (ADC audio) | I²C0, `0x4a` | `software/sys_controller/pcm1862/pcm1862.c`, `pcm1862_regs.h` | **Non émulé** : NACK |
| ITE IT6613 (transmetteur HDMI) | I²C0, `0x4c` | `software/sys_controller/it6613/it6613.c`, `it6613_drv.c` | **Non émulé** : NACK ; aucune trame TMDS |
| Cyclone IV E | FPGA, bus Avalon | `sys.qsys`, `rtl/tvp7002_frontend.v`, `rtl/scanconverter.v`, `ip/osd_generator/osd_generator_top.sv` | **Partiel** : CPU + registres et aperçu, pas simulation fidèle FPGA complète |
| EEPROM / flash EPCQ et SD | Avalon/flash et contrôleur SPI | `software/sys_controller/memory/`, BSP Altera, `scripts/rv-reprogram.tcl` | **Non qualifiés** |
| Afficheur LCD 16×2 | échanges SPI via OpenCores | `software/sys_controller/spi_charlcd/lcd.c` | **Non relié au véritable pilote invité** |

Remarque : les composants et adresses sont prouvés pour le **design OSSC v1.8 de référence** et le logiciel v1.12 ; les écarts éventuels sur la fabrication Bitfunx devront être contrôlés physiquement.

## Recherche d'implémentations réutilisables

- Code CPU Python : `https://github.com/ccattuto/riscv-python` (GPLv3, RV32IMAC ; **ne pas utiliser comme RV32E sans adaptation explicite**).
- Code émulation de référence à confronter : `https://github.com/sysprog21/rv32emu` (MIT, moteur C, comprend RV32E), Verilator pour le RTL FPGA ; l'émulation cycle par cycle du FPGA et des PLL reste à construire.
- Pour TVP7002/THS7353/PCM1862/IT6613, les recherches GitHub n'ont **pas révélé de simulateur complet vérifié** réutilisable directement ; les sources OSSC sont surtout des **pilotes**, pas des émulateurs.
- N'ajouter des acquittements I²C et des registres d'identité qu'avec tests ciblés de protocole, reset, sélection de page/banque, lecture/écriture et absence d'effets indus. Vérifier ensuite avec les séquences d'initialisation réelles du firmware.

## Blocages P0/P1

1. Le fichier `ossc_1.12-aud.bin` est un **conteneur de mise à jour FPGA** : il ne correspond pas à un ELF CPU directement exécutable. L'image RV32E exacte embarquée dans la configuration mémoire FPGA reste à extraire ou reconstruire de façon vérifiable.
2. Le lancement de l'application originale, ses menus et son LCD via *le vrai code invité* ne sont pas encore validés.
3. Le TVP7002 analogique, les PLL, la logique scanconverter complète, l'IT6613/EDID/HPD et la sortie HDMI ne sont pas co-simulés et comparés à un banc matériel.
4. La carte Bitfunx OSSC 1.8, firmware stock 1.12, n'a pas passé de qualification HIL. **`NOT_QUALIFIED`; `flash_permission=false`.**

## Commandes / méthode

Le voyant vert du banc signifie que l'application virtuelle est allumée, **pas** que l'image FPGA officielle boote ni qu'une mise à jour est sûre.

Références : `https://github.com/marqs85/ossc_pcb/tree/v1.8`, `https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536`.

Prochain lot : modèle I²C transactionnel testable des quatre circuits, LCD SPI, tests de démarrage RV32E réels puis qualification vidéo.

