# ARCHIVE — Ancienne feuille de route du banc OSSC 1.8 / firmware 1.12

> **ARCHIVÉE le 15 novembre 2026 ; contenu historiquement conservé, parfois erroné.** Cette version de travail contenait encore des objectifs et adresses Nios II déduits d'un ancien `system.h`. Ils ne décrivent **pas** le CPU actif du firmware officiel 1.12 : le système actif utilise PULPino/RV32E+M. Pour les actions en cours, utiliser uniquement [la feuille de route corrigée](ROADMAP_BANC_OSSC_18_FW112.md).

---

> **Correction prioritaire du 15 novembre 2026 :** les sources officielles 1.12 utilisent RISC-V/PULPino. L'identification Nios II antérieure était erronée (ancien `system.h`). Le banc Nios II synthétique ne démarre pas cette version. Voir [les preuves et le plan corrigé](OSSC112_CPU_ARCHITECTURE_CORRECTION.md).

# Feuille de route — banc d'émulation OSSC 1.8 / firmware 1.12

> Dernière mise à jour : 15 novembre 2026. **Périmètre prioritaire : l'outil d'émulation ; portage Videoref 4K/NeoOSSC suspendu** jusqu'à nouvel ordre.
>
> Cible matérielle stricte : **OSSC classique PCB 1.8**, firmware de départ **officiel 1.12**, variante audio `1.12-aud`. Référence des sources 1.12 : [marqs85/ossc, commit `429b0f7`](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536). **Ne pas confondre** avec la base de développement 1.22 / RISC-V présente par ailleurs dans ce dépôt.

## 1. État exact des versions

| Élément | Présent dans `main` | Vérification / limite |
|---|---|---|
| Simulateur hôte `tools/neoossc_virtual_bench.pyw` | ✅ Prototype graphique | Menus/images modélisés, **pas** de binaire invité |
| `tools/neoossc_nios2_bench.pyw` | ✅ **v8.1 consolidée** | Nios II R1 partiel ; ROM synthétiques LCD/OSD, PIO, timer, I²C TVP7002/IT6613 ; pas de boot 1.12 |
| Tests Nios II sous `tests/nios2_virtual/` | ✅ Cinq suites v8 + test RTL v8.1 | Résultats de démonstrations, pas mesure de fidélité du FPGA |
| Bancs v5 à v8 | ✅ **Consolidés dans le banc v8.1 publié** | v5 : debug ; v6 : images A/B et garde de qualification ; v7 : écran vidéo modélisé ; v8 : générateur de banc RTL `tvp7002_frontend.v` |
| Simulation du frontend RTL officiel 1.12 | ✅ **Exécutée sous Verilator** | 3 scénarios, 645120 échantillons RGB ; synchronisation et démarrage non qualifiés |
| Firmware officiel 1.12 exécuté sur Nios II émulé | ❌ | Aucun démarrage authentique ni menu piloté par le binaire de référence |
| ADC analogique, PLL physique, FPGA complet et HDMI/TMDS | ❌ | Modèles de registres et aperçu numérique uniquement |
| Certification de flashage OSSC 1.8 | ❌ | **`NOT_QUALIFIED`, `flash_permission=false`** |

**Attention aux intitulés** : « testé » ci-dessous signifie uniquement dans le niveau de simulation explicitement indiqué. La présence d'une GUI ou la validité du CRC ne prouvent ni le timing Cyclone IV ni le démarrage d'une carte réelle. **Aucun niveau de simulation ne garantit à 100 % l'absence de défaut matériel.**

## 2. Travaux encore à réaliser, ordonnés par dépendances

### P0 — Consolider et publier l'outil le plus récent (priorité immédiate)

- [x] Réintégrer les sources réellement vérifiées des **v5, v6, v7 et v8** dans `tools/neoossc_nios2_bench.pyw`, sans écraser le simulateur hôte d'origine ; conserver leurs tests, exemples, captures et rapports avec versions.
- [ ] Réexécuter depuis le dépôt `main` les suites CPU, MMIO, image A/B, debug et vidéo ; rejeter toute régression par rapport à v4/v8.
- [ ] Faire fonctionner l'application **par double-clic Windows** : écran OSSC, signal entrée/sortie, LCD, menus, A/B, journaux et débogueur ; CLI facultative pour CI seulement.
- [ ] Corriger/diagnostiquer les **GitHub Actions** : runs précédents terminés avant les étapes (`runner_id=0`), donc CI distante non qualifiée tant que les jobs ne démarrent pas.
- [ ] Capturer un test Windows natif (Python/Tkinter, Windows 10/11, chemins d'exécutables Icarus/Verilator, installation facultative guidée).

**Sortie attendue** : un unique paquet/app v8+ dans le dépôt, installation et lancement sans console, tests identiques en local et sur CI réellement exécutée.

### P1 — Obtenir le **vrai programme CPU** de la version officielle 1.12 (**bloquant**)

- [ ] Archiver le **fichier original exact** `ossc_1.12-aud.bin` et son SHA-256, la taille, la version/suffixe, la provenance et les contrôles CRC.
- [ ] Conserver un parseur en lecture seule du conteneur `OSSC` : en-tête 512 octets, longueur et CRC en-tête/payload ; refuser les images tronquées, surdimensionnées, incompatible PCB et les formats `OSS2` de la génération >=1.20.
- [ ] Déterminer par analyse de bitstream / compilation instrumentée **où et comment est initialisée la mémoire programme Nios II** ; le `.bin` de mise à jour encapsule la **configuration FPGA**, **ce n'est pas un ELF exécutable**.
- [ ] Extraire une RAM/ROM de référence ou reconstruire un `ELF`/une image CPU depuis les sources officielles **avec preuve d'identité ou écarts documentés** par rapport à la release ; distinguer « reconstruction compilée » de « image CPU authentifiée ».
- [ ] Vérifier la cartographie de reset `0x10000`, exception `0x10020`, RAM `0x10000` (40 960 octets) et flash `0x800000` (2 MiB) contre `software/sys_controller_bsp/system.h`.
- [ ] Définir le traitement des **nouveaux firmwares** : fiche de compatibilité CPU/FPGA/PCB versionnée ; refus explicite si la carte ou l'ISA diffèrent, et jamais de tentative d'exécution de bitstream arbitraire comme code machine.

**Sortie attendue** : image Nios II chargeable dont le lien avec la release 1.12 est traçable, plus une preuve de reset/point d'entrée.

### P2 — Exécution Nios II R1 fidèle et boot logiciel authentique

- [ ] Audit de **toutes** les instructions effectivement utilisées par l'ELF de référence : arithmétique, déplacements, comparaisons, branches, accès alignés/non alignés, `ldwio/stwio`, `rdctl/wrctl`, exceptions et instructions personnalisées.
- [ ] Compléter le modèle Nios II Gen2 **tiny 27 MHz** : comportement de contrôle, reset, registres, exceptions, IRQ, timer, interruptions imbriquées, ordre des accès I/O, cas d'erreur et temps simulé documenté.
- [ ] Tester l'ISA avec oracles indépendants (désassemblage et exécution de référence/outil Nios II disponible), y compris overflow, signes, branches limites et points de reprise.
- [ ] Interdire toute lecture de ROM/RAM jamais chargée, de registre inconnu ou d'instruction non prise en charge sans **erreur explicite**, trace exportée et statut `BLOCKED`.
- [ ] Exécuter le véritable `main()` du 1.12 jusqu'à la page LCD d'accueil ; puis vérifier **les menus originaux pilotés par le CPU**, la télécommande, les réglages et les sauvegardes (sans substitution par les 115 entrées modélisées en Python).

**Sortie attendue** : boot de l'image CPU de référence, menu 1.12 généré par ses écritures LCD/OSD, traces et oracles reproductibles ; aucune tâche ne peut être déclarée faite sur les seuls programmes synthétiques.

### P3 — Modèle exact et observable des périphériques Avalon et I²C

- [ ] Couvrir la carte mémoire complète et les registres selon `system.h` : timer `0x20000`, JTAG UART `0x20020`, I²C/SD `0x21020`, I²C `0x21040`, PIO `0x210d0`/`0x210e0`, `SC_CONFIG` `0x22000`, OSD `0x24000`, PLL `0x28000`, EPCQ `0x800000`.
- [ ] Implémenter **EPCQ/flash et profils** dans une mémoire virtuelle transactionnelle avec effacement/programmation/temps/CRC ; **aucune écriture flash physique**. Traiter SD/SPI, reset et entrées de télécommande, y compris répétition, rebond, invalidation et reprise.
- [ ] Rejouer les séquences d'initialisation I²C à partir du code 1.12 (TVP7002 `0x5c`, IT6613 `0x4c`, THS7353, PCM1862 si présent), leur état de reset et la compatibilité des lectures par rapport à la datasheet ; supprimer les valeurs fictives non prouvées.
- [ ] Reproduire la sortie du LCD 16×2 et de l'OSD **par les transactions de l'invité**, pas par un écran hôte parallèle ; état visible après reset/IRQ/échecs.
- [ ] Modéliser la PLL, les horloges, les registres et les séquences de changement de mode avec preuves ; classer les modèles « register-accurate », « transaction-level » ou « timing-accurate » individuellement.

**Sortie attendue** : journal MMIO/I²C déterministe, rejets explicites sur accès absents, boot sans périphériques hôtes factices.

### P4 — Co-simulation réelle du FPGA Cyclone IV (priorité vidéo)

- [ ] **Compiler puis exécuter** avec Icarus/Verilator le vrai [`tvp7002_frontend.v`](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/rtl/tvp7002_frontend.v), source épinglée et empreinte vérifiée ; conserver le VCD, le résultat brut et un oracle vérifié, pas seulement la génération de testbench.
- [ ] Intégrer le [`scanconverter.v`](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/rtl/scanconverter.v) **original**, son `videogen.v`, `linebuf_top.v`, `linebuf.v`, `lpm_mult_sl.v`, `lpm_mult_8x5_9.v`, les générateurs OSD et leurs dépendances.
- [ ] Fournir des modèles/simulations compatibles des primitives de RAM dual-port, multiplicateurs, PLL et blocs Intel/Altera ; documenter précisément les différences vis-à-vis des primitives de synthèse Quartus.
- [ ] Vérifier reset, CDC/horloges entrée/sortie, latences, ligne/frame boundaries, modes 240p/480i/480p, line2x…6x, scanlines, masques, border et OSD au niveau **RGB/HS/VS/DE cycle par cycle**.
- [ ] Relier les écritures réelles CPU `SC_CONFIG` au RTL par un bus/scheduler déterministe, sans remplacer les valeurs réelles par des valeurs de scénario hôte.
- [ ] Faire des golden traces : CRC de trame, pixels, DE, HS, VS, nombre de cycles, écarts à l'oracle, couverture (frame/ligne/bit), relecture de VCD depuis l'interface.

**Sortie attendue** : une chaîne **numérique RTL exécutée** qui alimente l'écran virtuel avec une provenance vérifiable. Les tests d'intégration doivent bloquer si Verilog n'a pas réellement été lancé.

### P5 — Acquisition AES/MVS : analogique TVP7002 et synchronisation atypique

- [ ] Construire des profils séparés AES NTSC, AES PAL, MVS NTSC, et des générateurs de fronts H/V et RGBS : périodes, polarités, trames, front court/long, SOG, dropout, jitter, offsets, bruit et seuils.
- [ ] Caractériser les filtres/PLL/coast/phase et seuils TVP7002 à partir des datasheets et de **mesures physiques**, pas d'un simple registre I²C ; comparer fréquence de verrouillage, reprise après perte et tolérance des signaux AES.
- [ ] Injecter l'entrée numérique **au bon port et à la bonne horloge** du frontend FPGA ; distinguer modèle ADC, RTL, simulation événementielle et mesures sur oscilloscope.
- [ ] Définir une matrice d'essais aux limites : veille/réveil, changement source, PAL/NTSC, sources instables, absence de vidéo, variations de ligne.

**Sortie attendue** : scénarios traçables avec mesures de lock et faux locks ; **la fidélité électrique ne peut pas être certifiée par seul modèle Python/RTL**.

### P6 — Sortie IT6613 / HDMI et afficheur virtuel

- [ ] Vérifier l'initialisation HDMI IT6613, hotplug HPD, EDID/DDC, RGB/YCbCr, VIC, quantification RGB, timings HS/VS/DE, audio le cas échéant et changements de mode ; simuler un écran/EDID reproductible.
- [ ] Faire apparaître la sortie HDMI **depuis les signaux RTL effectivement émis** ; distinguer clairement « pixels pré-encodeur », « modèle TMDS » et « signal HDMI physique validé ».
- [ ] Intégrer au GUI un moniteur avec **entrée RGBS / sortie RTL / OSD LCD / état ADC-PLL-HDMI**, historique de lock et export images/VCD/traces.
- [ ] Évaluer le besoin réel d'un encodeur TMDS logiciel ; si implémenté, tester avec oracles et indépendamment du FPGA (pas de promesse de conformité/compatibilité câble/écran sans essais).

**Sortie attendue** : aperçu vidéo lié aux données invité/RTL, modes et pertes de signal explicités ; pas de fausse qualification HDMI.

### P7 — Banc Windows sans console, évolution et comparaison A/B

- [ ] Un **seul fichier `.pyw`** comme interface et orchestrateur, double-clic Windows ; dépendances natives Icarus/Verilator/Quartus détectées dans l'UI et installées/guidées si licence et plateforme le permettent, avec versions et empreintes figées.
- [ ] Charger en glisser-déposer ou sélecteur un firmware officiel/modifié dans A et B, sans confondre `OSSC` (bitstream update), ELF32 Nios II, HEX, `.sof/.rbf` et bundles de tests `.nfb` ; vérifier format, PCB, architecture, version, CRC, longueurs et provenance.
- [ ] Reset intégral reproductible de la machine virtuelle, snapshots versionnés, profil matériel OSSC 1.8, injections déterministes, journal avec horodatage/cycles et score de couverture.
- [ ] Comparer A/B sur les **mêmes stimuli, mémoires/flash initiales, horloges, EDID et versions de modèles** ; fournir un rapport détaillé par PC Nios II, transaction Avalon/I²C, LCD/OSD, trame et timing, avec écarts et régressions.
- [ ] Encadrer les erreurs sans bloquer la GUI : reprise après simulation, mode single-step, breakpoints, watchpoints, VCD, export JSON, limite de durée/mémoire/sandbox et validation sécurité des fichiers importés.
- [ ] Valider Windows natif, démarrage hors ligne, performance, stabilité longue durée et absence d'appel à du matériel réel pendant la simulation.

**Sortie attendue** : une expérience **100 % graphique côté utilisateur**, et reproductible en CI sous la même version de moteur.

### P8 — Qualification matérielle et sécurité de la mise à jour 1.12

- [ ] Définir trois verdicts distincts : **`MODEL_ONLY`**, **`RTL_EXECUTED_UNQUALIFIED`**, **`HARDWARE_TESTED`** ; aucun ne déduit automatiquement une sécurité de flashage.
- [ ] Qualifier la construction réelle FPGA (ressources Cyclone IV, timing STA Quartus, PLL, initialisation ROM), les limites flash et les conteneurs 1.12 ; image de retour officielle préservée.
- [ ] Établir banc HIL sur **OSSC 1.8 physique de référence** : capture logique/oscilloscope Neo Geo RGBS, latence, synchro AES, sortie HDMI sur plusieurs écrans et persistance des profils.
- [ ] Tester la procédure de migration **depuis 1.12**, le format updater `OSSC` et les partitions, la reprise après perte d'alimentation et une **procédure de récupération démontrée**, sans supposer que le rollback est possible sans JTAG.
- [ ] Ne jamais publier une image « sûre à flasher » avant preuve de démarrage/vidéo/retour sur matériel de référence, rapport signé et accord explicite de l'utilisateur.

**Sortie attendue** : dossier d'acceptation et limites connues ; **aucune certitude absolue sans essais physiques**, même si toutes les simulations passent.

### P9 — Reprise du portage VIDEOREF (en attente)

- [ ] **NE PAS REPRENDRE MAINTENANT.** Reprendre seulement sur demande : effets CRT, masques, cadrage, synchronisation Neo Geo ; partir de la source stock 1.12 pour les tests d'upgrade et isoler la base expérimentale 1.22.
- [ ] Exiger la preuve de reconstruction algorithme par algorithme ; les LUT A03–A06 de l'archive stage 6 ne constituent pas un traitement VIDEOREF identifié ni intégré.

## 3. Ordre de travail recommandé et critères de passage

| Étape | Dépendance | Critère minimal de réussite |
|---|---|---|
| **Immédat : P0** | Paquet local v8 + repo v4 | Tests de la même source sur Windows + CI, sans régression |
| **Bloquant : P1 puis P2** | Image Nios II de référence prouvée | **Véritable OSSC 1.12 démarre** et génère son LCD/menu par MMIO |
| **P3 + P4** | Bus fidèle, simulateur Verilog présent | Séquences CPU, FPGA et RGB/HS/VS/DE vérifiées par traces |
| **P5 + P6** | Datasheets, captures et écran témoin | Modèle de lock AES et sortie HDMI confrontés aux mesures |
| **P7** | Toutes les étapes précédentes | Comparaison A/B graphique et reproductible, aucune donnée silencieusement supposée |
| **P8 obligatoire** | OSSC PCB 1.8 physique | Validation de référence et récupération démontrée avant recommandation de flash |

## 4. Suivi et discipline de preuve

Toute PR/évolution du banc doit enregistrer : **version du script + commit source v1.12 + SHA-256 des firmwares + horloges/paramètres + nature du stimulus + modèle/RTL réellement exécuté + mesures/traces + verdict et limites**.

- **`PASS`** signifie « test effectivement exécuté dans le périmètre indiqué » ; ne jamais confondre autotest, simulation RTL, validation Quartus et test sur PCB.
- **`BLOCKED`** si source absente, opcode/registre inconnu, Icarus absent, divergence de config, capture corrompue ou firmware non extractible.
- **`NOT_QUALIFIED`** avec `flash_permission=false` par défaut tant que les critères matériels complets ne sont pas réunis.
- Conserver les tests négatifs et les mesures **avant/après** optimisation ; ne pas remplacer un inconnu par une valeur plausible.
- Aucun outil du banc ne doit accéder à une carte physique, écrire une microSD de mise à jour ou flasher silencieusement.

### Documents de référence

- [Banc Nios II v8.1 publié](OSSC_NIOSII_RTL_V8.md).
- [Banc hôte initial](OSSC_VIRTUAL_BENCH.md).
- [Compatibilité matérielle 1.8 / firmware 1.12](OSSC18_FW112_COMPATIBILITY.md).
- [Conservation et limites des étapes VIDEOREF A03–A06](STAGE6_VIDEOREF_A06_IMPORT.md).

La feuille de route sera tenue à jour à chaque véritable validation ; cocher uniquement lorsqu'un artefact ou une trace indépendante prouve l'achèvement.


## Historique — reprise P0 avant publication, 15 novembre 2026

Base GitHub relue : `04f2f3a48c3d72e085d543ce72ce497f4877b17e`.
La v8 a été récupérée depuis `NeoOSSC_NiosII_Banc_v8.zip` (SHA-256
`1478630dccbdce3bb4426aa2fc38804f169a7b4fbf31748e9ca5f3b4d49182a9`).

- Source v8 consolidée dans `tools/neoossc_nios2_bench.pyw`, avec tests et exemples de l'archive.
- Commande commune : `python tests/nios2_virtual/run_all.py` ; cinq suites exécutées, cinq PASS. Rapport : `validation/nios2_virtual/consolidated_v8.json`.
- Workflow Windows/Linux préparé, avec mode graphique `--gui`, lancement manuel et conservation du rapport. Aucun run de cette nouvelle configuration n'a encore été effectué.
- Tests GUI v8 corrigés : répertoire RTL temporaire pour isoler les tests, attente bornée du worker, suppression de la capture obligatoire dans `/mnt/data` et de la dépendance Pillow obligatoire. Modifications GUI non exécutées ici, faute d'affichage/Tk disponible vérifié.
- CI existante : run Nios II `43656435769`, job `132635863957`, échec avec `runner_id=0` et aucune étape. Aucun indice d'échec de test applicatif ; cause d'allocation du runner non déterminée. La modification YAML ne démontre pas la résolution de ce blocage.

**P0 reste ouvert** : publication à effectuer par Nicolas conformément à `AGENTS.md`, puis exécution CI, contrôle Windows natif et double-clic. Aucun commit/push créé pendant cette reprise.
**P1 reste bloquant** : retrouver/reconstruire l'image programme Nios II 1.12 traçable.
**P4 reste ouvert** : Icarus et RTL officiel non exécutés pendant cette reprise.
Le portage VIDEOREF reste en attente. Aucun démarrage stock 1.12 ni flashage validé.

## Historique — préparation frontend RTL v8.1

Voir [le rapport v8.1](RTL_FRONTEND_V81.md), qui complète les constats de la reprise précédente.

- **P4 partiel** : RTL frontend officiel intact exécuté sous Verilator pour AES NTSC, AES PAL, MVS NTSC ; 645120 échantillons RGB comparés, zéro écart, trois corruptions volontaires rejetées ; sources, CSV, VCD et journaux conservés.
- Configuration frontend issue des transactions SC_CONFIG d'une ROM Nios II synthétique. Aucun boot stock 1.12.
- Correction de troncature des captures à trois trames : 210000 → 230000 échantillons maximum.
- Backend Verilator et choix GUI ajoutés ; validation de l'interface et Windows native restent ouverts. La CI dédiée est préparée, non exécutée à distance.
- Les compteurs vtotal 263/311 pour 264/312 lignes et l'initialisation deux états restent à arbitrer. Oracle de timing non validé. P4 n'est donc pas coché dans son ensemble.
- P0 reste ouvert sur publication/CI/Windows. P1 reste bloquant sur l'image CPU officielle. P9 reste en attente. Aucun commit/push ni qualification matérielle.

## Publication v8.1 sur GitHub — 15 novembre 2026

La consolidation est publiée sur demande explicite de Nicolas. Les notes historiques ci-dessus décrivent les reprises avant publication. Voir [le rapport de publication](BANC_V81_PUBLICATION.md). Les cinq suites hôte sont réexécutées ; P0 reste ouvert pour Windows/GUI et la CI distante. P1 reste bloquant : obtenir une image programme Nios II authentifiée et démarrer le firmware officiel 1.12. P4 reste partiel : frontend numérique seulement, sans scanconverter ni HDMI complet.

## Lot v8.2 — fiabilité du chargement CPU

Le [chargeur ELF renforcé](BANC_V82_ELF.md) contrôle les instructions complètes au point d’entrée, les alignements et les adresses de chargement/exécution. Six suites hôte passent. Ce travail ne clôt pas P1 : aucune image CPU officielle authentifiée ni boot stock 1.12 démontré.

## Banc v9 — cible Bitfunx et qualification corrigée

Configuration déclarée : Bitfunx OSSC PCB 1.8 / firmware 1.12. Voir [les contrôles exécutés et les blocages](BITFUNX_18_FW112_VALIDATION.md). Sept suites hôte passent et le conteneur officiel est testé, sans boot. Le profil Nios II est désormais explicitement synthétique ; les anciens bundles mal étiquetés sont refusés. P1 doit extraire le CPU **RISC-V**, pas rechercher un ELF Nios II 1.12. Aucun essai n'établit encore l'équivalence avec la carte Bitfunx.

## Banc v10 — contrôles effectivement exécutés

Voir [la validation v10](BANC_V10_VALIDATION.md) et `validation/bench_v10_acceptance.json`. Sept suites hôte et trois suites GUI Linux passent. Le frontend officiel est exécuté sur trois scénarios : RGB et, désormais, HS/VS/DE/datavalid par cycle après stabilisation ; 18 mutations de signaux/traces sont rejetées. Ce lot ne clôt ni P1 (image CPU RISC-V/boot), ni le FPGA complet, ni la validation physique Bitfunx. Le compteur vtotal et Windows natif restent non qualifiés.
