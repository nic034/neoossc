# Banc de compilation NeoOSSC 1.22

Le banc construit un candidat de mise à jour SD pour l’**OSSC Classic PCB 1.8.x** et le Cyclone IV E **EP4CE15E22C8**. Il prend les sources custom sur disque. La base prise en charge est [OSSC Classic v1.22](https://github.com/marqs85/ossc/tree/e800f095dee6954a38f652b0bd08e6915eab100a). La version installée de référence sur le Bitfunx 1.8 est [1.12-aud](http://www.infocult.com/m/ossc/fw/v1-series/).

## Installer les outils

Sur Linux x86-64 ou WSL2, installer Python 3.11 ou plus récent, GCC, GNU make, GNU patch, Git, le compilateur RISC-V RV32EMC/ILP32E et Picolibc. Sur un Debian récent, la base OSSC indique ces paquets. [Prérequis OSSC v1.22](https://github.com/marqs85/ossc/blob/v1.22/README.md#sw-toolchain-build-procedure).

```sh
sudo apt install build-essential git patch python3 \
  gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf picolibc-riscv64-unknown-elf
```

Installer **Quartus Prime Lite 24.1** avec **Cyclone IV**. L’installateur Linux `qinst-lite-linux-24.1std-1077.run` télécharge les deux paquets. À l’installation, prévoir de l’espace pour les paquets et leur contenu décompressé. Sous WSL2, conserver les outils, les sources et le dossier de build dans le système de fichiers Linux pour limiter le coût des accès aux fichiers. [Installateur et empreintes publiés par Altera](https://www.altera.com/downloads/fpga-development-tools/quartus-prime-lite-edition-design-software-version-24-1-linux).

```sh
mkdir -p ~/quartus-media
sh /chemin/qinst-lite-linux-24.1std-1077.run --nox11 --noprogress -- \
  --cli --download-dir "$HOME/quartus-media" \
  --install-dir "$HOME/altera_lite/24.1std" \
  --components quartus,cyclone --accept-eula
```

Pour installer hors ligne, placer `QuartusLiteSetup-24.1std.0.1077-linux.run` et `cyclone-24.1std.0.1077.qdz` dans le même dossier après vérification de leurs empreintes sur la page Altera. Lancer le programme principal et sélectionner Cyclone IV.

## Lancer une compilation

Dans la copie locale du firmware, initialiser les sous-modules de la base OSSC avec `git submodule update --init --recursive`. Depuis le dépôt NeoOSSC, passer le dossier contenant le projet Quartus `ossc.qpf` et les sources du firmware.

```sh
python3 tools/build_custom_firmware.py \
  --sources ~/ossc-1.22-custom \
  --quartus-root ~/altera_lite/24.1std \
  --verify-boot
```

La même commande est disponible avec `make -C tools neoossc-firmware NEOOSSC_BUILD_ARGS='--sources /chemin/ossc-custom --quartus-root /chemin/24.1std'`. Sans paramètres, `make -C tools` et la cible `generate_firmware` utilisent le checkout courant, les exécutables Quartus du `PATH` et le dossier voisin `../neoossc-builds`.

Pour partir d’un checkout OSSC 1.22 et d’un diff privé, ajouter `--patch /chemin/neoossc-custom.patch`. Le banc applique le diff à sa copie de compilation. Le suffixe vient de `firmware.h`. Préciser le suffixe prévu si le fichier propose plusieurs variantes, par exemple `--suffix n3r` pour la cible courante. Le patch n1 historique correspond à une version de développement antérieure.

`--output /chemin/sans-espaces` choisit le dossier parent des compilations, en dehors des sources. La valeur par défaut est `validation-local/firmware`. `--quartus-root` peut être omis si les outils Quartus sont accessibles via `PATH`. Pour une installation Picolibc non standard, passer son dossier contenant `picolibc.specs` et `include/` avec `--picolibc`.

## Lire le résultat

Chaque exécution crée un dossier indépendant avec `build.json` et `logs/`. Le pourcentage suit les étapes achevées. Le caractère tournant et le temps écoulé indiquent une commande encore active. Le rapport enregistre les empreintes de la source copiée, du CPU, du bitstream et de l’image SD, ainsi que les pires marges TimeQuest observées. Le banc s’arrête à la première erreur. Un défaut de placement-routage, une marge de timing négative, un CRC invalide ou un écart après assemblage empêchent la création du `*_candidat.bin`. `build.json` consigne les LAB occupés lorsque le Fitter fournit un total confirmé. En cas d’échec, le rapport conserve les demandes LAB et les fichiers bruts disponibles. Le [comparateur P2](../../tools/firstfit/README.md#comparaison-des-rapports-p2) vérifie aussi les rapports produits avant l’ajout du total confirmé.

Avec `--verify-boot`, le lanceur NeoOSSC vérifie aussi le démarrage, le LCD et le menu du BIN complet. Ce test utilise Tkinter (`python3-tk` sur Debian) et peut récupérer Unicorn au premier lancement. Pour réutiliser un cache existant, passer `--emulator-cache /chemin/du/cache`. Sans cette option de démarrage, le rapport indique `emulated_boot: not_run`.

Le BIN candidat est destiné au banc. Une livraison matérielle demande une mise à jour depuis la 1.12 de la carte, un démarrage après coupure, la vérification des profils et une récupération validée. Le rapport conserve `flash_release_allowed: false` tant que ces preuves relèvent de la qualification sur carte. Depuis la 1.12, le support lu par l’updater est une image microSD brute au bloc 0. [Qualification Bitfunx 1.8](../../docs/BITFUNX_18_FW112_VALIDATION.md).

## Tester le banc

```sh
python3 tests/update_image/test_image.py
```

La suite utilise le véritable assembleur de conteneur et des sorties FPGA/CPU synthétiques. La CI NeoOSSC progressive exécute cette suite et vérifie que les deux copies du parseur Quartus sont identiques. Elle vérifie l’isolation et l’application du diff, l’empaquetage et le refus d’un candidat en cas d’échec du fitter, de timing négatif, d’empreinte FPGA absente ou de vecteur RISC-V invalide. Le build Cyclone IV complet utilise la commande de compilation ci-dessus.
