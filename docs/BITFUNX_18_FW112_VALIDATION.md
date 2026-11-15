# Banc v9 — cible Bitfunx OSSC 1.8 / firmware 1.12

Configuration déclarée par Nicolas : Bitfunx, PCB OSSC 1.8, firmware installé
1.12. Le binaire installé, les composants exacts et la procédure de récupération
de cette carte ne sont pas mesurés. Le fichier public officiel n'est pas un dump
authentifié de la carte de Nicolas.

## Résultats exécutés le 15 novembre 2026

| Contrôle | Résultat | Portée |
|---|---|---|
| Régression hôte | 7 suites PASS | Invités Nios II synthétiques, chargeurs, périphériques modélisés, qualification |
| Image publique `ossc_1.12-aud.bin` | CRC et SHA-256 vérifiés | 322817 octets ; aucun démarrage CPU |
| Frontend RTL officiel | 3 scénarios PASS | 645120 échantillons RGB, zéro écart ; 3 corruptions de pixels rejetées |
| Démarrage firmware stock 1.12 | NON EXÉCUTÉ | Image CPU non extraite, ISA RISC-V non implémentée |
| Équivalence carte Bitfunx | NON VÉRIFIÉE | Pas de mesures carte ni de dump installé |
| Synchronisation complète / FPGA / HDMI | NON QUALIFIÉS | Frontend numérique borné uniquement |
| Flashage et récupération | NON QUALIFIÉS | Aucune permission de flashage |

Rapports : `validation/nios2_virtual/consolidated_v8.json` (source_version v9),
`official112_container_v9.json`, `official112_run_v9.json` et
`validation/rtl_frontend/summary.json`.

## Correction de fonctionnement

Le profil CPU est renommé `synthetic-niosiir1-avalon-bench-v9` : il ne prétend
plus représenter le CPU stock 1.12. L'inspection, les rapports de qualification
et le profil matériel exposent la cible physique déclarée et le blocage
`CPU_ARCHITECTURE_MISMATCH`. Les anciens bundles portant le profil trompeur
`ossc-classic-1.8-stock-1.12-niosiir1` sont refusés ; les trois exemples fournis
sont réétiquetés sans modifier leurs programmes CPU. Recréer explicitement les
bundles synthétiques personnels avec la fonction d'empaquetage du banc.

Les sources officielles 1.12 instancient RISC-V PULPino/Zero-riscy ; les macros
Nios II du BSP hérité n'établissent pas l'architecture active. Voir
[les preuves épinglées](OSSC112_CPU_ARCHITECTURE_CORRECTION.md).
Le banc conserve son moteur Nios II partiel pour ses tests synthétiques.

## Reproduction

```sh
python tests/nios2_virtual/run_all.py
python tests/nios2_virtual/test_official112_image.py /chemin/ossc_1.12-aud.bin
python -m pip install verilator==5.48.0
python tests/nios2_virtual/test_rtl_execution.py
```

Le test de l'image officielle exige le fichier exact connu ; il ne le télécharge
pas et ne s'exécute pas silencieusement sur une fixture de remplacement.
La CI hôte couvre les sept suites ; Windows/GUI et les jobs distants ne sont pas
déclarés validés par les résultats Linux locaux.

## Priorités restantes

1. Extraire l'image CPU RISC-V du bitstream officiel ou obtenir une image du
   même build accompagnée d'une preuve d'identité. Une recompilation locale
   seule ne prouve pas l'identité avec le fichier distribué.
2. Intégrer le CPU RISC-V et vérifier reset, RAM, bus, interruptions et boot.
3. Relier le CPU au frontend puis au scanconverter, mémoires et sortie vidéo.
4. Comparer aux traces d'une carte Bitfunx identifiée pour la qualification
   matérielle, les profils et la récupération. Les différences de flash des
   cartes non officielles sont mentionnées par le développeur :
   https://videogameperfection.com/forums/topic/ossc-v1-xx-series-beta-firmware/

Verdict global : **NOT_QUALIFIED**. Le succès des tests ci-dessus ne vaut pas
validation complète du firmware ni garantie de récupération sans JTAG.
