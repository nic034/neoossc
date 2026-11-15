# PLAN D'ACTION — Banc d'émulation OSSC Classic PCB 1.8 / firmware 1.12-aud

**Mis à jour le 15 novembre 2026.** Référence active du projet : `nic034/neoossc`, branche `main`.  
**Priorité : faire démarrer le VRAI firmware, puis qualifier les périphériques et la chaîne vidéo.** Le portage des effets VIDEOREF reste secondaire.

> **Progression M9K du 15 novembre — checkpoint v0.19 :** la cartographie des
> **56 M9K EP4CE15** en mode SP 4×2048 est mesurée et vérifiée : 458752 bits,
> aucun manquant/ambigu, 16 motifs aléatoires indépendants. Trois blocs CPU de
> 8 Kio sont reconstruits partiellement et recoupés (0x10000, 0x16000, 0x18000).
> Deux blocs de code et le dernier segment RAM restent non certifiés. Le guest
> atteint 1903 instructions puis bloque sur flash_control 0x20108 à PC 0x103ee.
> **Pas de boot complet**. Voir [les preuves et la suite](BANC_V19_M9K_CHECKPOINT.md).

> **Correction fondamentale** : le **PCB 1.8** est une révision matérielle ; **1.12-aud** est une version logicielle. Le SoC du firmware officiel 1.12 utilise un **PULPino zero-riscy, RV32E+M**, instancié dans le FPGA Cyclone IV E. Le moteur Nios II historique est conservé pour la recherche, mais **ne doit plus servir de référence de boot de ce firmware**. [Preuves CPU](OSSC112_CPU_ARCHITECTURE_CORRECTION.md). [Historique de l'ancienne feuille de route](ROADMAP_BANC_OSSC_18_FW112_HISTORIQUE_NIOS2.md).

## 1. Photographie de l'état vérifié

| Couche | État | Preuve / réserve |
|---|---|---|
| Monofichier Windows/Tkinter | **v0.18.0 locale**, pas qualifié Windows | Inspection JIC en lecture seule, ELF32 et HEX mémoire avec manifeste ; double-clic Windows et nouveaux chemins GUI non vérifiés |
| Moteur RV32EMC et images CPU | **Expérimental** | 64 autotests locaux ; sonde compilée avec startup officiel rejouée deux fois identiquement ; pas d'oracle ISA exhaustif |
| Bus Avalon, OSD, PIO, timer, JTAG UART, I²C | **Sous-ensemble simulé** | Programmation d'OSD par ELF synthétique ; aucune preuve de boot officiel |
| TVP7002, THS7353, PCM1862, IT6613, LCD SPI | **Intégrés localement**, non committés | Corrections v0.16.1 conservées ; LCD écrit par la sonde CPU. Modèles de registres, **pas** de simulation analogique/HDMI |
| Reconstruction application complète 1.12-aud | **BLOCKED : RAM +556 octets** | GCC 12.2/Picolibc 1.8, options applicatives d'origine, mémoire et pile inchangées. Pas d'ELF complet livré |
| Startup officiel seul + sonde alt_main | **LOCAL_PASS, SYNTHETIC** | 154 instructions jusqu'à la fin de sonde ; reset 0x10080, pile 0x1a400, BSS effacé, LCD `STARTUP FIXTURE`. Ce n'est pas le programme OSSC complet |
| JIC fourni EP4CE15/EPCS16 | **Intégrité et zone flash vérifiées** | CRC e22b ; flash 2 Mio à l'offset fichier 0x9e ; seulement 3 octets différents de la charge officielle comparée |
| Région de configuration décompressée | **CRC vérifiés, RAM CPU partiellement reconstruite** | 1966 trames × 255 octets ; carte physique SP 4×2048 mesurée sur les 56 M9K. Restent l'assemblage des deux blocs de code manquants et la certification de l'image complète |
| Firmware authentique `ossc_1.12-aud.bin` | **Conteneur inspecté, CPU non démarré** | 322817 octets ; SHA-256 `c469d3f519b76eea2c6ca994087891a0e5bff22e99be5f1e20642f88bdf8f481` ; vérifier à chaque acquisition |
| RTL FPGA original | **Frontend partiellement exécuté** | Verilator sur 3 scénarios et 645120 cycles de pixels dans le banc antérieur ; pas de scanconverter/HDMI en cosimulation |
| HIL sur Bitfunx OSSC PCB 1.8 | **Non effectué** | `NOT_QUALIFIED` ; `flash_permission=false` |

**Le voyant vert signifie « banc allumé », pas « firmware authentique démarré ».** Aucune réussite d'autotest ou de simulation seule ne permet d'affirmer une fidélité de 100 % ni l'absence de risque de flashage.

### Lot préparé v0.16.1 — 15 novembre 2026 (non committé)

Base GitHub lue : `8d40148f6319cb490114c55f3f6446e4a9ced48f`.
Le monofichier principal intègre localement le checkpoint v0.16 I²C/LCD.
Revalidation : **30/30** tests base v0.15, **37/37** checkpoint v0.16,
**44/44** version corrigée v0.16.1. Le rapport
[`BANC_V16_1_VALIDATION.md`](BANC_V16_1_VALIDATION.md) détaille les corrections,
les preuves et les limites ; journaux et empreinte dans `validation/riscv_v16/`.

- Lecture SPI : blocage explicite, plus d'écriture LCD à partir du TXR périmé.
- SPI SD absent : blocage explicite, plus de transfert présenté comme terminé.
- Sens lecture/écriture I²C vérifié ; commandes ambiguës bloquées.
- Séquence repeated-start du pilote PCM1862 testée ; LCD distinct de l'OSD.
- Identification board/firmware/ISA dans le rapport ; ticks distincts des cycles matériels.
- Job Windows de régression proposé dans le workflow ; **pas encore exécuté**.

P0/A reste **partiel** : pas de commit, CI distante non vérifiée, test GUI bloqué
par l'absence de serveur d'affichage et double-clic Windows non vérifié.
P1/B reste **bloquant** : aucune image programme officielle extraite/recompilée.
L'audit mémoire est désormais réalisé localement dans le lot v0.17 ci-dessous ;
l'acquisition d'une image CPU complète reste bloquante.

### Lot préparé v0.17.0 — audit mémoire et startup (non committé)

- Build officiel confirmé `-march=rv32emc -mabi=ilp32e` ; startup et offsets
  recoupés avec les sous-modules RTL épinglés.
- Chemin ELF -> binaire relocalisé -> HEX de mots audité. Le HEX généré n'est
  pas suivi dans le dépôt officiel ; `mem_init.mk` conserve des recettes Nios
  historiques et ne doit pas déterminer l'architecture.
- Importeur `OSSC_WORD_IHEX32` et manifeste : empreinte, bornes RAM, ISA/ABI,
  reset et source contrôlés avant remplacement de l'état CPU. Une déclaration
  d'extraction authentique est refusée tant qu'elle n'est pas vérifiable.
- **54/54** autotests et **2 relectures identiques** de la sonde compilée,
  comparée au binaire grâce au convertisseur `bin2hex.c` officiel.
- La reconstruction complète avec audio échoue de manière reproductible à
  **+556 octets** ; essais d'options additionnelles à +196/+164 octets, toujours
  bloqués. Ni extension de RAM, ni réduction de pile, ni suppression d'audio.

Preuves et limites : [BANC_V17_CPU_MEMORY.md](BANC_V17_CPU_MEMORY.md),
`validation/riscv_p1/`. GUI et CI distante non exécutées pour ce lot.

**Actions de la voie reconstruction ELF** (la voie JIC v0.18 ci-dessous est désormais également ouverte) :

1. Reconstituer une toolchain/libc compatible et suffisamment compacte : tester
   une Picolibc compilée pour RV32EMC au lieu du repli multilib RV32EM observé,
   puis comparer taille, désassemblage et empreintes à configuration audio fixe.
2. Produire l'ELF/HEX complet dans les 41984 octets avec les 1200 octets de pile
   réservés ; classer l'image `REBUILT_UNVERIFIED` et documenter chaque écart.
3. Rejouer depuis 0x10080 jusqu'au premier blocage réel et implémenter uniquement
   les périphériques/instructions fondés sur les sources/RTL correspondants.
4. Conserver la voie d'extraction RBF ouverte ; aucune correspondance à la
   release officielle ne sera affirmée sur la seule base d'une reconstruction.
5. Vérifier GUI Windows et CI sur la révision publiée ; seuls les essais locaux
   décrits ici sont acquis. Les cases de qualification restent ouvertes.

### Lot préparé v0.18.0 — JIC et décompression partielle (non committé)

Le JIC fourni par Nicolas est analysé sans modification. La référence officielle
1.12-aud a été reacquise avec le SHA256 épinglé et les deux CRC conformes.
La comparaison prouve 322302/322305 octets identiques ; les écarts sont 0x29,
0x49 et 0x4a de la charge. Aucune signification de ces écarts n'est supposée.

Le décodeur expérimental sparse-nibble suivi d'une recherche CRC trouve une
région de 1966 trames de 255 octets. Deux départs de décodage sur les deux
entrées donnent la même région SHA256
`94270639adb8715d4a89f2df362947020ac6943b7cd0725c0a6bd592b7522d25`.
Ce sont des données de configuration vérifiées, **pas une image CPU ni un RBF
non compressé complet**. Pas de cartographie des bits M9K vers la RAM logique.

Preuves, outil reproductible et sources GitHub/internet :
[BANC_V18_JIC_EXTRACTION.md](BANC_V18_JIC_EXTRACTION.md),
`tools/analyze_ossc_jic.py`, `validation/jic_v18/`.
**64/64** autotests, sonde startup conservée, GUI/Windows/CI non vérifiés.

**Prochain lot de la voie JIC :**

**Mise à jour v0.19 :** les points 1 et une partie de 2 ci-dessous sont réalisés
sur sondes Quartus locales. Sites : X13/X25, Y1..Y28. Les trois plages prouvées
et leurs limites sont détaillées dans `BANC_V19_M9K_CHECKPOINT.md`. Reprendre
par les blocs 0x12000..0x15fff et le premier accès EPCQ bloquant ; ne pas refaire
la recherche de géométrie déjà mesurée.

1. Établir les coordonnées et le mode des M9K EP4CE15. Chercher rapports
   de placement/netlists/SOF correspondant à 1.12 ou produire des probes Quartus
   épinglés ; conserver les échecs et oracles. Les tables EP4CE6/10 ne sont pas
   transposables telles quelles.
2. Extraire et ordonner les bits de RAM, puis valider les vecteurs 0x10000/0x10080
   et le startup contre les sources et un désassembleur indépendant.
3. Construire un manifeste CPU uniquement après cette validation, puis tester
   l'exécution invitée et ses premiers blocages. Ne pas injecter les trames
   physiques de configuration dans la RAM CPU.
4. Si cette voie bloque, poursuivre la voie reconstruction libc/ELF compacte
   décrite ci-dessus. Les origines restent distinctes, sans assimilation à une
   extraction officielle.

## 2. Lots ordonnés par dépendance

### P0 — Stabiliser la base et les vérifications [partiellement réalisé]

- [x] Enregistrer un checkpoint monofichier RV32E v0.15 sur `main` (`283cc77`) ; ancien banc Nios II préservé.
- [x] Ajouter l'autotest RV32E au workflow Linux `.github/workflows/host-validation.yml` ; son **exécution distante doit encore être vérifiée**.
- [ ] Intégrer le lot local v0.16 (I²C TVP7002/THS7353/PCM1862/IT6613 + LCD) dans le monofichier principal, après vérification des 37 tests **depuis la source committée**, contrôle des diffs et non-régression.
- [ ] Confirmer le double-clic Windows 10/11, sans ligne de commande ni modules Python obligatoires supplémentaires.
- [ ] Ajouter au journal une identification systématique `BOARD_PROFILE=OSSC_BITFUNX_PCB_1_8`, `FW_PROFILE=OSSC_FW_1_12_AUD`, `CPU=RV32EMC`, niveau de preuve, PC, cycles et erreurs bloquantes — profils et rapports locaux ajoutés, cycles réels toujours inconnus.

**Critère de sortie :** même révision exécutée dans la CI et sur Windows, tests verts et provenance de chaque artefact.

### P1 — Retrouver l'image CPU exacte du firmware 1.12 [BLOQUANT]

- [ ] Télécharger/archiver l'original depuis `http://www.infocult.com/m/ossc/fw/v1-series/` : **LOCAL_PASS v0.18**, 322817 octets, SHA256 épinglé, CRC en-tête/payload conformes ; journal et comparaison enregistrés. Publication/validation depuis révision publiée restantes.
- [ ] Examiner charge et métadonnées Quartus Cyclone IV : **partiel v0.18**, zone flash JIC extraite, compression confirmée dans le COF, région de configuration à CRC valides isolée ; cartographie des contenus RAM toujours manquante.
- [ ] Examiner les scripts du build officiel : **LOCAL_PASS v0.17**, revue de `Makefile`, `link.common.ld`, `crt0.boot_E.S`, `mem_init.mk`, `meminit.qip` et `scripts/rv-reprogram.tcl` ; HEX CPU généré absent du dépôt. Validation depuis révision publiée restante.
- [ ] **Voie A** : extraire du bitstream officiel une image mémoire RV32E vérifiable ; enregistrer offsets, transformations, checksums, désassemblage et correspondance du vecteur de reset `0x10080`.
- [ ] **Voie B si A impossible** : recompiler les **sources épinglées** `429b0f720178f98e96b7ab63ff79934ed6026536` avec chaîne d'outils figée, produire ELF + hex mémoire et énumérer **tous les écarts** par rapport au conteneur officiel. Ne pas qualifier cette image de « binaire extrait authentique ».
- [ ] Établir un manifeste `image_source / build_commit / toolchain / memory_sha256 / cpu_isa / reset_vector / provenance_level` : **LOCAL_PASS v0.17** pour la sonde et l'importeur ; manque l'image complète et sa validation depuis révision publiée.

**Critère de sortie :** image programme exécutable `0x10000..0x1a3ff` (RAM 41984 octets) et vecteur de reset `0x10080` documentés, fidélité par rapport à la release explicitement classée `EXTRACTED`, `REBUILT_UNVERIFIED` ou `BLOCKED`.

### P2 — Boot authentique du zero-riscy RV32E+M

- [ ] Vérifier la variante exacte de l'ISA, y compris RVC, CSR, MRET, WFI, exceptions, IRQ et éventuelles extensions PULP ; ne pas activer A/C par simple héritage d'un autre émulateur.
- [ ] Tester les **16 registres RV32E** et refuser instruction/opérande illégal `x16..x31`, y compris via instructions compressées et CSR ; appliquer les exigences d'alignement et la sémantique des traps.
- [ ] Comparer les instructions contre un oracle indépendant (tests ISA, QEMU/Spike ou RTL PULPino selon compatibilité documentée) ; relever PC/instruction/registre avant-après.
- [ ] Implémenter la séquence `reset -> .vectors -> reset_handler -> alt_main -> main()` avec horloge CPU nominale 27 MHz et ordonnanceur explicite.
- [ ] Produire **les vrais caractères LCD/OSD et menus depuis les accès MMIO du guest**, avec erreurs bloquantes sur périphériques absents ; interdire de substituer le contrôleur de menus hôte pour « réussir » un boot.

**Critère de sortie :** les écrans initiaux et un parcours clavier du firmware 1.12 sont produits par ses propres instructions, traces PC/IRQ/MMIO reproductibles et identiques sur deux runs à stimuli fixes.

### P3 — Périphériques PCB et modèles de circuits

- [ ] Finaliser et intégrer v0.16 : I²C OpenCores avec start/stop/repeated-start, ACK/NACK, reset, contention, registres et effets secondaires testés.
- [ ] TVP7002 (I²C0 `0x5c`), THS7353 (`0x2c`), PCM1862 (`0x4a`), IT6613 (`0x4c`) : rejouer les séquences d'initialisation **réelles du firmware**, valider les identifiants et valeurs de registres connus, laisser les inconnus explicitement non modélisés.
- [ ] Répliquer LCD 16×2 sur contrôleur SPI, télécommande via PIO/IR, maintien des touches/répétition, OSD 8×8, timer, PLL, IRQ, JTAG UART et horodatage déterministe.
- [ ] Ajouter EPCQ/flash virtuelle (effacement/programmation/temps et coupures), mémoire SD SPI et paramètres/profils ; ne jamais accéder à une flash physique.
- [ ] Comparer les références de puces du PCB officiel [`ossc_pcb@v1.8`](https://github.com/marqs85/ossc_pcb/tree/v1.8) et les composants **réellement montés** sur la Bitfunx.

**Critère de sortie :** startup réel sans périphériques fantômes, transactions I²C/MMIO horodatées, tests positifs et négatifs par puce. Classer chaque modèle `REGISTER_ONLY`, `TRANSACTION`, `TIMING` ou `ANALOG_MEASURED`.

### P4 — Véritable pipeline vidéo FPGA et co-simulation

- [ ] Exécuter les RTL **officiels v1.12** : `tvp7002_frontend.v`, `scanconverter.v`, `videogen.v`, buffers lignes, OSD, multiplications, primitives RAM et PLL Intel/Altera compatibles.
- [ ] Relier `SC_CONFIG 0x22000` et `OSD 0x24000` écrits par le guest aux entrées de la simulation RTL, sans valeurs hôte fictives.
- [ ] Construire un ordonnanceur multi-horloges entre CPU 27 MHz, entrée ADC et sorties scanconverter ; documenter CDC, latences et limites des modèles de PLL.
- [ ] Capturer pixels RGB, `HS/VS/DE`, VCD, CRC de trames et divergences **cycle par cycle**, pour 240p/480i, Line2x..6x, scanlines et masques.
- [ ] Comparer avec des vecteurs indépendants, puis bloquer `RTL_EXECUTED` lorsqu'un simulateur externe n'a pas effectivement tourné.

**Critère de sortie :** l'écran de sortie du banc est alimenté par le pipeline RTL exécuté, pas par une image illustrative, avec traces reproductibles.

### P5 — Acquisition RGBS Neo Geo, ADC et synchronisation

- [ ] Profils distincts AES NTSC/PAL et MVS, timing réel, polarités, 320/304 pixels visibles et variantes 240p/480i.
- [ ] Simuler la chaîne THS7353 -> TVP7002 (sélection, filtres, clamp, ALC, PLL, phase, coast, seuils de synchro) ; **la réponse analogique réelle nécessite datasheets et mesures**.
- [ ] Injecter bruit, jitter, dropout, dérive, transitions 240p/480i et perte/reprise de lock ; confronter aux captures HIL.
- [ ] Tester la tolérance de synchronisation améliorée *sans* introduire de faux locks.

**Critère de sortie :** rapport fréquence/temps de verrouillage, échecs et écarts modèles/mesures pour les modes Neo Geo demandés.

### P6 — Sortie HDMI IT6613 et audio PCM1862

- [ ] IT6613 : EDID/DDC, HPD, reset, banques, timings, espace couleur, trames et indicateurs HDMI.
- [ ] Convertir la **sortie RTL** en aperçu écran temps réel ; distinguer pixels avant encodeur, protocole HDMI/TMDS modélisé et signal physique.
- [ ] PCM1862 : contrôle audio I²C, horloges/échantillonnage et corrélation A/V si mode audio actif.
- [ ] Vérifier les pertes de signal, branchements/débranchements et changements de modes avec oracles.

**Critère de sortie :** transactions et trames prouvées ; **pas** de prétention à la conformité TMDS physique sans mesures.

### P7 — GUI finale monofichier, comparaison et diagnostics

- [ ] Conserver **un seul `.pyw`** distribuable, double-clic Windows ; les firmwares sont des données externes téléchargées uniquement sur action utilisateur.
- [ ] Écran 4:3 Neo Geo, bouton `Choisir firmware` local, option `Télécharger firmware` depuis le catalogue officiel, ON/OFF voyant rouge/vert, navigation au clavier, log d'analyse horodaté.
- [ ] Indiquer séparément `BANC_ON`, `CPU_RUNNING`, `FIRMWARE_BOOTED`, `FPGA_RTL_EXECUTED`, `VIDEO_LOCKED`, `HDMI_MODELED` et `QUALIFIED` ; vert d'alimentation ne vaut **jamais** boot prouvé.
- [ ] A/B firmware stock vs modification, stimuli identiques, snapshots RAM/I²C/flash, breakpoints, exports JSON/CSV/VCD et images ; arrêt sur opcode/instruction registre absent.
- [ ] Séparer preview **synthétique** et vidéo issue du RTL, même dans les captures exportées ; gérer les erreurs réseau et formats entrants sans blocage GUI.

**Critère de sortie :** une navigation réelle aux menus du programme invité, prévisualisation RTL et logs clairs dans un double-clic Windows, reprise/stop/reset sans fuite ni écriture matérielle.

### P8 — Qualification physique Bitfunx / politique de flashage

- [ ] Faire tourner les mêmes scénarios sur une OSSC 1.8 Bitfunx physique et la référence OSSC v1.12 ; enregistrer mesures RGBS/PLL/HDMI, variation thermiques/horloges et régressions.
- [ ] Vérifier Quartus : ressources EP4CE15E22, STA, PLL, image de configuration, CRC, taille flash, initialisation SRAM et procédure d'installation **compatible 1.12**.
- [ ] Tester un plan de récupération/rollback réel, y compris interruption d'alimentation ; ne pas prétendre qu'aucun JTAG n'est jamais nécessaire sans démonstration.
- [ ] Rapport d'acceptation `MODEL_ONLY / RTL_EXECUTED_UNQUALIFIED / HARDWARE_TESTED` avec preuves, risques résiduels et autorisation explicite avant toute opération réelle.

**Critère de sortie :** documentation HIL complète et décision de qualification prise sur tests physiques, pas sur le seul nombre d'autotests.

### P9 — Portage NeoOSSC/VIDEOREF [SUSPENDU]

- [ ] Reprendre uniquement après instruction explicite et quand l'émulateur dispose d'oracles vidéo suffisamment solides. Distinguer algorithmes VIDEOREF reconstruits, fonctions OSSC stock et nouvelles fonctions expérimentales.

## 3. Séquence immédiate de travaux / prochains commits

| Ordre | Lot | Actions concrètes | Artefacts / preuve requise |
|---|---|---|---|
| **A** | Stabilisation | Intégration locale v0.18 prête, 64 tests ; publication par Nicolas puis CI/Windows à vérifier | `.pyw`, patch, journaux, sonde compilée et analyse JIC |
| **B — bloquant** | Image CPU 1.12 | Carte physique SP 4×2048 acquise ; terminer l'ordre des blocs 0x12000..0x15fff et certifier la RAM complète. Alternative ELF compacte conservée | Image CPU logique complète, masque de couverture, trace et provenance |
| **C** | Démarrage RV32E | ISA/CSR/IRQ, démarrer `alt_main`/menus, tracer MMIO | captures OSD/LCD invité + PC/reg/IRQ déterministes |
| **D** | Périphériques | Tester I²C quatre puces, SD/EPCQ, PLL, télécommande/LCD | tests d'initialisation et cas négatifs, traces I²C |
| **E** | RTL vidéo | Co-simuler frontend/scanconverter/OSD/HDMI numérique | VCD, RGB/HS/VS/DE comparés et reports |
| **F** | Validation | Tests Windows 10/11, A/B, HIL Bitfunx et rollback | rapport matériel et politique flash |

**Stratégie en cas de blocage du lot B :** poursuivre en parallèle C/D/E avec une image **REBUILT_UNVERIFIED** étiquetée, sans annoncer de boot du **binaire officiel** et sans désactiver les garde-fous.

## 4. Règles permanentes de preuve et sécurité

1. Identité source : `marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536` pour stock 1.12 ; documenter chaque écart de toolchain, HDL ou matériel.
2. Chaque résultat mentionne source/script SHA, firmware SHA, profil matériel, entrée, chronologie, moteur réellement exécuté, couverture, sorties, oracles et statut `PASS / FAIL / BLOCKED / NOT_QUALIFIED`.
3. **Aucune lecture MMIO non documentée ne reçoit une valeur plausible pour faire avancer artificiellement l'exécution.** Les périphériques non prouvés doivent produire une trace d'incomplétude claire.
4. Les simulations analogiques et modèles de registres ne sont pas une preuve de fidélité électrique ; le protocole TMDS et le vrai HDMI sont qualifiés séparément.
5. Toujours `flash_permission=false` jusqu'à validation de bout en bout sur matériel de référence ; le banc n'écrit ni carte, ni SD d'update, ni flash OSSC.
6. Une **même version** doit être testée sur Windows et en CI ; ne pas cocher une tâche à partir d'un fichier local non committé ou d'une vérification annoncée sans logs.

**Suivi vivant :** [Issue #1 — émulation matérielle et validation](https://github.com/nic034/neoossc/issues/1).  
**État des périphériques :** [checkpoint v0.15](OSSC_V15_EMULATOR_COMPONENT_CHECKPOINT.md).  
**Archive :** [feuille de route historique Nios II](ROADMAP_BANC_OSSC_18_FW112_HISTORIQUE_NIOS2.md).

