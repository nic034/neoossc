# Correction d’architecture — firmware OSSC 1.12

Vérification du 15 novembre 2026. Le tag officiel `v1.12` pointe sur `429b0f720178f98e96b7ab63ff79934ed6026536`.

Les sources actives de cette version sont RISC-V :

- [sys.qsys](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/sys.qsys) instancie `pulpino_0`, avec `USE_ZERO_RISCY=true`.
- [Makefile](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/software/sys_controller/Makefile) utilise `riscv64-unknown-elf-` et produit l'image mémoire `sys_onchip_memory2_0.hex`.
- [README](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/README.md) exige RISC-V/Picolibc et décrit l'inclusion de cette image dans le bitstream.
- Le `system.h` hérité contient encore des macros Nios II. Ces macros ne prouvent pas l'architecture active ; l'ancienne qualification du banc s'y fiait à tort.

## Conséquence pour le banc

Le moteur Nios II et ses tests synthétiques restent un outil expérimental distinct ; leur réussite ne démontre aucune compatibilité CPU avec le firmware stock 1.12. Le frontend RTL officiel conserve son périmètre de simulation numérique. Les mentions historiques « firmware 1.12 Nios II » sont erronées et remplacées par cette correction.

P1 doit rechercher/extrait une image **RISC-V** incorporée à la configuration FPGA, ou reconstruire un ELF depuis ces sources avec écarts documentés. Le banc doit prendre en charge l'ISA et le matériel effectifs avant de prétendre au démarrage du 1.12. Aucun ELF Nios II 1.12 authentifié n'a été trouvé dans l'arbre officiel examiné.

## Fichier officiel récupéré

Lien publié par marqs : http://www.infocult.com/m/ossc/fw/v1-series/ossc_1.12-aud.bin

Téléchargement : 322817 octets ; SHA-256 `c469d3f519b76eea2c6ca994087891a0e5bff22e99be5f1e20642f88bdf8f481`.
Le parseur vérifie les CRC d'en-tête et du payload (322305 octets à l'offset 512). Le programme CPU n'est pas encore extrait. Cette empreinte calculée et le lien de publication donnent une provenance traçable ; ils ne constituent pas une signature cryptographique de l'éditeur ni une preuve d'identité entre compilation locale et binaire distribué.

Le fichier `.bin` complet est la bonne référence d'entrée pour le futur banc. Il n'est pas directement exécutable comme un ELF par l'actuel moteur Nios II. Les métadonnées de profil CPU actuellement émises par ce moteur pour cette image sont obsolètes. Aucune qualification de flashage.
