# NeoOSSC

NeoOSSC cible exclusivement les **OSSC Classic PCB 1.8.x**. La référence matérielle du projet est le Bitfunx PCB 1.8 livré en **1.12-aud**. Le moteur CPU de l’émulateur couvre la branche OSSC 1.22.

## Démarrer l’émulateur

1. Téléchargez [NeoOSSC_Windows11.pyw](NeoOSSC_Windows11.pyw) et ouvrez-le avec Python 3.11 ou plus récent et Tkinter. Le moteur rapide utilise CPython x64 sous Windows ou Linux.
2. Dans **Choisir la ROM**, sélectionnez le BIN de mise à jour complet, avec son bitstream FPGA et son programme CPU. Un BIN custom 1.22 utilise automatiquement le moteur rapide. Sans sélection, l’émulateur charge la référence officielle 1.22-aud de son banc.
3. Cliquez sur **OFF** pour allumer la carte simulée. Appuyez sur **M** pour ouvrir le menu. Utilisez les flèches, **Entrée** et **Échap** pour naviguer.

Les boutons **?** expliquent les commandes au survol ou quand ils reçoivent le focus au clavier. La LED verte clignote pendant les échanges. Les indicateurs à droite montrent l’état et l’activité des composants. Le LCD rétroéclairé et l’OSD affichent les messages du firmware.

En mode rapide, **Signal RGBS** choisit un aplat bleu ou vert aux timings Neo Geo. L’aperçu brut ou traité permet de comparer le rendu CRT avec le même OSD. Le zoom automatique s’adapte à la fenêtre jusqu’à 2×.

| Moteur | Usage | Préparation |
| --- | --- | --- |
| **Rapide · signal RGBS** | Lance le BIN custom et permet de tester ses menus et réglages. Environ 60 images simulées par seconde au banc Linux. | Le lanceur installe Unicorn. |
| **Précis · co-simulation RTL** | Vérifie l’Ibex et la chaîne vidéo du firmware officiel. | Verilator et un compilateur C++ au premier lancement. |

## Vérification du firmware

- **Vérifier ROM** vérifie l’intégrité, le point d’entrée, le démarrage et le menu du firmware dans l’émulateur.
- **Contrôle SD** vérifie le conteneur, les CRC, les bornes de la flash, l’empreinte FPGA, le saut de démarrage CPU et la procédure correspondant à la carte et à la version installée. Le rapport `installation.json` indique les contrôles réussis et les conditions bloquantes. Le lancement du programme CPU du BIN fournit un verdict de simulation distinct de la qualification du bitstream et de l’installation physique.

```sh
python NeoOSSC_Windows11.pyw --verifier-rom fichier.bin
python NeoOSSC_Windows11.pyw --verifier-installation fichier.bin --pcb classic-1.8 --firmware-installe 1.12
```

Sur le Bitfunx Classic PCB 1.8 livré en 1.12, la procédure existante utilise une image microSD brute au bloc 0. La procédure avec un dossier `fw` concerne les firmwares installés à partir de 1.20. La migration du Bitfunx et une récupération sans JTAG restent à qualifier sur la carte. Le contrôle du fichier ne comporte aucune écriture sur le matériel. [Dossier de qualification Bitfunx 1.8 / 1.12](docs/BITFUNX_18_FW112_VALIDATION.md).

## Firmware en développement 1.22n3r

AV1 Péritel est sélectionnée au démarrage sur une configuration neuve. Le firmware utilise la mire interne pendant l’acquisition et affiche un OSD vert au verrouillage, avec un pictogramme TV et le numéro d’entrée. Les menus sont en anglais. **CRT rendering** permet de choisir le rendu et de comparer le masque en A/B. **RGBS settings** propose les réglages AES/CD et MVS.

Le firmware traite les entrées RGBS progressives 240p et 480p sur AV1 et AV3. **CPS2 384** sélectionne l’échantillonnage 384 colonnes. **Balanced RGB** et **Beam** sont accessibles dans **CRT rendering**. Le code de chargement Lumacode et les commandes HDR/VRR ont été retirés.

Les fonctions custom ont été testées sur le banc CPU et en co-simulation RTL. La publication d’une version flashable dépend de la compilation du bitstream Cyclone IV et d’une validation complète sur PCB 1.8.x, dont la mise à jour depuis 1.12 et la récupération. Les fichiers CPU de développement sont rangés dans les tests.

Aperçu du prototype n3.

![Détection RGBS avec l’OSD vert sur AV1 et AV3](docs/NeoOSSC_OSD_retro_AV1_AV3.png)

La référence officielle 1.12-aud reste utilisable dans **Contrôle SD**. Son démarrage complet reste hors du banc CPU 1.22. [Série 1.xx sur Infocult](http://www.infocult.com/m/ossc/fw/v1-series/).

## Compiler le firmware custom

Le banc assemble le CPU RISC-V et le bitstream FPGA pour l’OSSC Classic PCB 1.8.x à partir des sources custom locales. Il affiche l’avancement, vérifie le timing et le conteneur SD, et conserve les journaux de chaque build. [Installer Quartus et lancer le banc](firmware/neoossc-v1.22/BUILD.md).

### Banc graphique Windows 11 (v1.2.0)

Ouvrez le banc, indiquez le dépôt GitHub et cliquez sur **Compiler**. Le dépôt `nic034/neoossc` est prérempli. Après publication d’une modification sur `main`, le clic suivant récupère le nouveau commit. **Ouvrir le résultat** donne accès au candidat compilé ou aux rapports de l’exécution.

[NeoOSSC Build Bench](tools/windows-build-bench/README.md) pilote un environnement Debian 13 / WSL2 persistant : import GitHub, sous-modules, installation Quartus Lite 24.1 et Cyclone IV, précontrôle, compilation CPU/FPGA, TimeQuest et export des candidats. Le transfert Git Bundle évite l’erreur `dubious ownership` sans désactiver les protections de Git. [Application Python](tools/windows-build-bench/NeoOSSC_Bench.pyw) · [Manifeste](tools/windows-build-bench/github-source-manifest.json) · [Tests](tools/windows-build-bench/test_bench.py).

Le kit propose deux cibles uniquement : dernier firmware custom de `main` (actuellement 1.22n3r), résolu en ligne à chaque import/build avec contrôle du commit, des blobs et des sous-modules, et 1.22ng03 au commit fixe `4497d5d`. Aucun repli silencieux sur un cache ancien si GitHub est inaccessible. La cible n3 historique est retirée du banc ; sa fixture reste conservée. Le banc vérifie aussi le scaler, le parseur Quartus et les fichiers du prototype gamma pour n3r. La compilation Quartus réelle et la qualification matérielle restent à effectuer. Aucun flash automatique. Voir [les limites de la reconstruction n3r](firmware/neoossc-v1.22/RECONSTRUCTION_N3.md) et le [plan d'optimisation 240p/480p](firmware/neoossc-v1.22/OPTIMIZATION_ROADMAP.md). Les nouveaux builds enregistrent le total de LAB confirmé par le Fitter et les demandes LAB des placements échoués dans des champs distincts de `build.json`. La CI progressive indépendante teste les modes conservés, les calculs et le prototype ROM gamma (non activé). Le bouton **Étude gamma P2** produit les rapports de placement-routage et de timing de la variante ROM. Le comparateur FirstFit les confronte aux rapports de la compilation normale du même commit.

### Premier placement FPGA sous 100 % — FirstFit

[Outils et procédure FirstFit](tools/firstfit/README.md) : recherche automatique de la première variante avec un Fitter réussi, des marges TimeQuest valides et au maximum 962 LAB sur 963. La base expérimentale est explicitement épinglée à `b2aeaf36e0598dee01dee12e5e762170b3a32202` ; le dernier main reste la cible normale du banc Windows. Quatre études isolées (référence, gamma ROM, P4 scanlines/masques, gamma+P4) sans génération de BIN. Le patch P4 passe les simulations du scaler avec le gamma standard et avec la ROM gamma. Le comparateur et la matrice lisent le total des LAB dans le panneau Fitter des rapports Cyclone IV. La première mesure de placement reste à réaliser avec Quartus 24.1 sur la base épinglée. [CI FirstFit du kit initial](https://github.com/nic034/neoossc/actions/runs/46116417663).

## Banc de régression

```sh
python tools/neoossc_qa.py performance --output validation-local/performance
python tools/neoossc_qa.py bugs --output validation-local/bugs
```

Le banc couvre les menus, les couleurs d’injection, la cadence, le démarrage, l’effet CRT et les erreurs de chargement. Il utilise les images officielles 1.22-aud et la fixture CPU du scénario n3. `--assets` permet de fournir les images officielles localement. `bugs` exige une fixture NEOSIM1 pour injecter les erreurs. Le contrôle d’un BIN complet passe par `--verifier-rom`. Les mesures physiques et la validation de Windows natif restent ouvertes.

## Outils du dépôt

| Besoin | Point d’entrée |
| --- | --- |
| Compilation 1.22 et image SD | [Banc Windows](tools/windows-build-bench/README.md), [compilateur Linux/WSL](firmware/neoossc-v1.22/BUILD.md), [contrôle du conteneur](tools/check_update_image.py) |
| Ressources FPGA et mesures comparatives | [Analyse de rapports Quartus](tools/quartus_resources.py), [FirstFit et P2/P4](tools/firstfit/README.md) |
| Simulation et tests du moteur rapide | [Lanceur](NeoOSSC_Windows11.pyw), [banc de régression et de performance](tools/neoossc_qa.py) |
| Études de référence OSSC 1.12 | [Banc RISC-V expérimental](tools/neoossc_riscv_bench.pyw), [protocole de qualification du Bitfunx](docs/BITFUNX_18_FW112_VALIDATION.md) |
| Recherche historique | [Banc Nios II synthétique](tools/neoossc_nios2_bench.pyw), [analyses CRT](PORTAGE_VIDEOREF.md) |

## Documentation

- [Firmwares officiels et BIN de simulation](firmware/README.md)
- [Banc RTL et comparaison sur carte](docs/OSSC122_COSIM_BOARD.md)
- [Feuille de route 1.22](docs/ROADMAP_BANC_OSSC_18_FW122.md) et [validation du Bitfunx 1.8](docs/BITFUNX_18_FW112_VALIDATION.md)
- [Analyse et portage des effets CRT](PORTAGE_VIDEOREF.md)
- [Licence](LICENSE) et [crédits](CREDITS)

Le lanceur contient ses sources et licences. Pour les extraire, utilisez `python NeoOSSC_Windows11.pyw --extract-sources neoossc-sources`.
