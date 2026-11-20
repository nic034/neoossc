# NeoOSSC — feuille de route contrôlée v0.59

Base vérifiée : main `99212928d7a361ef85ea524a49641ab1a007bdd4`, puis correction CI `e2f073d7768c880da80d13b836478937facd8fc9`.

## P0 — portes bloquantes (ordre)
1. **GitHub Actions : obtenir une allocation réelle de runner.** Issue https://github.com/nic034/neoossc/issues/2 ; ancien run https://github.com/nic034/neoossc/actions/runs/44421032750 sans steps. Inspecter les annotations et paramètres Actions du dépôt privé ; ne pas attribuer une cause sans preuve. Nouveau workflow `.github/workflows/capture-native-regression.yml` : provenance Git SHA des six fichiers C++/Python, versions Python/g++, disponibilité Verilator, contrôle strict des 5 tests M9K et du marqueur synthétique C++ ; journaux archivés même en cas d'échec. **Workflow modifié, non exécuté dans ce lot.**
2. **Exécuter les tests exacts de main** avec hash Git vérifié, compiler C++ `-Wall -Wextra -Werror`, archiver stdout/stderr, compiler versions, commit SHA et statut.
3. **Verilator stock RTL** : conserver `marqs85/ossc` au tag `v1.12` et les sous-modules épinglés ; générer ou retrouver les fichiers Qsys compatibles sans remplacer par des modèles synthétiques. Compiler le RTL, exécuter CAP/OUT à deux horloges et sept phases 1,50,100,199,200,300,399 ; vérifier DE, écritures RAM, séquences de pixels, frontières de trames et erreurs CDC. Le résultat natif synthétique ne peut pas valider cette porte.
4. **CPU M9K : 0x12000 + 0x14000**, 8192 octets chacun. Recherche dans sources officielles, artefacts reproductibles, versions de toolchain, archives publiées et oracle indépendant. Aucune donnée de miroir non authentifiée, aucune extrapolation ni remplissage de zéro. Le validateur Python n'authentifie jamais automatiquement un candidat.

## P1 — intégration fonctionnelle
5. Prouver le boot du firmware 1.12-aud sur le moteur RISC-V/PULPino avec mémoire et MMIO exacts, puis menus/OSD et commandes.
6. Exécuter le chemin FPGA (capture RGBS, scanconverter/linebuffer) avec vrai RTL et RAM/PLL/CDC représentés ou explicitement non qualifiés.
7. Reproduire TVP7002 (ADC, HS/VS, synchronisation AES atypique), puis IT6613 (HDMI et timings), en confrontant le PCB v1.8 et des traces mesurées.
8. Comparer les sorties avec matériel réel Bitfunx 1.8 avant toute validation de flash.

## P2 — portage Neo Geo après les portes P0/P1
9. Masques CRT, scanlines, cadrage 320/304, profils couleurs/gamma et réglages de synchro ; tester les limites FPGA.
10. Interface Windows monofichier, navigation menus et visualisation temps réel ; distinguer écran simulé et signal authentique.

## Sources vérifiées
- https://github.com/marqs85/ossc/tree/v1.12 — sources OSSC tag historique.
- https://github.com/marqs85/ossc/blob/v1.12/README.md — procédure RISC-V/Picolibc, Qsys et génération mémoire.
- https://github.com/marqs85/ossc_pcb/tree/v1.8 — référence PCB.
- https://github.com/verilator/verilator — simulateur à installer/exécuter, **pas encore exécuté**.
- https://github.com/nic034/neoossc/issues/2 — blocage runners.
- Un miroir historique OSSC n'est pas une preuve indépendante des octets CPU v1.12.

## Qualification et preuves
- Native synthétique : tests Python locaux antérieurs PASS (copie manuelle, pas checkout vérifié) ; anciens tests C++ synthétiques PASS selon journaux archivés ; les nouvelles modifications CI ne sont pas exécutées.
- RTL réel : **NON EXÉCUTÉ / NON VALIDÉ**.
- Matériel : **NON QUALIFIÉ**.
- **NOT_QUALIFIED ; FW112_BOOTED=false ; flash_permission=false**.
