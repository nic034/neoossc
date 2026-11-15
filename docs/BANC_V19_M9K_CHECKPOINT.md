# Checkpoint M9K EP4CE15 — cartographie acquise, reconstruction CPU partielle

15 novembre 2026. Périmètre : OSSC Bitfunx PCB 1.8 / firmware officiel 1.12-aud.

## Preuves nouvelles

- Quartus II Web **13.0.1 Build 232 SP1** exécuté localement ; support Cyclone IV E.
- Projet de sondes **EP4CE15E22C8**, **56 M9K utilisés sur 56**. Le fitter place
  les mémoires aux colonnes **X13/X25**, rangées **Y1..Y28**.
- Mode sondé : **single-port 4×2048**. Les banques ont des enables d'écriture
  distincts afin de ne pas être fusionnées par la synthèse.
- Un seul fit, suivi de `update_mif` et assemblage pour les contenus : zéro,
  tous-uns, **19 plans d'index**, **16 motifs aléatoires réservés au contrôle**.
- La région RBF non compressée commence à **9467** et contient **1966×255**
  octets, exactement la géométrie CRC retrouvée dans le JIC.
- **458752 bits logiques**, **458752 cellules acceptées**, **0 manquant**,
  **0 ambigu**. Les 4096 cellules supplémentaires détectées par le différentiel
  ne passent pas les oracles. Aucun test physique ou flashage n'est impliqué.

Carte binaire : `validation/m9k_v19/calibration/physical_bits.u32le.xz` et
`zero_polarity.bits.xz`. Le rapport contient les SHA256 décompressés, les sites
physiques et les empreintes des 37 RBF de sonde. Les outils acceptent aussi les
versions décompressées produites par `learn.py`.

## Reconstruction du contenu du JIC

Le mode 4×2048 calibré permet de lire les 56 banques physiques. Le regroupement
CPU ne suit pas des nibbles consécutifs : il faut réassembler les plans de bits.

1. Les vecteurs et le startup du source officiel permettent d'identifier huit
   banques et de reconstruire un candidat **8192 octets à 0x10000**. Les huit
   dernières permutations ont été conservées dans le rapport d'exploration ;
   les candidats incompatibles présentent notamment des registres RV32E illégaux
   ou des adresses BSS hors RAM. Le candidat retenu donne BSS **0x19584..0x19f2c**.
2. La table `video_modes_plm_default` recompilée séparément fournit un oracle
   de **1892 octets identiques**, et identifie les 32 plans d'un autre bloc.
3. Les libellés de menus du source donnent un troisième bloc. Les pointeurs
   de descripteurs du HAL et la jonction des chaînes entre blocs recoupent les
   adresses **0x16000** et **0x18000**. Le dernier octet non nul du bloc de données
   est à 0x1957f, cohérent avec le BSS commençant à 0x19584.

### Couverture actuelle

| Intervalle CPU | État |
|---|---|
| 0x10000..0x11fff | Bloc candidat extrait ; vecteurs/startup et flot initial recoupés |
| 0x12000..0x15fff | **Non reconstruits**, ne pas remplir artificiellement de zéros |
| 0x16000..0x17fff | Bloc extrait, table vidéo et pointeurs recoupés |
| 0x18000..0x19fff | Bloc extrait, menus/données et frontière BSS recoupés |
| 0x1a000..0x1a3ff | Non certifié comme contenu initial ; certaines écritures de pile sont produites par le guest |

Avec uniquement les trois plages connues, le CPU invité retire **1903 instructions**
et s'arrête à **PC 0x103ee**, sur la lecture **flash_control 0x20108** non modélisée.
Le rapport conserve `firmware_1_12_booted=false`. Cette exécution partielle ne
valide ni la totalité du programme, ni les menus, ni le pipeline vidéo.

## Code de référence trouvé sur GitHub

| Projet | Usage pertinent | Limite |
|---|---|---|
| [PULPino / zero-riscy officiel](https://github.com/marqs85/pulpino_qsys/tree/dfb0af0ed3b4e9e72e444eba2b1c149b5adad2cc) | RTL exact épinglé par OSSC 1.12, référence du cœur et des CSR | Pas un émulateur complet de la carte OSSC |
| [Spike](https://github.com/riscv-software-src/riscv-isa-sim) | Oracle ISA incluant RV32E ; candidat pour comparaison d'instructions | Pas les périphériques OSSC ; extensions et ancien comportement PULP à vérifier |
| [rv32emu](https://github.com/sysprog21/rv32emu) | Moteur RV32I[MAFC] à étudier | RV32E exact non établi dans cette revue ; ne pas le traiter comme remplacement validé |
| Mistral / Cyclone_CRAM_Mapper | Algorithmes de configuration et méthode de sondes, références du lot v0.18 | Cartographie EP4CE15 ici mesurée séparément |

Aucun émulateur OSSC 1.8 complet prêt à intégrer n'a été identifié dans les
recherches effectuées. Cela ne prouve pas l'inexistence d'un tel projet.

## Suite immédiate

1. Ordonner et vérifier les deux blocs de code manquants, recouper les adresses
   et routines avec le source et le désassembleur GNU.
2. Certifier les plages RAM restantes avec un masque de couverture explicite.
   Ne pas annoncer une image complète sur la base des seuls 24 Kio reconstruits.
3. Modéliser le premier accès EPCQ/flash bloquant d'après les registres et le
   pilote officiel ; distinguer ce déblocage du boot complet.
4. Intégrer l'extracteur et les plages prouvées dans le monofichier, puis comparer
   ISA/trace au RTL zero-riscy ou à un oracle compatible.
5. Vérifier CI et Windows sur le code publié. Le pipeline FPGA/HDMI et la
   qualification matérielle restent ouverts.

État : `M9K_MODE_CALIBRATED_CPU_PARTIAL`, `NOT_QUALIFIED`, `flash_permission=false`.
