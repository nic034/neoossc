# Port NeoOSSC CRT sur OSSC Classic v1.22

[BIN pour l’émulateur](NeoOSSC_1.22n1_simulation.bin) · [Sources du port](neoossc-crt-v1.22.patch) · [Capture de l’accueil](../../docs/NeoOSSC_Menu_NeoGeo.png) · [Résultat du mini banc](../../validation/v122/neoossc_menu.json).

## BIN de simulation

Sélectionnez `NeoOSSC_1.22n1_simulation.bin` avec **Choisir la ROM** dans le [lanceur NeoOSSC](../../NeoOSSC_Windows11.pyw). Le moteur rapide est sélectionné automatiquement. Le fichier contient 69 672 octets de programme RISC-V dans un conteneur NeoOSSC de 69 712 octets. Utilisez-le exclusivement dans le simulateur.

- **SHA-256 du BIN** `bb2811cf0d79582acaca61c92ac34cbe5cadf8d82cff2d563dfdac19466b8916`
- **Compilation** GCC RISC-V 14.2.0 et Picolibc 1.8.10, à partir de la base et des sources indiquées ci-dessous.
- **Essai du BIN** Démarrage, accueil Neo Geo, AV1 RGBS à 264 lignes, 12 étapes LCD jusqu’au préréglage « RGB grille », et écriture du motif dans la RAM de masque simulée. Cadence logicielle mesurée à 60,0 images par seconde sous Linux.

## Sources du port

Appliquer le patch depuis la racine d’une copie propre d’OSSC Classic v1.22.

```sh
git apply --check /chemin/vers/neoossc-crt-v1.22.patch
git apply /chemin/vers/neoossc-crt-v1.22.patch
```


Base du patch : tag officiel `v1.22`, commit
`e800f095dee6954a38f652b0bd08e6915eab100a`. Le code des effets reprend le
projet NeoOSSC au commit `cc7aca1470d5696139fe10b9bdd9c2eb1f9af18e`.
Le suffixe affiché du programme de test est `1.22n1`.
[Publication officielle](https://github.com/marqs85/ossc/releases/tag/v1.22).

## Fonctions intégrées

- Préréglages vidéo Clean pixels, Arcade lines et RGB grille.
- Scanlines du moteur OSSC, masques NeoOSSC RGB grille, slot et shadow.
- Cadrage manuel 320 pixels ou 304 centrés sur une acquisition RGBS
  progressive avec mode optimisé 320 colonnes, sans changer la cadence.
- Seize combinaisons gamma/niveaux et quatre forces de filtre horizontal.
  Les six bits de réglage empruntent `misc_config[30:25]`. L'historique
  du filtre est effacé aux bordures et aux changements de configuration.
- Accueil dédié à la Neo Geo. Sur le LCD, chaque rubrique de l'accueil
  indique sa position. L'OSD affiche le titre et l'état de la source,
  puis la sélection sur une ligne distincte.

| Accueil | Contenu |
| --- | --- |
| Source RGBS | AV1 Péritel et AV3 RGBS |
| Cadre / zoom | 320 optimisé 2× à 6×, cadrage 320/304, bordures et ratio HDMI |
| Rendu CRT | Rendus rapides, scanlines, trois masques et réglage de leur intensité |
| Couleur | Gamma, niveaux numériques et adoucissement horizontal |
| Synchro RGBS | Filtres, seuils, tolérance et coast de l'OSSC |
| Profils Neo Geo | Chargement et sauvegarde flash/SD, retour aux valeurs initiales |

Les réglages de couleur restent désactivés par défaut et sont ignorés hors
AV1/AV3 RGBS progressif synchronisé. Les nouvelles entrées de profils 70–72
s'ajoutent à la table stock et reviennent à zéro si un ancien profil ne les
contient pas. Les indices stock de masques 0–9 sont conservés. Le moteur
rejette les indices hors plage et traite le masque désactivé même après
invalidation du cache du profil. La migration physique des profils, en
particulier depuis le firmware 1.12 du Bitfunx, reste à vérifier.

Les effets ci-dessus sont des implémentations NeoOSSC pour reproduire des
réglages visuels de type CRT. Le mode Wide Tolerance du RetroTINK 4K et la
synchro composite analogique correspondent à un autre travail.
[Notes publiques RetroTINK](https://retrotink-llc.github.io/firmware/4k.html).

## Vérifications jouées

- C hôte avec ASan/UBSan et `-Os` pour les menus, préréglages, mots de
  masques, indices hors plage et cadrage des modes 2× à 6×.
- Verilator 5.032 : 70 401 échantillons du bloc pixel, 131 072 pixels du
  FIR intégré et latence RGB externe inchangée à huit horloges. Deux
  mutations du branchement FIR ont été rejetées par l'oracle.
- GNU RISC-V 14.2.0 et Picolibc 1.8.10 : compilation et liaison du
  programme RV32EMC/ILP32E. Le test utilise les fichiers BSP du tag v1.22.
- Ibex et nouveau RTL vidéo dans le même Verilator. Le programme lié
  affiche `OSSC fw. 1.22n1`, verrouille AV1 à 264 lignes et passe par le
  nouveau menu. Le banc vérifie les six rubriques de l'accueil sur l'OSD,
  la pagination LCD et l'action AV1. L'action `<RGB grille>` écrit le
  motif en RAM et active son bit de configuration. Les données vidéo
  proviennent d'une mire RGBS.

Les résultats portent sur le programme CPU, le RTL et les modèles du
banc. La synthèse, le placement et les contraintes du Cyclone IV restent
à valider sous Quartus, puis les acquisitions sur la carte et le chemin de
mise à niveau/récupération depuis 1.12. Ne pas utiliser ce patch comme un
fichier de mise à jour SD.

## Reproduction locale

Appliquer le patch sur une copie propre du tag v1.22 et exécuter les tests
suivants depuis la racine de cette copie. `VERILATOR` peut pointer vers le
binaire à utiliser.

```sh
python3 tests/neogeo_crt/run_tests.py
python3 tests/neogeo_crt/run_framing_tests.py
python3 tests/neogeo_crt/run_column_tests.py
python3 tests/neogeo_pixel/run_tests.py
python3 tests/video_rtl/run_tests.py
python3 tests/video_rtl/check_fir_mutations.py
```

Dans l'environnement de test avec GCC 14, la compilation utilise `-std=gnu2x`
et `gcc-ar` pour les objets LTO. Le BSP est celui de l'amont inchangé.

```sh
touch software/sys_controller_bsp/bsp_timestamp
make -C software/sys_controller -j4 AR=riscv64-unknown-elf-gcc-ar \
  'APP_CFLAGS_USER_FLAGS=-fdata-sections -ffunction-sections -fshort-enums -fgnu89-inline -flto -msmall-data-limit=0 -std=gnu2x'
```

Pour le démarrage intégré, renseigner `OSSC_STOCK` avec une **seconde copie
propre** d'OSSC v1.22 (sous-modules récursifs), `NEOOSSC_BENCH` avec la
racine du banc NeoOSSC ou ses sources extraites du [lanceur](../../NeoOSSC_Windows11.pyw), et `OSSC_BIN`
avec le conteneur officiel `ossc_1.22-aud.bin`. Le test charge le programme
reconstruit uniquement dans la mémoire temporaire de simulation.

```sh
python3 tests/neogeo_crt/run_elf_cosim.py "$OSSC_STOCK" "$NEOOSSC_BENCH" "$OSSC_BIN" \
  software/sys_controller/mem_init/flash.bin /tmp/neoossc-crt-guest
```

Le banc enregistre `crt_guest.json`, les écritures Avalon et une trame
`neo-geo-home.ppm` contenant l'OSD réellement produit par le RTL vidéo.

Pour une nouvelle compilation compatible, le lanceur accepte le conteneur
`NEOSIM1`. Il contient, dans l’ordre, les 8 octets `NEOSIM1\0`,
les 32 octets de l’empreinte SHA-256 et les octets de
`software/sys_controller/mem_init/flash.bin`. Ce dernier correspond au
programme RISC-V lié à `0x02050000`. Conservez le vecteur de démarrage à
`0x02050080` et l’affichage initial `OSSC fw. 1.22nX` pour que le test
puisse reconnaître le démarrage. Lancez ensuite
`python NeoOSSC_Windows11.pyw --verifier-rom nouveau_firmware.bin` pour vérifier
l’intégrité, l’exécution et la réponse de la commande Menu.
