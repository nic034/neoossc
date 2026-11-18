# v0.44 — mesure de trames à la sortie du RTL OSSC 1.12

Date : **18 novembre 2026**. Banc **NeoOSSC** (OSSC Classic 1.8 / firmware stock 1.12-aud).

**État : test C++ natif sur données synthétiques réellement exécuté : PASS. Exécution
du Verilog stock non obtenue : NOT_QUALIFIED / FW112_BOOTED=false /
flash_permission=false.**

## Défaut précis corrigé dans v0.43

Dans `tests/video_integrated_rtl/test_linebuf_spatial.cpp`, le test
identifiait les trames par `unsigned(n/FRAME-WARMUP)` : cette expression
dépendait **exclusivement du compteur de cycles à l'entrée du banc**.
Les pixels contrôlés, eux, venaient du bus de sortie de l'authentique
`scanconverter.v` après son pipeline, sa synchronisation et la
mémoire de lignes. Une différence de phase entrée/sortie pouvait répartir
une image valide entre deux faux index de trame, créant un échec
de non-régression injustifié.

Ce changement ne modifie **aucun fichier Verilog stock 1.12**.

## Correctif technique

Un nouvel observateur C++ **réutilise**
`coordinate_oracle.h` :
`tests/video_integrated_rtl/output_frame_capture.h`.

Il consomme seulement les sorties enregistrées dans
`neoossc_rtl_video_link.sv` :

- `it_de` indique un pixel actif ;
- `it_x` et `it_y` donnent la position de sortie correspondante ;
- `it_r/g/b` sont inversés pour déterminer les coordonnées RGB d'origine ;
- `it_vs` est observé indépendamment pour compter les fronts de synchronisation.

Le premier début d'image de sortie **`DE=1, x=0, y=0`** ouvre
la capture ; les pixels d'une trame partielle antérieure sont ignorés.
La capture exige ensuite **une image complète de 320×224 pixels**
avec coordonnées strictement croissantes dans l'ordre du raster.
Les pixels DE supplémentaires entre deux trames complètes sont
refusés. La trame suivante commence uniquement au prochain
`DE=1, x=0, y=0`. Les trames reçoivent leurs index depuis cet
observateur **de sortie**, jamais depuis `n/FRAME`.

Le détecteur emploie le `SpatialOracle` strict v0.43 :
chaque trame doit contenir 71 680 coordonnées source et sortie
uniques, et tous les pixels intérieurs doivent présenter la
même translation `(dx,dy)` entre entrée et sortie.

Le pilote connecté dispose d'une fenêtre de **5 trames de cycles
d'entrée** après les **4 trames initiales d'établissement**,
pour permettre d'observer **3 trames complètes de sortie** même
avec un décalage de pipeline. Seules les **3 trames de sortie
complètes** sont utilisées pour la qualification ; aucune
correspondance entrée/sortie au cycle près n'est supposée.

## Contrôles natifs exécutés

Sources de l'exécutable :
`tests/video_integrated_rtl/test_output_frame_capture.cpp`
et `output_frame_capture.h` (plus `coordinate_oracle.h`).

Commande reproductible sous Linux équipé de g++ :

```sh
g++ -std=c++17 -O2 -Wall -Wextra -Werror \
  -Itests/video_integrated_rtl \
  tests/video_integrated_rtl/test_output_frame_capture.cpp \
  -o /tmp/neoossc_output_frame_v44
/tmp/neoossc_output_frame_v44
```

Résultat réellement obtenu sur l'hôte de développement, avec g++ 14.2.0 :

```text
PASS NEOOSSC_V44_OUTPUT_FRAME_CAPTURE_SYNTHETIC_ONLY completed=3 pixels=215040 ignored_prefix=130 output_vs_falls=3 real_RTL_executed=false NOT_QUALIFIED
```

Le test positif valide le début d'image partiel ignoré
(**130 pixels**), trois images de sortie complètes, et les
fronts VSYNC synthétiques. Les scénarios négatifs rejettent :
un pixel manquant dans la deuxième image, une coordonnée
désordonnée, une dérive de phase RGB inter-trame, un pixel
actif inattendu entre deux images, et une image complète
manquante lorsque trois sont exigées.

Pour éviter toute confusion entre sources locales et dépôt,
les SHA Git **des trois fichiers** ont été calculés localement
et comparés aux blobs GitHub :

| Fichier | Blob Git SHA1 |
|---|---|
| `coordinate_oracle.h` | `b7ce4e3c22b04e32037fa5731d2e3264922fd90e` |
| `output_frame_capture.h` | `e6fbb9fee33389e8a85acd45d437e1a58cf70989` |
| `test_output_frame_capture.cpp` | `126d6de731345bb521c904a4317c8b9a4ece50d5` |

[Journal réel du banc natif v0.44](../validation/video_spatial_v44/NATIVE_OUTPUT_FRAME_CAPTURE_RUN.txt).

## Intégration et ce qui reste non démontré

Le test Verilator se lance, **quand les outils HDL sont disponibles** :

```sh
VERILATOR=verilator python tests/video_integrated_rtl/run_tests.py \
  --linebuf --spatial
```

Le contrôleur global conserve sept étapes ; le rapport JSON
distingue `linebuf_spatial_frame_delimiter=registered_output_de_xy`
de `linebuf_output_frames_confirmed`, ce dernier restant faux
tant que la simulation RTL de l'étape spatiale n'a pas réussi.

Un job GitHub Actions autonome `spatial-native` compile et
exécute maintenant **les deux** tests C++ synthétiques, en plus des
contrôles Python, sans dépendre de l'installation de Verilator.
Attention : les workflows GitHub consultés échouent toujours **avant**
attribution d'un runner (`runner_id=0`, `steps=[]`). Aucune
réussite de CI ou de simulation RTL n'est revendiquée.

**Limite de validité du nouvel oracle :** il exige que le pixel
actif `x=0,y=0` corresponde au début de la vraie fenêtre DE ;
il faut vérifier cette hypothèse sur les traces du RTL original.
Les fronts `it_vs` sont comptés mais ne servent pas encore de
preuve de la phase absolue. Si le vrai RTL diffère, il faudra
corriger le détecteur à partir de mesures vérifiables, non
assouplir arbitrairement le test.

Le modèle mémoire `altsyncram` reste un modèle de laboratoire,
sans référence de timing Intel, et le TVP7002 analogique,
les deux horloges indépendantes PCLK, le IT6613 TMDS, et la
mémoire CPU officielle manquante (16 Kio aux adresses
`0x12000` et `0x14000`) restent hors qualification.

**NE PAS FLASHER. `NOT_QUALIFIED`.**
