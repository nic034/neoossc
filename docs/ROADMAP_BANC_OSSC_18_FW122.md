# Banc NeoOSSC pour OSSC Classic 1.8 et firmware 1.22-aud

**État actuel :** le dernier firmware compilé et publié est [NeoOSSC 1.22-n4hdr3](../firmware/README.md), avec [preuves de compilation et de tests](../firmware/n4hdr3-evidence/README.md). Les mesures et références de ce document sont celles de la feuille de route historique. La qualification physique du dernier BIN reste à faire.

Le firmware 1.22-aud du tag OSSC officiel `e800f095` est la cible active du
banc. Le Bitfunx de Nicolas a été déclaré livré en 1.12. Sa configuration
exacte et ses timings restent à comparer avec le modèle. [Publication officielle](https://github.com/marqs85/ossc/releases/tag/v1.22).

## Exécution et reproduction

Le [lanceur NeoOSSC](../NeoOSSC_Windows11.pyw) propose un moteur rapide
avec traduction RISC-V et un moteur de co-simulation RTL. Le moteur rapide
exécute les deux images officielles et le
[BIN NeoOSSC 1.22n1](../firmware/neoossc-v1.22/NeoOSSC_1.22n1_simulation.bin).
Sous Linux, ces trois images ont démarré et joué leur séquence de menus
à environ 60 images simulées par seconde. Le rendu et la cadence sous
Windows 11 natif restent à vérifier.

La distribution des accès MMIO et le traitement des registres du timer
ont été optimisés pour le moteur rapide. Trois essais de 900 images
sans attente de cadence donnent une médiane de 271 images simulées par
seconde sous Linux, contre 152 auparavant. Les journaux LCD, OSD et
télécommande sont identiques à chaque paire d’essais. Les quatre mires
du moteur rapide permettent d’examiner les réglages de l’OSD et l’aperçu
des scanlines. La validation des effets CRT au niveau FPGA passe par la
co-simulation RTL dédiée.

Le banc `tools/neoossc_qa.py` rejoue les menus du stock et du custom et mesure
la cadence sans limite. Le contrôle du firmware vérifie le conteneur, l’intégrité,
le point de démarrage, l’affichage LCD et la commande Menu dans le moteur rapide.
[Procédures de contrôle et de mesure](../README.md#bancs-de-performance-et-de-recherche-de-bugs).

Le banc monofichier se lance avec Python et Tkinter. Il charge le `.bin`
ou le `.jic` officiel, vérifie les CRC et les SHA-256, puis démarre le
CPU à `0x02050080`. Les deux conteneurs donnent la même image de flash
usine de 2 Mio. Le programme de 74 360 octets se trouve à l'offset
`0x50000`. Le conteneur JIC confirme aussi l'état effacé des secteurs
de profils dans l'image usine.

| Essai exécuté | Résultat | Périmètre |
| --- | --- | --- |
| Démarrage depuis `.bin` et `.jic` | Même trace finale après 1 000 000 d'instructions. LCD `OSSC fw. 1.22`. | Modèle RV32EMC, 32 tops virtuels du timer par instruction |
| Télécommande et interface Tk | Ouverture du menu, sélection de `Sync opt.`, entrée dans `Analog sync LPF`, retour. Contrôle du LCD et de l'OSD. | Tk sous Linux/Xvfb, application monofichier prévue pour Windows |
| Cœur stock Ibex sous Verilator 5.032 | Premier accès GSFI après 66 516 cycles du test. 10 248 octets de RAM initialisés identiques au modèle logiciel à la même étape. | Délai Avalon d'un cycle dans le banc, RAM de cache générique, FIFO de débogage tenue inactive |
| Vidéo stock sous Verilator 5.032 | Sept déphasages, trois trames complètes de 320 × 224 par phase. Aucune erreur de parcours. Décalage mesuré de 56 pixels et 24 lignes avec ce stimulus. | Entrées numériques synthétiques, RAM vidéo comportementale, observation parallèle avant IT6613 |

Le test vidéo vérifie huit fichiers du tag officiel puis adapte quatre
déclarations dans deux copies temporaires pour Verilator. Les deux
tableaux de scanlines gardent les mêmes affectations continues.
`bfi_frame` et `LC_SAMPLES` sont déclarés comme variables procédurales.
Les sources officielles restent disponibles sous leurs empreintes Git.
[RTL du tag 1.22](https://github.com/marqs85/ossc/tree/v1.22/rtl).

Depuis la racine de NeoOSSC, avec les deux fichiers de release dans
`NEOOSSC_122_ASSET_DIR` et le dépôt officiel dans `OSSC122_SOURCE`

```sh
python3 tools/neoossc_riscv_bench.pyw --self-test
python3 tools/neoossc_riscv_bench.pyw --run-ossc122 "$NEOOSSC_122_ASSET_DIR/ossc_1.22-aud.bin"
python3 -m unittest discover -s tests/ossc122 -v
python3 tests/ossc122/run_ibex_boot_probe.py "$OSSC122_SOURCE" "$NEOOSSC_122_ASSET_DIR/ossc_1.22-aud.bin" /tmp/ibex-122.log
python3 tests/video_integrated_rtl/run_stock122.py "$OSSC122_SOURCE" /tmp/ossc-122-video
```

Le test Tk s'active avec `NEOOSSC_TEST_GUI=1` et un affichage disponible.
Le test Ibex requiert les sous-modules imbriqués du tag officiel.
`VERILATOR` permet de désigner l'exécutable HDL.
Les mesures sont archivées dans [validation/v122](../validation/v122).

## Co-simulation Ibex et vidéo

Le firmware pilote désormais le scanconverter dans la même simulation
que l'Ibex, avec le module Avalon stock. Le CPU lit les statuts du RTL
de capture, règle l'échantillonnage et programme la vidéo AV1. Le banc
enregistre les accès et les signaux et encode une ligne en mots TMDS de
référence. La mire AV1 RGBS et le menu interactif du firmware partagent
cette co-simulation. Le RTL reste sous la cadence temps réel.
[Résultats et comparaison sur carte](OSSC122_COSIM_BOARD.md).

Les primitives Cyclone IV et la PLL restent modélisées. La qualification
requiert des traces physiques RGBS, DATACLK et TMDS ainsi que l'observation
de l'EDID et des paquets HDMI. La couverture des interruptions et des
profils SD/flash et la validation Windows restent également ouvertes.

Le modèle GSFI accepte la séquence de protection du démarrage et conserve
l'image de flash en lecture seule. La vidéo du mode 1.22 dans l'interface
affiche l'OSD invité sur un fond noir. La correspondance au matériel reste
à établir. [Registres GSFI](https://www.intel.com/programmable/technical-pdfs/683419.pdf) ·
[TVP7002](https://www.ti.com/lit/ds/symlink/tvp7002.pdf) ·
[CAT6613](https://docs.lambdaconcept.com/ecpix-5/_downloads/4375dff9b218a49cb61244f0a6d0151c/CAT6613%20Programming%20Guide.pdf).
