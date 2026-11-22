# NeoOSSC 1.22n3

[BIN pour l’émulateur](NeoOSSC_1.22n3_simulation.bin) · [Lanceur](../../NeoOSSC_Windows11.pyw) · [Validation](../../validation/v122/neoossc_122n3.json)

**SHA-256 du BIN** `d5f896a7a57a9ccf45661437fac8f4a01525df89be5553b00de6b52884ecfffd`

Ce firmware cible l’OSSC Classic v1.8. Le fichier `NeoOSSC_1.22n3_simulation.bin` contient le programme CPU RV32EMC. Le format NEOSIM1 inclut une empreinte SHA-256 du programme. Dans `NeoOSSC_Windows11.pyw`, ouvrir **Choisir la ROM** puis **Vérifier ROM**. Le moteur rapide peut lancer le BIN sans construire le matériel RTL. La fabrication d’une image de mise à jour SD exige la compilation Quartus complète de la carte.

## Détection du signal

Sur une configuration neuve, le firmware cherche le signal **AV1 SCART** dès le démarrage. La mire interne est visible pendant l’acquisition. Une entrée de démarrage déjà enregistrée est respectée.

Le LCD conserve l’entrée, le nombre total de lignes et les fréquences H/V. Au verrouillage RGBS, l’OSD ajoute un pictogramme vert de téléviseur avec une flèche entrante, sur fond transparent. L’entrée AV1 affiche **1**, l’entrée AV3 affiche **3**.

| Champ | Signification |
| --- | --- |
| 240p / 264 ln | Signal progressif à 264 lignes totales, catégorie 240p |
| R/G/B ADC ~Vpp | Écart crête à crête sur les pixels actifs de la trame, ramené à l’entrée du TVP7002 en annulant ses gains nominaux |
| clip | Le canal atteint le maximum des codes ADC |
| --/--/-- | Relevé indisponible, notamment dans le moteur rapide |
| CSYNC H (log.) | Largeur de l’impulsion horizontale mesurée à 27 MHz et rapport à la durée moyenne d’une ligne |
| CSYNC Vpp n/a | Le FPGA reçoit un état logique et ne dispose pas de l’amplitude analogique |
| AV1 sync thres. | Consigne du comparateur du TVP7002 en mV |

L’estimation R/V/B dépend du contenu visible et de la référence pleine échelle réelle du convertisseur. Une image comportant du noir et du blanc donne un écart plus exploitable. La mesure de l’entrée physique nécessite un étalonnage de la chaîne analogique. La capacité de mesure est annoncée par le FPGA et la simulation CPU emploie seulement les temporisations synthétiques.

Une transition logique donne l’instant du franchissement d’un seuil. Un balayage de seuil sur l’entrée AV1 pourrait déterminer jusqu’à quel réglage le signal reste détectable. Il peut perturber le verrouillage et la valeur obtenue dépend de l’écrêtage, du filtrage et du bruit. Il faut une capture analogique pour une valeur CSYNC crête à crête au connecteur. [Fiche technique TVP7002, sections gain RGB et comparateur SOG](https://www.ti.com/lit/ds/symlink/tvp7002.pdf)

## Contrôle d’installation

Dans l’émulateur, **Contrôle SD** lit l’image et tient compte de la révision PCB et de la version installée. Les valeurs proposées correspondent au Bitfunx Classic 1.8 livré en 1.12. Le contrôle vérifie notamment le type de conteneur, les CRC, les secteurs effacés, l’emplacement du bitstream et du programme CPU et son saut de démarrage.

L’updater 1.12 lit une image brute au bloc 0 de la microSD. Le dossier `fw` sur FAT32 ou exFAT concerne l’updater à partir de 1.20. Un éclairage vert du verdict SD concerne l’image officielle identifiée et la voie documentée. La migration Bitfunx 1.12 vers 1.22, la préservation des profils et la récupération sans JTAG demandent une preuve indépendante sur la carte. [Procédures de mise à jour OSSC Classic](https://junkerhq.net/xrgb/index.php/OSSC#Firmware_update)

Le menu du firmware custom expose **Neo Geo presets → Update from SD**. L’updater reprend la confirmation OSSC et rejette les en-têtes tronqués, les tailles incohérentes et les données qui débordent de leur emplacement de 512 Kio. Le BIN NeoOSSC fourni est réservé à l’émulateur.

## Réglages Neo Geo RGBS

| Profil | Tolérance Hsync | H-PLL avant VSYNC | H-PLL après VSYNC |
| --- | ---: | ---: | ---: |
| AES / CD, profil neuf ou réinitialisé | 10,00 µs | 3 lignes | 3 lignes |
| MVS | 8,30 µs | 1 ligne | 2 lignes |
| OSSC standard | 0,92 µs | 1 ligne | 0 ligne |

**Reglage RGBS** donne accès aux trois profils et aux réglages fins. Les profils enregistrés chargent leurs valeurs. La tolérance et les deux réglages H-PLL du menu concernent AV1 et AV3 en RGBS. Le filtre analogique de synchro des préréglages utilise 2,5 MHz, le seuil AV1 124 mV et le seuil vertical 10,46 µs. La tolérance écrite est limitée aux sept bits du registre TVP7002 3Dh. [Réglages AES/CD](https://junkerhq.net/xrgb/index.php/Neo_Geo_AES) · [Réglages MVS](https://www.junkerhq.net/xrgb/index.php?title=Neo_Geo_MVS) · [TVP7002](https://www.ti.com/lit/ds/symlink/tvp7002.pdf)

Les quatre profils **Écrans 240p** couvrent LCD 320, grille 304 centrée, slot mask 320 et shadow mask 320. La capture optimisée RGBS progressive de 264 lignes est activée par ces profils. Elle utilise 384 échantillons par ligne et 224 lignes de jeu, avec la cadence d’entrée. Le cadrage 304 masque huit pixels par côté. Le menu **Rendu CRT** propose trois rendus rapides et trois motifs, avec un A/B immédiat qui conserve la RAM du masque et les timings. [Temporisation Neo Geo](https://wiki.neogeodev.org/index.php/Display_timing)

## Mire et signal simulé

Le générateur interne de démarrage lit la mire fournie depuis quatre petites ROM. Le rendu conserve toute la composition 4:3 en 480p, à partir de 360 × 240 échantillons et 64 couleurs. Le pipeline vidéo principal conserve son nombre d’étages. La mire et le compteur de crêtes R/V/B tournent dans le FPGA. Le CPU lit un relevé par trame au besoin. Le sélecteur **Signal RGBS** de l’émulateur injecte un aplat bleu ou vert aux temporisations Neo Geo. Le moteur rapide visualise les réglages de scanlines et de masque du firmware.

## Étude Wide Tolerance

Le micrologiciel RetroTINK-4K 1.9.6 et son image SD publique ont été rapprochés des artefacts de décodage antérieurs. Le relevé des profils confirme sept paires comparables 304 × 224 / 320 × 224. L’inspection CE/Pro donne 19 liaisons nommées autour des huit entrées de registre du lot 023. L’ordre de branchement est établi pour ces liaisons. La fonction logique complète de ces registres et leur rapport éventuel avec la synchro restent indéterminés. [Publications RetroTINK-4K](https://retrotink-llc.github.io/firmware/4k.html) · [Images SD](https://github.com/RetroTINK-LLC/firmware/blob/main/4k-sdcards.md)

Le frontend OSSC a été soumis à six séries numériques de douze trames après l’ADC. Un front H manquant en zone active donne 263 lignes et un front tardif ajouté 265 lignes, avec l’indicateur de verrouillage encore actif. Un décalage vertical de 90 pixels ainsi que les deux perturbations injectées en suppression verticale conservent 264 lignes dans ce scénario. Les valeurs AES/CD jouent sur l’acquisition du convertisseur. Une récupération robuste du rythme H/V sur l’OSSC demanderait un filtre FPGA actif uniquement dans le mode concerné et une vérification sur signaux analogiques, notamment pour les pertes de verrouillage de l’horloge de l’ADC.

## Reproduire les essais

Les sources dérivent du tag v1.22 d’OSSC, commit `e800f095dee6954a38f652b0bd08e6915eab100a`. La compilation logicielle a utilisé GNU RISC-V 14.2.0 et Picolibc 1.8.10. Les tests numériques utilisent Verilator 5.048 et le moteur rapide Unicorn 2.1.4. La synthèse Quartus, les mesures analogiques et les tests sur Windows physique restent à valider.

```sh
python3 NeoOSSC_Windows11.pyw --extract-sources neoossc-bench
python3 NeoOSSC_Windows11.pyw --verifier-rom NeoOSSC_1.22n3_simulation.bin

cd ossc
python3 tests/neogeo_crt/run_tests.py
python3 tests/neogeo_crt/run_framing_tests.py
python3 tests/neogeo_crt/run_column_tests.py
python3 tests/neogeo_crt/run_sync_limit_test.py
python3 tests/video_rtl/run_tests.py
python3 tests/video_rtl/run_n3_diag.py ../mire_source.png
python3 tests/neogeo_crt/run_n3_menu.py ../neoossc-bench ../NeoOSSC_1.22n3_simulation.bin /tmp/neoossc-n3-menu
python3 tests/neogeo_crt/run_screen_profiles.py ../neoossc-bench ../NeoOSSC_1.22n3_simulation.bin /tmp/neoossc-n3-profiles
```

Le test des profils accepte `--rtl /chemin/ossc-v1.22-amont` avec une copie v1.22 d’origine et ses sous-modules. La construction Quartus de la carte réutilise le projet OSSC et régénère le Qsys afin d’exposer le registre de mesure RGB. Voir le README d’OSSC pour les outils et la chaîne de compilation.

## Historique

[Version n1 archivée](https://github.com/nic034/neoossc/blob/ba5088b3428dc6dd1ab7b37fa1018d335b32a411/firmware/neoossc-v1.22/README.md). Le patch n1 décrit cette version historique.
