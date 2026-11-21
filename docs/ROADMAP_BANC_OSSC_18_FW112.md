# Plan d'action du banc NeoOSSC pour OSSC Classic PCB 1.8 et firmware 1.12-aud

La cible actuelle est le [firmware officiel 1.22-aud](ROADMAP_BANC_OSSC_18_FW122.md).
Ce document conserve l'état de validation du firmware 1.12 livré avec le Bitfunx.

**Date : 15 novembre 2026.** Dépôt `nic034/neoossc`, branche `main`.
**Cible :** faire fonctionner le **firmware authentique 1.12** et ses menus
par exécution du programme RV32E, puis co-simuler la chaîne FPGA/ADC/HDMI.
Les effets Neo Geo/CRT ne passent en priorité qu'après ces bases.

## Règles bloquantes

- Le firmware 1.12 utilise **PULPino / zero-riscy RISC-V RV32E+M** dans
  l'EP4CE15, **pas Nios II**. La base firmware NeoOSSC v1.22 du dépôt ne
  constitue pas la source du programme 1.12.
- Tout accès inconnu reste **bloquant** : pas de lecture MMIO inventée, de
  RAM manquante remplie de zéros ou de menus hôtes présentés comme ceux du firmware.
- Le JIC reçu et l'image de mise à jour officielle ont des contenants et origines
  différents. Un CRC conforme ne prouve ni l'identité de la puce flash ni
  l'authenticité du contenu installé sur le Bitfunx de Nicolas.
- **`NOT_QUALIFIED`**, **`flash_permission=false`** tant que l'image, le boot,
  le FPGA/HDMI, la sauvegarde des réglages et les essais physiques de récupération
  ne sont pas démontrés. Aucune opération de flash/JTAG dans le banc.
- Pour toute avancée : source/commit, test positif, test négatif,
  marqueur d'incertitude, résultat et journal de non-régression.

## État vérifié avant la livraison v0.20

| Sujet | Point de départ | Référence |
|---|---|---|
| 56 M9K / EP4CE15, mode 4×2048 | Calibration complète des 458752 bits avec 16 motifs de contrôle | [v0.19](BANC_V19_M9K_CHECKPOINT.md) |
| RAM CPU candidate | 3 × 8192 octets : `0x10000`, `0x16000`, `0x18000` | [v0.19](BANC_V19_M9K_CHECKPOINT.md) |
| Intervalle `0x12000..0x15FFF` | **16 Kio absents**, aucun remplissage artificiel | [v0.19](BANC_V19_M9K_CHECKPOINT.md) |
| Fin RAM `0x1A000..0x1A3FF` | 1 Kio de contenu initial non certifié | [v0.19](BANC_V19_M9K_CHECKPOINT.md) |
| Trace CPU v0.19 | 1903 instructions, PC `0x103EE`, lecture EPCQ2 RDID `0x20108` non gérée | [trace](../validation/m9k_v19/partial_three_blocks.run.json) |
| Conteneur officiel 1.12-aud | SHA256 `c469d3f519b76eea2c6ca994087891a0e5bff22e99be5f1e20642f88bdf8f481` | [v0.18](BANC_V18_JIC_EXTRACTION.md) |
| Frontend RGBS | 3 scénarios RTL, 645120 cycles vérifiés dans le banc précédent ; pas de chaîne HDMI complète | [RTL v8.1](RTL_FRONTEND_V81.md) |

## Lots prioritaires et critères de sortie

### P0 — Publier et mesurer EPCQ2 v0.20

- [x] Identifier `0x20108` comme **EPCQ Controller II RDID**, valeur
  `0x15` attendue pour le profil EPCQ16 du **pilote officiel 1.12** ; ne
  pas lui appliquer la carte de registres du Generic Serial Flash plus récent.
- [x] Intégrer au monofichier un modèle **RDID / XIP en lecture seule**
  avec JIC d'intégrité vérifiée ; rejeter les autres CSR et toutes écritures.
- [x] Raccorder un bouton de montage JIC après chargement d'ELF/HEX laboratoire ;
  séparer RAM invitée, flash et configuration FPGA.
- [x] Ajouter autotests embarqués et replay des trois blocs M9K au workflow
  Linux **et** Windows, avec assertions de sécurité strictes.
- [ ] **Débloquer GitHub Actions et exécuter réellement la CI** : le run
  [43738142546](https://github.com/nic034/neoossc/actions/runs/43738142546)
  est en échec avant toute étape (`steps=[]`, `runner_id=0`) pour les jobs
  Linux/Windows ; même symptôme au checkpoint v0.19. Les causes exactes
  (runner, facturation, politique Actions) ne sont pas encore établies.
  Aucune suite du banc n'est donc certifiée sur le commit publié.
- [ ] Vérifier double-clic `.pyw` et GUI native sous Windows 10/11.
- [ ] Comparer la trace après déblocage du RDID à un oracle ISA/RTL indépendant.

**Sortie P0 :** lecture du RDID par instructions invitées, accès XIP corrects
sur JIC validé, rejet d'écriture, trace progressive documentée et CI verte
sur le même commit. Les résultats complets d'exécution sont consignés dans
[BANC_V20_EPCQ2.md](BANC_V20_EPCQ2.md).

### P1 — Reconstruire les deux blocs de programme CPU manquants

- [ ] Reprendre les **sites M9K déjà calibrés** ; résoudre la permutation
  de plans de bits correspondant à `0x12000..0x13FFF` et
  `0x14000..0x15FFF`.
- [ ] Exiger des oracles indépendants par bloc : motif startup, désassemblage
  RV32E légal, tables issues du C officiel, cibles de branches, pointeurs.
- [ ] Certifier `0x1A000..0x1A3FF` par masque de provenance explicite ;
  distinguer BSS et écritures dynamiques des octets initiaux inconnus.
- [ ] Produire manifeste d'image avec SHA256 par plage, niveau de preuve,
  bits manquants et priorité de chargement ; **interdire d'exécuter du code inconnu**.
- [ ] En parallèle, poursuivre la reconstruction ELF v1.12 épinglée
  (`-march=rv32emc -mabi=ilp32e`), en levant le dépassement RAM observé
  de **556 octets** sans modifier la taille RAM ou la pile.

**Sortie P1 :** une image complète avec provenance qualifiée ou, si elle reste
incomplète, un blocage déterministe précisément documenté. Reconstruit n'est
pas synonyme d'extrait authentique.

### P2 — Boot réel du CPU RV32E

- [ ] Étendre ISA RVC/CSR/IRQ/traps/MRET/WFI et confronter les comportements au
  RTL `zero-riscy` épinglé, en conservant 16 registres RV32E stricts.
- [ ] Rejouer `reset 0x10080 → startup → main` sur la mémoire candidate,
  instrumenter PC, registres, MMIO, exceptions et provenance des instructions.
- [ ] Débloquer **uniquement** les périphériques documentés rencontrés
  pendant la trace, les autres restant en erreur explicite.
- [ ] Faire apparaître le LCD/OSD **depuis les écritures du vrai programme 1.12**
  ; comparer deux runs identiques et les commandes télécommande invitées.

**Sortie P2 :** véritables menus et options 1.12 exécutés par le guest,
pas une démonstration OSD synthétique.

### P3 — Modèles des puces et bus OSSC 1.8

- [ ] Consolider timer/IRQ/CRC, PIO, I²C OpenCores, TVP7002,
  THS7353, PCM1862, IT6613, LCD, SD, PLL et EEPROM selon le
  **schéma et le RTL correspondant effectivement au firmware 1.12**.
- [ ] Ajouter valeurs de reset prouvées, séquences réelles de drivers,
  interruptions, erreurs de bus, paramètres de timing et trace MMIO.
- [ ] Établir un oracle contre les sources 1.12 et un relevé matériel
  **en lecture seule** ; ne pas confondre modèles de registres et
  comportements analogiques de circuit.

**Sortie P3 :** séquences d'initialisation reproduites et tests d'erreur
pour chaque composant, sans ACK fictif.

### P4 — FPGA, RGBS AES/MVS et sortie HDMI

- [ ] Intégrer frontend RTL original, tolérance synchro Neo Geo,
  ADC et modes AES/MVS à cadences réelles.
- [ ] Raccorder scanconverter, PLL, FIFOs et mémoires ligne, OSD, profilages
  et traces `HS/VS/DE` à la sortie.
- [ ] Émuler IT6613 + lien HDMI au niveau nécessaire à l'aperçu et
  tester artefacts, pertes synchro, changement de mode et limites FPGA.
- [ ] Vérifier par comparaison au RTL et aux captures matérielles,
  sans affirmer une équivalence 100 % avant preuve physique.

### P5 — Validation et sécurité de migration firmware

- [ ] Tests complets de GUI Windows (lancement par double clic),
  firmware stock et futur firmware modifié, tests de non-régression.
- [ ] Vérifier les formats de mise à jour **OSSC 1.12** (clé `OSSC`,
  image brute sur microSD), paramètres sauvegardés et restauration stock.
- [ ] Qualifier le modèle **Bitfunx PCB 1.8** réel : composants identifiés,
  alimentation, audio, HDMI, startup/rollback contrôlé, récupération sans
  JTAG démontrée. Sans preuve, **aucune autorisation de flashage**.

## Prochain travail après ce lot

1. Consulter les résultats réels de CI v0.20 et la trace des 24 Kio ;
   corriger toute régression avant de poursuivre.
2. Déterminer les permutations de bitplanes pour `0x12000..0x15FFF`
   depuis les données M9K v0.19, sans recalibrer les 56 sites.
3. Comparer chaque nouveau saut/instruction au désassemblage
   `rv32emc` et à la source officielle v1.12 ; journaliser les points inconnus.
4. Reprendre la co-simulation RTL seulement lorsque l'exécution du guest
   et les dépendances RAM/CSR sont stabilisées.

## Archives et documentation détaillée

- [v0.16.1 I²C/LCD](BANC_V16_1_VALIDATION.md),
  [v0.17 mémoire](BANC_V17_CPU_MEMORY.md),
  [v0.18 JIC](BANC_V18_JIC_EXTRACTION.md),
  [v0.19 M9K](BANC_V19_M9K_CHECKPOINT.md).
- [RISC-V officiel vs ancien Nios II](OSSC112_CPU_ARCHITECTURE_CORRECTION.md) ;
  [historique Nios II, non applicable au boot 1.12](ROADMAP_BANC_OSSC_18_FW112_HISTORIQUE_NIOS2.md).
- [Contrainte de mise à jour PCB 1.8](OSSC18_FW112_COMPATIBILITY.md).

**Synthèse : `FW112_BOOTED=false`, `FULL_FPGA_HDMI=false`,
`NOT_QUALIFIED`, `flash_permission=false`.**

## Checkpoint v0.22 — motif M9K confirmé sur 96 bitplanes

- [x] Prouver que les trois blocs 0x10000, 0x16000 et 0x18000 suivent les quatre mêmes schémas d'entrelacement sur 96 bitplanes.
- [x] Publier les solveurs v0.21 et v0.22, avec filtres structurels RV32EMC et 21 tests synthétiques locaux.
- [x] Vérifier l'ancrage sur le source officiel OSSC v1.12 : https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536
- [ ] Rejouer le solveur sur les véritables archives M9K du dépôt ; consigner empreintes et classement des hypothèses. Pas de test matériel à ce stade.
- [ ] Vérifier les candidats avec un oracle indépendant (désassemblage / compilation v1.12) avant de reconstruire les blocs 0x12000 et 0x14000.
- [ ] Rejouer le vrai CPU guest au-delà du PC 0x14966 seulement après extraction des octets prouvés.
- [ ] CI Github Actions v0.22 : encore bloquée par l'absence de runner au checkpoint précédent; ne pas annoncer les 21 tests comme CI distante.

[Rapport v0.21](BANC_V21_M9K_SOLVER.md) · [Rapport v0.22](BANC_V22_M9K_PATTERN.md).

**État :** `FW112_BOOTED=false`, `NOT_QUALIFIED`, `flash_permission=false`.

## Checkpoint v0.23 — banc CPU en monofichier Windows

- [x] Embarquer dans le .pyw les trois blocs M9K v0.19 (24 Kio), Base64 + SHA256 vérifiés, pour exécuter le replay sans dépendre des fichiers du dépôt.
- [x] Ajouter le mode GUI M9K 1.12 partiel (bouton / F6), avec mémoire inconnue non exécutable et PC reset à 0x10080.
- [x] Brancher pause, pas CPU, reset, état PC/compteur/erreur et export trace JSON.
- [x] Corriger la perte du flash JIC au POWER cycle : remontage lecture seule uniquement si l'empreinte complète du fichier reste identique et son CRC/profil restent valides.
- [x] Ajouter --replay-m9k et tests de sécurité/provenance, prévus en CI Linux/Windows.
- [ ] Valider les commandes sur le .pyw réel en Windows GUI (double clic) et exécuter les tests d'intégration en CI. Les jobs GitHub précédents ne démarraient pas ; ne pas annoncer de validation distante.
- [ ] Retrouver les octets à 0x14966 dans le bloc 0x14000..0x15FFF et poursuivre le CPU sans données inventées.
- [ ] Émuler fidèlement FPGA, ADC, HDMI et menus stock avant toute qualification de flashage.

Trace CPU v0.19 + EPCQ modèle attendue : 1 958 instructions, PC 0x14966, arrêt faute d'instruction connue.
Ceci ne qualifie pas un boot stock 1.12. Toujours `NOT_QUALIFIED`, `flash_permission=false`.
Voir [le rapport v0.23](BANC_V23_GUI_M9K_DEBUG.md).


## Checkpoint v0.24 — débogage CPU / traçage de la mémoire M9K

- [x] Augmenter la trace du banc de 512 à 16 384 entrées en conservant le
  budget d'exécution borné. Les 1 958 instructions M9K ainsi que l'exception
  de fin doivent être visibles dans `instruction_trace`.
- [x] Implémenter des points d'arrêt **avant** fetch à une adresse alignée en
  demi-mots, dans la RAM `0x10000..0x1A3FF`, sans modifier le guest.
- [x] Ajouter un point d'arrêt configurable à la GUI Tk et isoler sa saisie
  des touches de télécommande OSSC.
- [x] Rendre le replay M9K exportable en JSON sans GUI et sans écrasement d'un
  fichier existant.
- [x] 12 tests sur fixture/unitaires réussis et 13/13 ancres validées dans la
  v0.23 de GitHub.
- [ ] Appliquer le correctif au monofichier dans un clone et exécuter
  `test_integration_v24.py`, puis `--trace-m9k` sur ce même monofichier.
- [ ] Activer ou rétablir les runners GitHub Actions afin de valider sous
  Windows et Linux ; ne pas assimiler l'échec pré-runner à un test logiciel.
- [ ] Réutiliser la trace intégrale pour vérifier les branches vers
  `0x14000..0x15FFF` et reconstruire le bloc `0x14966` avec provenance
  cryptographiquement contrôlée / références indépendantes.
- [ ] Émuler les vrais périphériques du firmware 1.12, le FPGA/ADC/HDMI et
  qualifier les écarts sur hardware Bitfunx PCB 1.8.

Le replay partiel **n'est pas un démarrage 1.12 complet**.
Le banc reste `NOT_QUALIFIED`, `flash_permission=false`.


## Checkpoint v0.25 — point d'entrée `main()` et classement M9K aligné

- [x] Retrouver dans les octets authentiques de `candidate_000.bin` le
  `JAL x0` de `0x100FA` à `0x14966` (`opcode=0x06d0406f`).
- [x] Vérifier l'appel `crt0 → alt_main → main()` par rapprochement avec les
  sources officielles marqs85/ossc v1.12 (`429b0f7`).
- [x] Corriger la phase d'analyse : `0x14966` est sur le demi-mot HAUT du
  mot physique 601, et les RV32 de 32 bits traversent deux mots M9K.
- [x] Développer une recherche structurelle *upper-halfword-first* en faisceau
  et un décodeur RV32EMC ancré sur l'entrée probable de `main()`.
- [x] Refuser toute production d'image exécutable à partir de seuls scores
  heuristiques ; fournir un JSON `verified=false` et des SHA256 candidats.
- [x] Rejouer 36 tests locaux (6+15 v0.21/v0.22, 15 v0.25) sur données synthétiques.
- [ ] Exécuter la recherche sur le bitstream M9K réel du clone et conserver
  les hypothèses, les empreintes, les collisions et la durée.
- [ ] Obtenir un oracle binaire indépendant de `main()` compilé dans les
  mêmes conditions que l'OSSC v1.12 d'origine pour certifier les 32 bitplanes.
- [ ] Extraire le bloc authentique 0x14000–0x15FFF et vérifier la progression
  au-delà de 0x14966, sans remplir les trous de mémoire.
- [ ] Exécuter réellement la CI Linux/Windows et les essais GUI en double clic.
- [ ] Valider FPGA/ADC/HDMI et la carte Bitfunx avant toute image flashable.

Voir [le rapport v0.25](BANC_V25_MAIN_ENTRY_ORACLE.md).
Toujours `FW112_BOOTED=false`, `NOT_QUALIFIED`, `flash_permission=false`.


## Lot v0.26 — source-first et moteur RISC-V existant (à intégrer dans roadmap)

- [x] Chercher l'IP OSSC v1.12 et le RTL PULPino zéro-riscy avant de produire un nouveau code.
- [x] Comparer `mrve32`, `tinyrv`, PULPino RTL, et I²C OpenCores ; consigner licences et limites ISA.
- [x] Préparer un adaptateur minimal **MRVE32 Rust/ Python → bus Avalon OSSC** sans recopier le moteur CPU.
- [x] Prévenir les accès à une instruction dont la provenance M9K n'est pas certifiée.
- [x] Refuser x16..x31, les opcodes A/F non pris en charge, et toutes les écritures XIP/flash du modèle OSSC.
- [x] Intégrer au monofichier le bouton facultatif **MRVE32 SOURCE** et la commande `--mrve32-crosscheck`.
- [x] Garder les 24 Kio M9K SHA-256 déjà validés, sans fabriquer les 16 Kio absents.
- [x] Tests sur substitut d'API et patcher : **19 tests locaux** ; ancres vérifiées sur main GitHub.
- [ ] Installer et exécuter **mrve32==0.1.1 réel** sur Windows ; identifier tout premier écart ISA/MMIO et comparer au RTL zero-riscy.
- [ ] Vérifier la GUI par double-clic sur Windows 10/11 avec le backend externe installé et sans backend installé.
- [ ] Qualifier le vrai boot 1.12 avec les 16 Kio M9K manquants authentifiés, OSD et périphériques.
- [ ] Exécuter GitHub Actions une fois les jobs/runners accessibles : les échecs précédents surviennent avant les tests.
- [ ] Brancher simulation réelle du frontend FPGA/ADC/HDMI d'après le RTL amont, sans « simuler » arbitrairement les composants.

État : `FW112_BOOTED=false`, `NOT_QUALIFIED`, `flash_permission=false`.

## Statut de publication GitHub v0.26

- Intégration v0.24 + v0.25 + v0.26 : **code et tests publiés**, avec
  réserve que les tests complets sur le monofichier assemblé n'ont pas
  pu être lancés depuis ce client.
- Tests locaux vérifiés dans leurs archives indépendantes : 51 cas
  (7 + 5 v0.24, 15 + 5 v0.25, 19 v0.26).
- La CI GitHub est à vérifier : les runs précédents échouaient
  avant allocation de runner ; ne pas assimiler création de tests à
  validation CI passée.
- Le chemin `0x100fa -> 0x14966` est validé sur le checkpoint M9K,
  mais les octets à `0x14966` ne sont pas reconstruits.
- Moteur MRVE32 : **connexion optionnelle, non validée avec la vraie
  roue Rust**. Les contrôles RV32E et l'accès MMIO restent bloquants
  pour les cas incompatibles.
- Chaine FPGA/ADC/HDMI et vrai menu firmware 1.12 : **non qualifiés**.

Principe de développement : **sources et émulateurs existants d'abord**.
N'inventer aucun modèle lorsque le RTL ou le pilote officiel exact
peut être réutilisé et validé.

## Checkpoint v0.27 — comparaison des écritures MRVE32

- [x] Reproduire le faux positif v0.26 : effet mémoire supplémentaire
  sans différence de PC ni des registres RV32E.
- [x] Instrumenter les fenêtres Avalon existantes et le modèle de référence
  pour capturer uniquement les écritures réellement acceptées.
- [x] Comparer ordre, adresse, largeur et valeur après chaque instruction.
- [x] Ajouter les tests `tests/mrve32_bus_audit/test_bus_audit.py` au CI Linux/Windows.
- [ ] Valider une véritable exécution de `mrve32==0.1.1` sous Windows.
- [ ] Auditer aussi les lectures MMIO et les effets non représentés
  par des écritures (timers, interruptions, état périphérique).
- [ ] Reconstruire `main()` à 0x14966, puis poursuivre le CPU stock 1.12.
- [ ] Valider FPGA/ADC/HDMI et la compatibilité matérielle avant tout flashage.

**Statut : NOT_QUALIFIED / FW112_BOOTED=false /
flash_permission=false.** Les tests locaux du patch valident un moteur
synthétique, pas la roue Rust MRVE32.

## Checkpoint v0.31–v0.32 — audit Avalon et arrêt natif sûr (18 novembre 2026)

- [x] v0.31 : comparer les transactions Avalon `R/W` ordonnées, largeur, adresse et valeur, sans confondre lecture MMIO et fetch d'instruction.
- [x] v0.32 : intercepter les erreurs inopinées de `mrve32.Emulator.step()` et produire un état explicite `BLOCKED` sans compter l'instruction fautive comme retirée.
- [x] v0.32 : étendre les tests synthétiques aux échecs natifs, lectures MMIO rejetées et écriture suivie d'un plantage.
- [x] v0.32 : intégrer la suite `tests/mrve32_ordered_audit` dans les deux jobs Linux/Windows.
- [ ] Exécuter ces tests sur le commit publié : le dernier run v0.31 `44189952219` est arrêté **avant** allocation du runner (`runner_id=0`, `steps=[]`).
- [ ] Exécuter et analyser le vrai paquet Rust `mrve32==0.1.1` sous Windows ; le comportement de ses exceptions n'est pas encore validé.
- [ ] Reconstruire les 16 Kio manquants, franchir `PC=0x14966` sans contenu inventé et co-simuler la chaîne FPGA/ADC/HDMI originale.

La v0.32 est un durcissement du banc, **pas** un nouveau firmware flashable ni une avancée certifiée du boot 1.12.
Rapport : [MRVE32_NATIVE_FAILURE_CI_V32.md](MRVE32_NATIVE_FAILURE_CI_V32.md).

**Toujours : `FW112_BOOTED=false`, `FULL_FPGA_HDMI=false`, `NOT_QUALIFIED`, `flash_permission=false`.**

## v0.33 — preuve croisée des deux blocs M9K manquants (18 novembre 2026)

- [x] Réutiliser le décodeur calibré EP4CE15, les trois contrôles v0.19 et l'oracle masqué v0.21.
- [x] Ajouter `research/ep4ce15_m9k/dual_oracle.py` : reconstruction uniquement si 64 plans attestés sans ambiguïté et sans réemploi de banques physiques.
- [x] Ajouter cinq tests synthétiques de collisions, masques incomplets et contradictions ; les inscrire dans la matrice CI M9K.
- [ ] Obtenir les deux oracles **indépendants** 0x12000/0x14000 et valider leur provenance.
- [ ] Produire et contrôler les deux blocs authentiques ; rejouer le guest au-delà de `0x14966`.
- [ ] Qualifier acquisition TVP7002 / traitement FPGA / transmission IT6613 HDMI par cosimulation et comparaison matérielle.

Voir [M9K_DUAL_ORACLE_V33.md](M9K_DUAL_ORACLE_V33.md). Aucune reconstruction authentique supplémentaire, aucun boot 1.12 complet et aucune permission de flashage ne sont revendiqués.

## v0.34–v0.36 — oracle ELF indépendant et pont numérique FPGA → TVP7002 → IT6613 (18 novembre 2026)

- [x] Vérifier le commit officiel OSSC 1.12 et son Makefile : la génération du `sys_controller.elf`/on-chip RAM HEX est documentée mais ces binaires **ne sont pas présents** dans cette arborescence.
- [x] Ajouter un lecteur ELF RV32E vérifiant deux régions M9K physiques indépendantes avant de constituer un oracle candidat.
- [x] Raccorder le bus Avalon `sc_config` à un témoin de timing numérique, utilisant les champs originaux de `rtl/scanconverter.v` ; produire les broches parallèles IT6613 `R/G/B/HS/VS/DE`.
- [x] Raccorder les échantillons TVP7002 **numériques** et deux stimuli Neo Geo AES 384×264 (24 MHz / 24,167829 MHz), avec capture des périodes de sync et sans prétention analogique.
- [x] Raccorder les deux bancs Verilator **existants** (vrai `tvp7002_frontend` et vrai `scanconverter` avec linebuffer stub) à un orchestrateur JSON fail-closed `tools/validate_video_chain_v36.py` ; leurs stimuli restent indépendants, pas encore cosimulation d'une trame commune.
- [x] Ajouter un banc HDL instanciant le `tvp7002_frontend.v` original, plus les tests Python RV32E/FPGA/ADC/HDMI partiels et leur inscription CI.
- [ ] Disposer d'un ELF 1.12 **compilé indépendamment et authentifié** ; prouver les deux blocs de 8 Kio et franchir `0x14966` avec les vrais octets.
- [ ] Faire réellement tourner l'Icarus testbench et les suites Python (GitHub Actions échoue encore avant affectation des runners).
- [ ] Émuler l'ensemble du RTL FPGA + ligne tampon + PLL et les timings inter-domaines (les équations simplifiées actuelles ne sont pas un vrai simulateur HDL).
- [ ] Confronter le RGBS **analogique** Neo Geo AES aux réponses du TVP7002 réel et au sync separator.
- [ ] Mesurer/valider l'I²C IT6613, l'EDID, les modes vidéo et l'émission HDMI TMDS réelle.
- [ ] Qualifier le firmware 1.12 démarré jusqu'aux menus authentiques, sous Windows, avant toute autorisation matérielle.

Rapport détaillé : [FW112_CPU_ORACLE_FPGA_TVP_IT6613_V36.md](FW112_CPU_ORACLE_FPGA_TVP_IT6613_V36.md).
**Toujours `FW112_BOOTED=false`, `FULL_FPGA_ADC_HDMI=false`, `NOT_QUALIFIED`, `flash_permission=false`.**

## P0 v0.37 — image CPU officielle `bin2hex 4` et solveur M9K (18 novembre 2026)

- [x] Rechercher un ELF/HEX indépendant du build stock 1.12 dans le commit officiel `429b0f7`, les releases et le code GitHub consultés. Aucun binaire exact disponible/identifié.
- [x] Vérifier que `tools/bin2hex.c` local et officiel ont le **même Git blob** `6cee25ec2c1389027ea3be297f817bafb5e4ffa4`.
- [x] Confirmer les deux particularités officielles : **adresses Intel HEX par mots de 4 octets** et **ordre des 4 octets inversé**. Contrôle direct du saut `PC=0x10080` → `:040020000100006F6C`.
- [x] Ajouter à `independent_elf_oracle.py` le support strict `--hex`, contrôles CRC/checksums/adresses, SHA256, limites, masque des octets prouvés et comparaison à au moins deux des trois blocs connus.
- [x] Mesurer une conversion réelle avec le **générateur C officiel** compilé et une entrée synthétique de 40960 octets : 10240 enregistrements, reconstruction exacte. Référence SHA256 et limites dans [P0_M9K_CPU_REFERENCE_V37.md](P0_M9K_CPU_REFERENCE_V37.md).
- [x] Ajouter des tests négatifs et le test de compilation du convertisseur original au répertoire `tests/m9k_independent_elf` (intégrés à la CI M9K).
- [ ] Obtenir l'image RAM **stock 1.12** indépendante, ou une preuve de raccordement des banques dans le routing FPGA EP4CE15.
- [ ] Résoudre les 64 bitplanes des deux plages `0x12000`/`0x14000` sans réutilisation, puis produire et hasher **16 Kio authentiques**.
- [ ] Faire progresser le guest réel au-delà de `PC=0x14966` et confirmer les menus stock 1.12 ; pas de remplissage zéro de la RAM inconnue.
- [ ] Faire tourner les suites sur GitHub Actions dès que les runners sont alloués ; les jobs du dépôt continuent de finir avant lancement des étapes.

**P0 n'est PAS terminé.** `FW112_BOOTED=false`, `RAM_12000_UNRESOLVED`, `RAM_14000_UNRESOLVED`, `flash_permission=false`, `NOT_QUALIFIED`.

## Lot v0.38 — vraie jonction TVP7002 RTL → scanconverter RTL → broches IT6613

- [x] Réemployer les **modules RTL existants** de v1.12 : `rtl/tvp7002_frontend.v`,
  `rtl/scanconverter.v`, `rtl/neogeo_pixel.v`, `rtl/videogen.v` et les
  multiplicateurs originaux plus leur modèle Verilator déjà utilisé.
- [x] Créer `tests/video_integrated_rtl/neoossc_rtl_video_link.sv` : relier les
  sorties RGB et les signaux FE au scanconverter, et enregistrer RGB/HS/VS/DE
  comme dans `rtl/ossc.v` vers les entrées parallèles IT6613.
- [x] Créer le pilote C++ qui vérifie la propagation RGB `34/56/78`, les
  impulsions HS/VS et les dimensions actives sur **deux trames stabilisées**
  du raster numérique AES NTSC 384×264.
- [x] Ajouter `tests/video_integrated_rtl/run_tests.py` utilisant Verilator
  (aucune réécriture en Python du traitement vidéo), avec **le même substitut
  de linebuffer** que le banc officiel de tests du dépôt.
- [x] Imposer ce 4e contrôle au passage global
  `tools/validate_video_chain_v36.py` ; si compilation/RTL échoue,
  jamais `all_digital_checks_passed=true`.
- [ ] **Exécuter réellement** le test connecté sous Verilator et corriger
  les écarts d'horloge/DE. Ni Quartus ni Verilator ne sont accessibles dans
  cette session, et GitHub Actions échoue à l'allocation des runners.
- [ ] Supprimer le bypass `ext_sync_mode` et faire passer les pixels par
  `rtl/linebuf_top.v` et ses véritables primitives dual-port RAM ;
  comparer les latences PCLK_CAP / PCLK_OUT.
- [ ] Ajouter la séparation CSYNC analogique, les coefficients TVP7002 et
  les propriétés du PLL : le scénario actuel injecte HS/VS numériques séparés.
- [ ] Valider l'IT6613 I²C, son hotplug/EDID, la sérialisation TMDS et le
  pixel clock par des traces indépendantes ou des mesures sur carte.

**Limites strictes :** le test raccordé **n'a pas encore passé la CI**,
la sortie testée se limite aux broches **parallèles avant IT6613**,
le firmware CPU 1.12 reste bloqué à `0x14966` tant que les 16 Kio
M9K inconnus ne sont pas prouvés. **NOT_QUALIFIED, flash_permission=false**.

## v0.38 correctif de provenance et statut de la simulation (18 novembre 2026)

- [x] Comparer les ports réels des modules du commit officiel `429b0f7` :
  le RTL NeoOSSC plus récent **n'est pas équivalent** au stock 1.12.
- [x] Réunir les 7 modules originaux sous `reference112/rtl/` ;
  vérifier que chacun possède exactement le même **Git blob SHA** que
  `marqs85/ossc` à ce commit (7 comparaisons conformes).
- [x] Corriger le montage `neoossc_rtl_video_link.sv` : pas de ports
  Lumacode/masque additionnels ; modules stock v1.12 seulement.
- [x] Le pilote Verilator vérifie désormais la provenance de ces 7 sources
  avant la compilation, y compris lorsqu'il est lancé hors CI.
- [x] Vérifier que les 35 ports du TVP7002 et les 55 ports du scanconverter
  sont tous connectés sans doublon, et ajouter un test statique pérenne.
- [x] Corriger une hypothèse erronée du test de sortie : en
  `ext_sync_mode=1`, le registre `dst_fid` du RTL officiel n'est pas
  initialisé par `ext_frame_change_i`. Le test accepte les deux largeurs
  de VS découlant des deux phases possibles, sans qualifier la phase.
- [x] Corriger le schéma du rapport de passage global à 4 contrôles.
- [ ] Faire réellement tourner la compilation Verilator et ses checks,
  puis remplacer les assertions de phase initiale par des observations
  sur la séquence réelle ; GitHub Actions n'a toujours pas de runner.
- [ ] Remplacer le stub `linebuf_top` par une mémoire double-port
  comportementale compatible avec les paramètres de l'IP Cyclone IV,
  puis raccorder `ext_sync_mode=0`.
- [ ] Vérifier PLL et synchronisation RGBS analogique TVP7002, puis
  registres/entrée HDMI IT6613 et TMDS avec traces de référence.
- [ ] Trouver une image stock CPU 1.12 indépendante et prouver les
  16 Kio M9K manquants avant de reprendre `PC=0x14966`.

Référence : [VIDEO_RTL_STOCK112_V38.md](VIDEO_RTL_STOCK112_V38.md).
**Toujours NOT_QUALIFIED, FW112_BOOTED=false, flash_permission=false.**

## Processus permanent — synchronisation GitHub (18 novembre 2026)

- [x] Publier sur `main` la discipline de reprise, tests, commits et preuves
  sous [GITHUB_CHECKPOINT_POLICY.md](GITHUB_CHECKPOINT_POLICY.md).
- [x] Corriger la CI Icarus stock 1.12 : compiler uniquement
  `reference112/rtl/tvp7002_frontend.v`, avec les ports de la version 1.12.
- [x] Ajouter une régression statique au contrôle de provenance
  `tests/video_integrated_rtl/test_vendor_fidelity.py` pour détecter un
  retour accidentel au RTL NeoOSSC modifié dans le banc Icarus.
- [ ] Obtenir un résultat **réellement exécuté** Icarus et Verilator, en
  distinguant code synthétisé, simulation numérique et mesure physique.
- [ ] Certifier les 16 Kio de RAM M9K manquants ; seulement ensuite
  poursuivre l'exécution CPU stock au-delà de `PC=0x14966`.
- [ ] Remplacer le tampon vidéo stubé, vérifier les conditions analogiques
  TVP7002 puis la sortie HDMI IT6613 et ses timings.

Chaque lot suivant devra aussi mettre à jour ce fichier et le README,
avec SHA du commit et statut de test avéré. Ni les simples fichiers créés
ni un GitHub Actions `runner_id=0` ne constituent un essai réussi.

**État global inchangé : NOT_QUALIFIED, FW112_BOOTED=false, flash_permission=false.**

## v0.39 — vrai wrapper mémoire stock 1.12, modèle test limité (18 novembre 2026)

- [x] Chercher puis copier le **vrai** `rtl/linebuf.v` du commit officiel
  `429b0f7` en `reference112/rtl/linebuf.v`, identifiant de blob contrôlé.
- [x] Étendre le test SHA de provenance de **7 à 8** modules exacts 1.12,
  sans convertir les retours chariot avant hachage.
- [x] Prévoir un modèle `altsyncram` de laboratoire limité à l'IP stock
  `4096×24`, dual-clock et lecture enregistrée ; pas de prétention à la
  fidélité Intel/Quartus.
- [x] Créer un test Icarus du wrapper original vérifiant deux pixels,
  lecture à deux cycles, maintien `clocken` et inhibition `wren`.
- [x] Inscrire la simulation et son contrôle de source dans GitHub Actions.
- [ ] Exécuter Icarus **effectivement** et consigner des résultats (les
  jobs Actions précédents restent bloqués avant allocation des runners).
- [ ] Raccorder `USE_LINEBUF=1` au Verilator intégré en faisant réellement
  passer RGB par `linebuf_top.v`, sans l'actuel bypass `ext_sync_mode`.
- [ ] Comparer aux IP `altera_mf` officielles Intel, vérifier
  lecture/écriture inter-domaines, collisions et timing de sortie.
- [ ] Terminer la référence indépendante M9K CPU `0x12000` et `0x14000`
  et franchir `PC=0x14966` seulement avec les octets authentiques.

Détails : [LINEBUF_STOCK112_V39.md](LINEBUF_STOCK112_V39.md).
**NOT_QUALIFIED ; FW112_BOOTED=false ; flash_permission=false.**

## Lot v0.40 — raccordement RTL du linebuffer stock 1.12 (18 novembre 2026)

- [x] Ajouter `USE_LINEBUF` au banc intégré, de manière **opt-in**.
  `USE_LINEBUF=1` sélectionne le `scanconverter` stock en
  `ext_sync_mode=0`, `lb_enable=1`.
- [x] Compiler la chaîne réelle `reference112/rtl/{tvp7002_frontend,
  scanconverter,linebuf_top,linebuf}.v` avec la simulation TEST-ONLY
  `altsyncram_linebuf_behavior.sv`.
- [x] Annuler les trois RGB de contournement en mode RAM ; ajouter une
  sonde de l'écriture `linebuf_wren` du module stock non modifié.
- [x] Créer le test C++ `test_linebuf_connected.cpp` (4 trames de
  stabilisation, 3 trames observées, fenêtres TVP, écritures RAM,
  320×224 pixels RGB sortants et comptage d'anomalies).
- [x] Étendre `tests/video_integrated_rtl/test_vendor_fidelity.py`
  pour empêcher un contournement silencieux de la RAM.
- [x] Étendre le contrôleur global à **5 étapes** : le mode `--linebuf`
  doit réussir pour accepter le contrôle numérique. Ajouter des tests
  synthétiques où le bypass réussit mais la RAM échoue.
- [x] Mettre à jour GitHub Actions et prévoir l'archivage du rapport
  `video_chain_v40_ci.json` même après l'échec d'une étape réelle.
- [ ] **Exécuter réellement** Verilator (absent ici ; jobs GitHub Actions
  arrêtés avant exécution). Corriger latences, resynchronisation,
  tests de rendu et toute erreur de compilation détectée.
- [ ] Confronter le modèle RAM de laboratoire à la simulation officielle
  Intel `altera_mf` et aux mesures Cyclone IV.
- [ ] Simuler deux domaines d'horloge PCLK indépendants, toutes les phases
  NTSC/PAL et les cas de synchronisation AES atypiques.
- [ ] Trouver une référence stock 1.12 indépendante et reconstruire les
  **16 Kio** CPU M9K manquants ; aucun octet CPU nouveau n'est démontré.

Voir [VIDEO_RTL_LINEBUF_STOCK112_V40.md](VIDEO_RTL_LINEBUF_STOCK112_V40.md).
**Ne rien flasher — NOT_QUALIFIED / FW112_BOOTED=false /
flash_permission=false.**

## Lot v0.41 — intégrité RGB variable et 6e étape obligatoire (18 novembre 2026)

- [x] Conserver le chemin stock 1.12 et le banc monochrome constant
  de v0.40 pour une régression indépendante.
- [x] Introduire `test_linebuf_gradient.cpp` avec stimulus
  de couleurs coordonnées : `R=(3x+7y)&255`,
  `G=(x+5y+37)&255`, `B=(11x+13y+101)&255`.
- [x] Contrôler sur trois trames après quatre trames d'établissement :
  frontend `DE`, `linebuf_wren` **réel**, pixels actifs, valeurs RGB
  autorisées et au moins 1 024 couleurs distinctes.
- [x] Ajouter le mode `--linebuf --gradient` au banc et refuser
  explicitement `--gradient` sans RAM authentique simulée.
- [x] Faire passer le contrôleur global de cinq à **six étapes**,
  incluant le témoin couleur variable obligatoire.
- [x] Ajouter des régressions synthétiques où le témoin de couleur
  variable échoue après une réussite du témoin monochrome :
  le résultat global doit rester un échec.
- [x] Actualiser GitHub Actions pour appeler les six étapes et
  conserver leur rapport v0.41.
- [ ] Exécuter **réellement** le banc Verilator et corriger les erreurs
  de compilation/synchronisation/pixels révélées.
- [ ] Comparer les pixels sortants avec leurs coordonnées exactes
  et qualifier les délais de capture/lecture, pas seulement
  leur présence dans la palette source.
- [ ] Émuler les domaines d'horloge distincts et comparer aux IP
  Intel `altera_mf` d'origine ; vérifier pertes de synchronisation AES.
- [ ] Obtenir un oracle CPU 1.12 indépendant avant de présenter
  les 16 Kio de RAM M9K comme authentiques, puis avancer après
  `PC=0x14966`.

Détails : [VIDEO_RTL_LINEBUF_STOCK112_V41.md](VIDEO_RTL_LINEBUF_STOCK112_V41.md).
**NOT_QUALIFIED / FW112_BOOTED=false / flash_permission=false.**

## Lot v0.42 — oracle spatial par coordonnées RGB réversibles (18 novembre 2026)

- [x] Ajouter le codage RGB24 **bijectif** pour chaque source
  `(x,y)` de 384×264 et la détection indépendante d'un pixel invalidé.
- [x] Ajouter `coordinate_oracle.h`, contrôle des décalages
  `(dx,dy)` depuis les coordonnées `scanconverter`
  sur la même phase que `RGB/DE`, minimum de 50 000 positions
  distinctes et seuil de cohérence de 99,5 % pour les pixels intérieurs.
- [x] Compiler et **exécuter réellement** le test autonome
  `test_coordinate_oracle.cpp` sous g++ 14.2.0 :
  **PASS synthétique**, 101 376 coordonnées source sans collision,
  71 680 pixels uniques/échantillons, 5 cas négatifs rejetés.
- [x] Publier le journal réel sous
  `validation/video_spatial_v42/NATIVE_SYNTHETIC_CHECKER_RUN.txt`.
- [x] Exposer `it_x/it_y` depuis les sorties authentiques
  `xpos_o/ypos_o` du `scanconverter` stock sans modifier
  les fichiers RTL officiels.
- [x] Ajouter le mode `--linebuf --spatial`, le moteur
  `test_linebuf_spatial.cpp`, son contrôle de provenance
  et les tests de refus du bypass.
- [x] Étendre le contrôleur à **7 étapes** et les régressions
  synthétiques qui bloquent le passage global si l'étape spatiale échoue.
- [x] Inscrire le test natif C++ dans GitHub Actions et prévoir
  l'artefact de rapport `video_chain_v42_ci.json`.
- [ ] Obtenir **le vrai PASS ou FAIL Verilator** du mode spatial
  sur les fichiers RTL stock : non exécuté à ce checkpoint.
- [ ] Réduire les tolérances de décalage après les premières traces
  HDL, qualifier les pixels de bord et les deux horloges distinctes.
- [ ] Confronter le modèle double-port avec le `altera_mf`
  officiel et les contraintes de synchronisation TVP/IT6613.
- [ ] Trouver un oracle firmware indépendant pour les 16 Kio
  M9K manquants et reprendre l'exécution bloquée à
  `PC=0x14966` sans inventer d'octets.

Détails : [VIDEO_RTL_LINEBUF_STOCK112_V42.md](VIDEO_RTL_LINEBUF_STOCK112_V42.md).
**NOT_QUALIFIED / FW112_BOOTED=false / flash_permission=false.**

## v0.43 — oracle spatial sans phase inventée et par trame (18 novembre 2026)

- [x] Auditer les seuils v0.42 et constater qu'un décalage
  `32..80` pixels et `99,5 %` de cohérence provenaient d'un
  **test synthétique**, pas de mesures sur le RTL officiel.
- [x] Remplacer le décalage imposé par une **phase mesurée**
  à partir de l'échantillonnage réellement observé.
- [x] Exiger **100 % des pixels intérieurs** sur une translation
  spatiale unique, sans marge tolérant un pixel invalide.
- [x] Compter par trame les entrées et coordonnées source/sortie
  uniques et refuser les doublons, trames perdues et répétées.
- [x] Raccorder le numéro des trois trames observées au
  `test_linebuf_spatial.cpp`, avec compteurs d'anomalies.
- [x] Exécuter réellement sous **g++ 14.2.0** un test autonome
  avec décalage alternatif `dx=28`, RGB décodable mais erroné,
  trames répétées et dérive d'un pixel ; **PASS synthétique**.
- [x] Ajouter un job GitHub Actions `spatial-native` isolé de
  l'installation de Verilator/PyPI.
- [x] Enregistrer la preuve dans
  `validation/video_spatial_v43/NATIVE_STRICT_ORACLE_RUN.txt`
  et le rapport `docs/VIDEO_SPATIAL_ORACLE_V43.md`.
- [ ] Réaliser le **vrai** test `--linebuf --spatial` avec
  Verilator sur les fichiers officiels 1.12 et capturer les traces.
- [ ] Définir les limites exactes des trames à partir des transitions
  VSYNC réelles et qualifier les pixels proches des bords.
- [ ] Valider la mémoire `altera_mf` et l'interaction entre
  les domaines d'horloge `PCLK_CAP/PCLK_OUT`.
- [ ] Reconstituer les deux blocs CPU M9K manquants
  uniquement grâce à une image officielle indépendante.

**Statut : NOT_QUALIFIED / FW112_BOOTED=false /
flash_permission=false.**

## Lot v0.44 — trames complètes identifiées sur les sorties (18 novembre 2026)

- [x] Vérifier le RTL officiel `scanconverter.v` : `DE`, `xpos_o`,
  `ypos_o` traversent un pipeline ; **un numéro de trame déduit
  de `n/FRAME` à l'entrée n'est pas un oracle valable**.
- [x] Implémenter `output_frame_capture.h` : début de trame
  `DE=1,x=0,y=0`, trames uniquement complètes, coordonnées
  strictement ordonnées, détection de pixels actifs hors raster
  et observation des fronts `it_vs`.
- [x] Raccorder `test_linebuf_spatial.cpp` à l'observateur de
  sortie : 4 trames d'établissement + 5 trames d'entrée pour
  permettre la capture de **3 trames complètes de sortie**.
- [x] Refuser automatiquement les coordonnées en désordre, un
  pixel manquant, des pixels supplémentaires, une dérive RGB
  et une trame observée manquante (essais négatifs natifs).
- [x] Exécuter le test natif réel : **PASS** `g++ 14.2.0`,
  3 trames, 215 040 pixels, 130 pixels partiels ignorés,
  3 fronts VSYNC simulés.
- [x] Calculer et confronter les SHA Git des trois sources
  utilisées pour le test C++ aux blobs de `main`.
- [x] Réparer les tests Python de provenance contradictoires :
  l'ancien test v0.42 imposait encore `99,5 %` tandis que
  la protection v0.43 interdisait ce même critère.
- [x] Étendre le job autonome `spatial-native` à l'exécution
  du nouveau test `test_output_frame_capture.cpp` sans PyPI
  ni Verilator, et exposer l'origine des trames dans le rapport.
- [x] Publier le [rapport v0.44](VIDEO_OUTPUT_FRAME_V44.md) et
  [journal réel](../validation/video_spatial_v44/NATIVE_OUTPUT_FRAME_CAPTURE_RUN.txt).
- [ ] **Exécuter réellement le RTL stock** avec Verilator :
  observer les coordonnées x/y au premier pixel DE et ajuster
  l'observateur uniquement selon les traces authentiques.
- [ ] Valider la synchronisation H/V, les pixels de bord,
  l'absence de pertes avec `PCLK_CAP` et `PCLK_OUT` différents
  et la RAM Intel `altera_mf`.
- [ ] Reconstituer les deux blocs M9K CPU manquants (16 Kio)
  et poursuivre le boot original 1.12 sans octets inventés.

**Non qualifié : `NOT_QUALIFIED`, `FW112_BOOTED=false`,
`flash_permission=false`.**

## Lot v0.45 — deux PCLK numériques séparées, RTL stock et oracle CPU (18 novembre 2026)

- [x] Vérifier le HEAD `main` et l'échec pré-runner de GitHub Actions.
- [x] Démontrer que `verilator` et `iverilog` ne sont pas
  installés ici ; DNS Debian inaccessible et téléchargement
  du paquet Verilator 5.032-1+b2 non abouti.
- [x] Relancer **réellement** le workflow GitHub (tentative 2) :
  retour API positif, mais exécution encore **nulle**
  (`runner_id=0`, `steps=[]`), aucun test RTL exécuté.
- [x] Ajouter l'entrée `clk_out` et le paramètre
  `SEPARATE_CLOCKS` dans le **top de banc**, sans
  toucher au Verilog officiel v1.12.
- [x] Séparer `PCLK_CAP_i=clk` et
  `PCLK_OUT_i=pclk_output` vers le `scanconverter`
  et le tampon de lignes, avec sortie RGB/DE
  enregistrée sur `pclk_output`.
- [x] Construire `dual_clock_schedule.h` et
  `test_linebuf_dualclock.cpp` : fronts horodatés dans
  `VerilatedContext`, phase 100/400, diagnostic
  de glissement 401/400, refus des coïncidences.
- [x] Reprendre **le même planificateur C++** dans
  `test_dual_clock_schedule.cpp`, le compiler et
  l'exécuter réellement avec g++ 14.2.0 : **PASS
  synthétique** 1000/1000 fronts, glissement à 998 fronts
  et 2 coïncidences détectées.
- [x] Contrôler les SHA Git des deux sources C++
  réellement exécutées contre les blobs GitHub.
- [x] Ajouter une **8e étape numérique** obligatoire
  (`--linebuf --dual-clock`) et le test synthétique
  de refus de succès si cette étape échoue.
- [x] Ajouter le test natif au job `spatial-native`.
- [x] Revérifier le Git tree officiel
  `marqs85/ossc v1.12 @ 429b0f7` :
  344 entrées, pas d'ELF/HEX CPU compilé ;
  les branches `dmi_jtag`, `flash_imem`, v1.12
  et v1.11 contrôlées, sans artefact exact.
- [x] Consigner les preuves dans
  [VIDEO_DUAL_PCLK_STOCK112_V45.md](VIDEO_DUAL_PCLK_STOCK112_V45.md),
  [journal g++](../validation/video_spatial_v45/NATIVE_DUAL_PCLK_SCHEDULER_RUN.txt)
  et [audit CPU](../validation/m9k_v45/official_112_cpu_oracle_source_audit.json).
- [ ] Exécuter **réellement** l'étape Verilator
  de la RAM à PCLK distinctes et produire une trace
  numérique indépendante ; les 8 étapes ne sont
  **pas** qualifiées à ce stade.
- [ ] Comparer les deux fréquences sous vrai RTL,
  contrôler les collisions à l'aide du modèle
  Intel `altera_mf` et les tolérances d'une vraie
  synchro RGBS AES.
- [ ] Trouver une compilation `v1.12` ou extraction
  physique **indépendante** de deux blocs CPU M9K
  `0x12000/0x14000`; ne jamais les remplir
  avec des octets inventés.
- [ ] Dépasser le PC invité `0x14966`
  avec preuve et seulement après reprendre le
  boot complet / les menus 1.12 et l'IT6613 TMDS.

**NOT_QUALIFIED — FW112_BOOTED=false — flash_permission=false.**

## Lot v0.46 — balayage des deux PCLK, correction des tests de provenance (19 novembre 2026)

**Blocage suivi : [GitHub issue #2 — allocation des runners et exécution réelle Verilator](https://github.com/nic034/neoossc/issues/2).**


- [x] Vérifier le dernier `main`, le moteur Verilator GitHub
  et la distribution binaire PyPI correspondante.
- [x] Détecter **deux assertions obsolètes** qui rendaient la
  compilation RTL impossible dès `test_vendor_fidelity.py`,
  puis corriger ces assertions.
- [x] Partager un constructeur de planification avec
  `out_phase` contrôlable (1..399) et refus des tailles nulles,
  de période nulle ou du débordement de l'horloge simulée.
- [x] Tester réellement sous g++ sept phases numériques,
  1000 fronts capture et sortie par phase, et cinq cas négatifs
  avec résultat **PASS synthétique**.
- [x] Vérifier les hashes Git des deux fichiers C++ exécutés.
- [x] Étendre `test_linebuf_dualclock.cpp` à
  `--phase-units` et `run_tests.py` à `--phase-sweep`.
- [x] Faire de **sept phases sur un seul build RTL** une
  condition de l'**étape 8** : non-exécution ou une
  seule phase en échec = validation globale refusée.
- [x] Mettre à jour les tests de blocage, les assertions
  de provenance, le workflow et le rapport v0.46.
- [x] Conserver les données de preuve dans
  [VIDEO_DUAL_PCLK_STOCK112_V46.md](VIDEO_DUAL_PCLK_STOCK112_V46.md)
  et [journal d'exécution](../validation/video_spatial_v46/NATIVE_PHASE_SWEEP_RUN.txt).
- [ ] **Faire réellement tourner Verilator** : bloqué ici
  par l'absence d'exécutable et l'échec de téléchargement.
  Sur GitHub Actions, tous les jobs observés sont encore
  sans runner et sans étape exécutée ; ne pas déduire
  que l'OSSC passe les tests.
- [ ] Examiner les annotations/actions du compte et la
  possibilité d'un runner opérationnel, sans changer la
  visibilité du dépôt privé par défaut.
- [ ] Tester les deux fréquences distinctes avec un modèle
  mémoire Intel plus fidèle et capturer les premières traces
  numériques CAP/OUT/DE/RGB de la ROM originale.
- [ ] Pour le CPU, poursuivre la reconstruction des
  **16 Kio M9K** à `0x12000` et `0x14000`
  uniquement depuis une preuve indépendante.

**Statut : NOT_QUALIFIED ; FW112_BOOTED=false ; flash_permission=false.**

## Lot v0.47 — compteurs PCLK_CAP corrigés et porte RTL à durée suffisante (20 novembre 2026)

- [x] Vérifier `main` et l'état de l'issue P0 des runners
  avant d'intervenir sur les sources existantes.
- [x] Auditer `test_linebuf_dualclock.cpp` et identifier
  le comptage incorrect de `fe_de` et `lb_write_event`
  sur **PCLK_OUT** au lieu de **PCLK_CAP**.
- [x] Implémenter et raccorder le `CaptureDomainWitness`
  partagé : DE frontend et écritures ligne sur les seuls
  fronts CAP, DE de sortie sur les seuls fronts OUT.
- [x] Exécuter sous **g++ 14.2.0** un test natif réel sur
  3 fréquences de sortie, avec contrôle du warmup et
  tests négatifs de seuils : **PASS synthétique**.
- [x] Vérifier par SHA Git les deux sources C++ exécutées
  contre les blobs publiés sur `main`.
- [x] Ajouter au job `spatial-native` le test C++
  `test_capture_domain_witness.cpp`.
- [x] Ajouter un test de provenance qui recherche
  `witness.capture_rising` exclusivement dans la branche
  CAP du vrai pilote et interdit les lectures CAP depuis OUT.
- [x] Corriger le délai de l'étape de compilation et
  balayage à **1200 s**, distinct du délai normal **300 s**,
  et imposer un refus d'exécution si le balayage expire.
- [x] Écrire les tests d'acceptation et d'expiration du
  délai dans la suite d'orchestration à huit étapes.
- [x] Publier [rapport v0.47](VIDEO_CLOCK_DOMAIN_WITNESS_V47.md)
  et [résultat natif](../validation/video_spatial_v47/NATIVE_CAPTURE_DOMAIN_WITNESS_RUN.txt).
- [ ] Obtenir **une simulation Verilator réellement exécutée**
  des fichiers RTL 1.12, puis qualifier la lecture/écriture
  ligne avec deux PCLK et une mémoire Intel fidèle.
- [ ] Lire les annotations du compte GitHub concernant
  [l'issue #2](https://github.com/nic034/neoossc/issues/2)
  pour déterminer la cause de l'absence des runners.
- [ ] Retrouver une source indépendante authentifiée des
  **16 Kio de programme M9K CPU manquants**, sans
  remplissage arbitraire des banques `0x12000`/`0x14000`.

**Toujours : `NOT_QUALIFIED` ; `FW112_BOOTED=false` ;
`flash_permission=false`.**

## Lot v0.48 — impulsions CAP/OUT complètes, contrôle réel du moteur de banc (20 novembre 2026)

- [x] Reprendre le dernier `main` et consulter le dernier
  workflow GitHub avant toute modification.
- [x] Constater et documenter le défaut : montées/descentes
  PCLK simulées au même horodatage (durée haute nulle).
- [x] Écrire `dual_clock_waveform.h` pour ordonner les
  fronts montants et descendants indépendants, avec
  largeur d'impulsion positive ; pas de nouvelle logique Verilog.
- [x] Tester réellement le planificateur C++ en natif :
  **sept phases**, montées/descentes équilibrées,
  variation 400/401/200, six scénarios invalides et
  deux coïncidences de fronts montants détectées.
- [x] Calculer et confronter les SHA Git des deux fichiers
  réellement compilés aux blobs du dépôt.
- [x] Raccorder le vrai pilote Verilator
  `test_linebuf_dualclock.cpp` à ces transitions
  complètes et refuser les horloges laissées hautes.
- [x] Maintenir la lecture des témoins TVP/écriture RAM
  seulement sur PCLK_CAP ; lecture RGB/DE/X/Y seulement
  sur PCLK_OUT.
- [x] Ajouter un test C++ natif au job
  `spatial-native`, ainsi que des assertions de source
  empêchant la réintroduction d'impulsions nulles.
- [x] Mettre à jour le schéma du validateur et les
  tests de non-régression en mode strict :
  `NEOOSSC_V48_EIGHT_STAGE_FINITE_PCLK_WAVEFORM_VALIDATION`.
- [x] Publier [rapport v0.48](VIDEO_TWO_CLOCK_WAVEFORM_V48.md)
  et [résultat C++](../validation/video_spatial_v48/NATIVE_FINITE_DUTY_WAVEFORM_RUN.txt).
- [ ] **Exécuter le véritable RTL stock 1.12 avec Verilator.**
  Aucun succès RTL revendiqué ; CI toujours sans runner.
- [ ] Relier le simulateur `altera_mf` officiel et
  mesurer les conflits de lecture/écriture entre
  CAP et OUT.
- [ ] Apporter un oracle CPU 1.12 **indépendant et
  authentique** pour les deux blocs M9K manquants ;
  exécuter le CPU au-delà de `PC=0x14966`.

**NOT_QUALIFIED ; FW112_BOOTED=false ; flash_permission=false.**

## Lot v0.49 — setup vidéo TVP de 200 ticks avant PCLK_CAP (20 novembre 2026)

- [x] Reprendre `main` après v0.48 et vérifier les sources officielles
  OSSC 1.12 sans recopier le Verilog à partir de zéro.
- [x] Détecter le défaut : pixels RGB et impulsions HS/VS modifiés
  **au même front montant que la capture**, temps d'établissement nul.
- [x] Ajouter `capture_input_setup.h` réutilisant les
  horloges complètes et l'encodage spatial existants.
- [x] Préparer RGB/HS/VS au **front descendant CAP précédent**,
  vérifier 200 ticks exacts avant tout front montant suivant ;
  exclure le premier front de démarrage de la qualification.
- [x] Raccorder `test_linebuf_dualclock.cpp` au générateur
  et refuser une entrée non préparée, hors ordre ou trop tardive.
- [x] Exécuter **réellement g++** : 7 phases × 999 échantillons
  préparés = **6 993 échantillons qualifiés**, PASS ;
  rejets des cas défectueux du test natif.
- [x] Recompiler le test natif v0.48 de largeur d'impulsion et
  vérifier l'absence de régression (PASS).
- [x] Comparer les SHA Git exacts des quatre fichiers utilisés
  pour ces tests aux blobs de `main`.
- [x] Étendre la provenance du pilote pour empêcher une
  modification des entrées TVP sur les fronts montants CAP.
- [x] Ajouter le nouveau test C++ natif dans `spatial-native`
  et l'indicateur `tvp_cap_input_setup_verified_rtl`
  à la huitième étape Verilator fail-closed.
- [x] Publier le [rapport v0.49](VIDEO_CAPTURE_SETUP_V49.md)
  et le [journal réel](../validation/video_spatial_v49/NATIVE_CAPTURE_SETUP_RUN.txt).
- [ ] Exécuter l'étape Verilator du **RTL original** pour
  vérifier la propagation CAP → `linebuf_top` → OUT :
  ni test natif, ni assertion statique ne suffisent.
- [ ] Débloquer l'attribution des runners GitHub (issue
  [#2](https://github.com/nic034/neoossc/issues/2))
  et collecter de vrais logs/artefacts RTL.
- [ ] Authentifier indépendamment les 16 Kio M9K RV32E
  manquants à `0x12000` et `0x14000`, sans octet inventé.

**Statut inchangé : NOT_QUALIFIED ; FW112_BOOTED=false ;
flash_permission=false.**

## 21 novembre 2026 — tentative Verilator OSSC 1.12 et collecte de premiers écarts

- [x] Vérifier le dernier `main` (ne pas repartir d'un prototype
  isolé) et les sources existantes du RTL officiel stock 1.12.
- [x] **Tenter réellement** `verilator --version`,
  `iverilog -V` et `python -m verilator --version` :
  commandes absentes ; `apt-cache policy verilator` ne fournit
  aucun paquet local ; récupération externe bloquée par DNS.
- [x] Relancer réellement le job GitHub Actions
  `spatial-native` sur le
  [run 44878740634](https://github.com/nic034/neoossc/actions/runs/44878740634),
  tentative 2 : **échec avant runner** (`runner_id=0`,
  `steps=[]`). Aucun RTL compilé.
- [x] Ajouter `video_first_diff_trace.h` et sa suite
  `test_video_first_diff_trace.cpp`, avec premiers échantillons
  RGB/HS/VS/DE, écritures linebuffer PCLK_CAP, transitions
  synchro et anomalies candidats RGB et x/y.
- [x] Exécuter **réellement sous g++** le test autonome,
  positif/négatif synthétique : **PASS** ;
  SHA Git des trois fichiers exécutés identiques
  aux sources publiées.
- [x] Raccorder le collecteur au pilote stock
  `test_linebuf_dualclock.cpp`, sans modifier
  les fichiers Verilog d'origine.
- [x] Ajouter `--diagnostic-dir` au runner et conserver
  `verilator_build.log` puis les sept
  `phase_NNN.log`, y compris lors d'un échec.
- [x] Faire du répertoire de traces une preuve obligatoire
  pour une validation numérique réclamant ce diagnostic :
  ne jamais faire passer la porte si l'un des sept fichiers
  manque ou si le résumé + PASS du pilote manquent.
- [x] Ajouter le test natif à `spatial-native` et
  les logs par phase à l'artefact GitHub Actions.
- [x] Consigner [la tentative exacte](../validation/video_spatial_v50/ACTUAL_ATTEMPT_AND_NATIVE_TRACE_RUN.txt)
  et [le rapport technique](VIDEO_FIRST_RTL_DIFFERENCES_V50.md).
- [ ] **Exécuter Verilator avec un runner disponible** et
  obtenir réellement le CSV/journal des phases :
  **aucun écart RGB/HS/VS/RAM réel n'est encore mesuré**.
- [ ] Comparer les premiers événements RGB/HS/VS/DE
  et les écritures RAM ; exporter aussi l'activité
  de lecture d'Intel `linebuf` sans inventer d'adresse.
- [ ] Ne considérer le modèle Intel `altera_mf`,
  la synchro Neo Geo AES, la TVP7002 analogique et
  l'IT6613 HDMI qualifiés qu'après simulations
  et mesures physiques authentiques.
- [ ] Reprendre le CPU stock 1.12 quand un oracle
  indépendant exact des 16 Kio M9K manquants
  sera accessible ; pas de remplissage arbitraire.

**Dernier verdict : RTL réel NON EXÉCUTÉ, écarts
stock NON MESURÉS. Tests C++ synthétiques PASS ;
`NOT_QUALIFIED`, `flash_permission=false`.**
