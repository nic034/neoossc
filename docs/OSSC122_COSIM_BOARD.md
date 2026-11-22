# Co-simulation OSSC Classic 1.22-aud et comparaison sur carte

## Chaîne exécutée

Le même exécutable Verilator contient l'Ibex stock, le module
`sc_config_top`, le frontend vidéo et le scanconverter du tag
`e800f095`. Le firmware officiel démarre à `0x02050080`. Ses
transactions Avalon alimentent les registres du RTL et lui renvoient
l'état de synchronisation calculé par le frontend. Le réglage du
diviseur TVP7002 écrit par le firmware change la fréquence nominale
de l'horloge de capture. CPU, capture et sortie partagent un axe
temporel en picosecondes et gardent trois horloges distinctes.

La simulation inclut des modèles de RAM Cyclone IV, de flash,
d'horloges, de GPIO, d'I²C et d'équipement de test. Le passage
Neo Geo → TVP7002 injecte du RGB numérique au niveau des broches
après l'ADC. La sortie observée précède l'overlay OSD et l'IT6613.
Le modèle TMDS de référence encode seulement la couche logique
du RGB 8 bits et les symboles de contrôle. Le chemin IT6613
électrique, les paquets auxiliaires HDMI et l'EDID restent à qualifier.
[Version officielle](https://github.com/marqs85/ossc/releases/tag/v1.22) ·
[Encodeur de référence](https://github.com/hdl-util/hdmi/blob/517e21413d90affef34584c535e366be85a6b4cb/src/tmds_channel.sv).

## Résultats Verilator 5.032

| Scénario numérique AV1 | Lignes à l'entrée mesurées par les fronts | Lignes annoncées par le firmware | Lignes à la sortie parallèle | Période de ligne en sortie |
| --- | ---: | ---: | ---: | ---: |
| VS et HS démarrent ensemble | 264 | 263 | 526 | 31,897866 µs |
| VS démarre un pixel source après HS | 264 | 264 | 528 | 31,776888 µs |
| Signal absent | — | NO SYNC | Mire de secours | — |

Le compteur `meas_v_cnt` est incrémenté sur HS et réinitialisé sur
VS. Lorsque les deux fronts sont vus au même cycle, la branche VS
du mode séparé publie l'ancienne valeur. Cela explique la différence
observée entre ces deux stimuli. La phase entre HS et VS sur la
carte doit être mesurée pour choisir le bon cas.
[Frontend stock](https://github.com/marqs85/ossc/blob/v1.22/rtl/tvp7002_frontend.v#L502-L549).

Le scénario VS retardé donne une période d'entrée de 63,555492 µs et
une période de trame de 16,778650 ms. Le nominal d'une AES NTSC à
24,167829 MHz correspond à 63,555564 µs et 16,778669 ms. L'écart
de cadence est d'environ 1,13 ppm sur les fronts simulés. Cette
comparaison utilise le raster et l'horloge publiés de l'AES.
[Raster Neo Geo](https://wiki.neogeodev.org/index.php/Display_timing) ·
[Horloge AES](https://wiki.neogeodev.org/index.php/Clock).

Avec VS retardé, le firmware programme 1 716 échantillons TVP7002
par ligne et une sortie de 858 × 528, dont 720 × 480 actifs.
Le mode IT6613 modélisé sélectionne une répétition 1×. La fréquence
TMDS nominale est donc d'environ 27,001 MHz et le débit de
270,008 Mbit/s par voie à 8 bits par composante. Les 720 mots
de chacune des trois voies sur une ligne active ont été décodés
et redonnent exactement les pixels parallèles. Les huit bandes
de l'entrée Péritel ressortent dans l'ordre et avec les valeurs RGB8
attendues. Le cas sans signal
rejette le verrouillage AV1 et effectue zéro écriture dans le tampon
de lignes. [TMDS 8 bits](https://glenwing.github.io/docs/DVI-1.0.pdf) ·
[Registres CAT6613](https://docs.lambdaconcept.com/ecpix-5/_downloads/4375dff9b218a49cb61244f0a6d0151c/CAT6613%20Programming%20Guide.pdf).

## Reproduction

Depuis NeoOSSC, renseigner `OSSC122_SOURCE` avec le dépôt officiel
au tag v1.22 et ses sous-modules, puis `OSSC122_BIN` avec le
fichier stock 1.22-aud. Le `.jic` officiel est accepté aussi.

```sh
python3 tests/ossc122/run_cosim.py "$OSSC122_SOURCE" "$OSSC122_BIN" /tmp/ossc122-av1 --cycles 30000000 --vs-offset 1
python3 tests/ossc122/run_cosim.py "$OSSC122_SOURCE" "$OSSC122_BIN" /tmp/ossc122-nosync --cycles 30000000 --mode no-sync
python3 tests/ossc122/scart_mire.py /tmp/ossc122-mire --vs-offset 1
python3 -m unittest discover -s tests/ossc122 -p test_compare_board.py -v
```

Le résultat contient le résumé, les fronts, les transactions Avalon
et les mots TMDS de référence de la première ligne active dans la
fenêtre stabilisée. Le pont Avalon répond au cycle suivant. La RAM
et les horloges suivent les modèles indiqués plus haut.

## Mire RGBS Péritel

La source synthétique reproduit le raster de style AES 384 × 264.
La zone visible 320 × 224 contient huit bandes de 40 pixels
dans l'ordre blanc, jaune, cyan, vert, magenta, rouge, bleu et noir.
L'export contient le PPM, la période de lecture en boucle et un CSV de
101 376 échantillons avec trois niveaux RGB numériques et le CSYNC
actif à l'état bas. Le banc injecte le même raster sur les broches
numériques TVP7002 et emploie les HS/VS idéaux associés. Le CSYNC
est synthétique, avec des impulsions de ligne pendant le retour vertical.
Pour un essai physique, le CSV est une référence pour une source
RGBS calibrée à quatre voies, avec une sortie vidéo adaptée à l'AV1
Péritel. [Entrée AV1 de l'OSSC](https://junkerhq.net/xrgb/index.php/OSSC#AV1_(RGB-SCART)).

## Menu interactif

```sh
python3 tests/ossc122/run_cosim.py "$OSSC122_SOURCE" "$OSSC122_BIN" /tmp/ossc122-live --live
```

La fenêtre Tk affiche les deux lignes de 16 caractères écrites par
l'Ibex sur le LCD, la vitesse mesurée et les pixels actifs produits par
le RTL. Le générateur OSD du tag v1.22 et sa ROM de caractères sont
raccordés à l'aperçu vidéo. Les mesures TMDS de la recette restent
prises avant l'OSD. Les boutons AV1, Menu, flèches, OK et Retour
transmettent les codes de la télécommande au port PIO du firmware.
Les appuis restent en file pendant le changement de mode vidéo. Le banc
attend que le firmware ait relu le port au relâchement avant le suivant.
Les touches **1**, **M**, **flèches**, **Entrée** et **Échap** suivent
le même chemin. L'arrêt de la fenêtre déclenche le rapport de session.
Utiliser le mode batch pour capturer les fronts et la ligne TVP7002.

L'horloge invité garde ses cycles nominalement espacés de 37,037 ns.
Le mode interactif plafonne la simulation à 1× et affiche la cadence
effective sur le poste hôte. Le mode batch AV1 de référence atteint
environ 0,033× sur le poste d'essai. Le test de la fenêtre a observé
successivement AV1, `Video in opt.`, `Sync opt.`, `Analog sync LPF`
et le retour à `Sync opt.` sur le LCD et l'OSD. Le parcours a pris
50,1 s pour 1,535 s simulée (0,031×) avant l'ajout de l'aperçu.
La cadence réelle reste à atteindre.

## Lanceur Windows

Le fichier [neoossc_windows.pyw](../tools/neoossc_windows.pyw) se lance
par double-clic avec Python 3.11 ou plus récent et Tk. Installer la
chaîne de compilation dans MSYS2 UCRT64.

```sh
pacman -S --needed git make perl mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-verilator
git -c core.autocrlf=false clone --branch v1.22 --recurse-submodules https://github.com/marqs85/ossc.git ossc-v122
```

Renseigner le dossier des sources et choisir l'image officielle BIN ou
JIC avec **Choisir la ROM**. Le bouton **OFF** allume l'émulation et
devient **ON**. Un nouvel appui arrête le moteur et efface les vues.
Les journaux et la dernière trame PPM résident sous
`%LOCALAPPDATA%\NeoOSSC\sessions`.
[Paquet Verilator UCRT64](https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-verilator).

## Banc de recette

```sh
python tests/ossc122/qualify_cosim.py /chemin/ossc-v122 /chemin/firmwares /chemin/recette --simulation-only
```

Le dossier des firmwares contient `ossc_1.22-aud.bin` et
`ossc_1.22-aud.jic`. La recette compare les empreintes des quatre
traces par scénario, rejoue le menu et vérifie la vidéo AV1 et
l'incrustation OSD. Elle mesure le débit interactif sans plafonnement.
Le fichier `acceptance.json` donne le verdict et les causes d'échec.
Le code de sortie `1` indique un échec fonctionnel. Le code `2`
indique que la recette complète reste à valider. Avec
`--simulation-only`, le code `0` confirme les essais fonctionnels
de la simulation. Le verdict complet exige aussi Windows, une
vitesse d'au moins 1× et une capture matérielle compatible fournie
avec `--board-capture`, `--tmds` et `--tvp`.
La recette couvre AV1 RGBS progressif, le menu et les sorties simulées.
L'audio HDMI et la persistance des profils sur flash restent ouverts.

## Mesures sur carte attendues

Aucune capture répondant à ces critères n'a été retrouvée. Comparer
sur un OSSC PCB 1.8 avec le même firmware, le même profil vidéo,
la même source et le même mode de répétition. La phase HS/VS doit
être incluse dans la capture TVP7002. Les valeurs analogiques RGBS
et les mesures électriques TMDS relèvent d'une qualification distincte
des écarts de fréquence et de durée calculés ici.

Le comparateur attend un CSV chronologique `time_ps,signal,level`
avec des fronts ou niveaux binarisés et un manifeste JSON. Les
signaux sont `rgbs_csync`, `tvp_dataclk`, `tvp_hs`,
`tvp_vs`, `tmds_clock`, `tmds_hs`, `tmds_vs` et
`tmds_de`. Les trois derniers signaux proviennent du décodeur TMDS.
Prendre au moins trois périodes complètes de trame dans la fenêtre
retenue. Le comparateur mesure aussi le décalage signé de VS par
rapport au front HS le plus proche sur les broches TVP7002.
L'incertitude de chaque front et la tolérance en ppm sont
renseignées par l'opérateur de mesure.

Le manifeste comprend `source` égal à `hardware`, `pcb_revision`
égal à `1.8`, `mode` égal à `av1`, `acquisition_id`,
`instrument`, `firmware_cpu_sha256`, `capture_sha256`,
`hardware_window_ps` contenant les deux bornes de temps,
`active_levels` par synchro, `pixel_repetition`,
`edge_uncertainty_ps` et `timing_tolerance_ppm`. La borne
optionnelle `simulation_window_ps` affine la sélection de la
fenêtre stabilisée. `frontend_reported_vtotal` permet de comparer
le compteur lu sur la carte aux fronts capturés.

```sh
python3 tests/ossc122/compare_board.py /tmp/ossc122-av1 capture.csv capture.json
```

En RGB 8 bits à 1×, passer en option `--board-tmds-words` avec
un CSV `x,y,d0,d1,d2` correspondant à la même ligne active de
la même mire, sans overlay. Ajouter son SHA-256 sous
`symbol_capture_sha256`. Le comparateur rapporte séparément les
écarts de mots bruts et de pixels décodés.

`--board-tvp-rgb` accepte un CSV `x,r,g,b` de la ligne source 120
(indice à partir de zéro), échantillonnée sur DATACLK avec `x=0` au
début de HS. Les
composantes sont au format RGB8 utilisé par le FPGA. Renseigner
`tvp_capture_sha256` et `tvp_rgb_tolerance_lsb` dans le manifeste.
Le comparateur donne les erreurs moyennes et maximales par canal.
Les comparaisons RGB et TMDS exigent le `source_raster_sha256`
du raster de mire choisi, indiqué dans le rapport de co-simulation.

[Résultats de référence pour AV1](../validation/v122/cosim_av1.json).

[Verdict et mesures du banc de recette](../validation/v122/acceptance_av1.json).
