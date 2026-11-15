# Plan d'action actif — banc NeoOSSC / OSSC Classic PCB 1.8 / stock 1.12-aud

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
