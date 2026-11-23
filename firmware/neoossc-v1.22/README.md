# NeoOSSC 1.22n3 · état de qualification

**Cible de production** OSSC Classic PCB 1.8.x, avec le Bitfunx 1.8 livré en 1.12-aud comme point de départ matériel. La référence 1.12-aud provient de la [série 1.xx d’Infocult](http://www.infocult.com/m/ossc/fw/v1-series/).

Le travail apporte AV1 Péritel par défaut, un menu anglais, les profils Neo Geo AES/CD et MVS, quatre cadrages/rendus écran 240p et les masques CRT en A/B. L’OSD vert de détection montre l’entrée, les fréquences, le type de signal, les valeurs R/G/B dérivées des codes ADC et la largeur H logique. La mire de démarrage est stockée dans le FPGA.

Le banc a démarré le programme CPU NeoOSSC, testé les menus et les profils CRT, ainsi que la génération RTL de la mire et le relevé des crêtes RGB. [Rapport du banc](../../validation/v122/neoossc_122n3.json) · [Contrôles des conteneurs](../../validation/v122/neoossc_122n3_production_flow.json).

[Le banc de compilation](BUILD.md) reconstruit le CPU et le bitstream à partir d’une copie des sources custom locales. La compilation Quartus du bitstream pour le Cyclone IV, les contraintes de timing, le démarrage sur PCB 1.8.x et la migration SD depuis 1.12 restent à valider. Le firmware de production est publié une fois ces contrôles réussis, avec une procédure de récupération vérifiée. Le [portage Videoref-4K](../../PORTAGE_VIDEOREF.md) reste en cours.

[Historique 1.22n1](https://github.com/nic034/neoossc/blob/ba5088b3428dc6dd1ab7b37fa1018d335b32a411/firmware/neoossc-v1.22/README.md).
