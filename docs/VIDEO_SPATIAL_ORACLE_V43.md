# v0.43 — correction de faux critères spatiaux et audit par trame

**18 novembre 2026 — NeoOSSC / OSSC Classic Bitfunx 1.8 / stock 1.12-aud.**

**État : Oracle C++ autonome réellement compilé et exécuté : PASS (données synthétiques).
OSSC stock RTL non exécuté : NOT_QUALIFIED. Firmware 1.12 non démarré.
flash_permission=false.**

## Anomalies confirmées dans le test v0.42

Une revue du code `tests/video_integrated_rtl/coordinate_oracle.h`
a mis en évidence deux défauts de qualification, corrigés avant d'utiliser
la vérification spatiale comme condition d'acceptation du banc :

1. **Offset artificiel :** `pass()` imposait
   `32<=dx<=80` et `18<=dy<=30`. Or `dx=56` provenait de l'essai
   autonome synthétique, **pas** d'une mesure du RTL 1.12.
   La configuration RTL originale utilise notamment H_SYNCLEN=28 ;
   aucune preuve ne permettait de transformer `56` en exigence stock.
   Le test strict **déduit désormais** le décalage à partir des
   pixels réellement observés et le rapporte sans le préjuger.
2. **Tolérance d'erreurs :** `99,5%` des pixels intérieurs
   pouvaient être corrects tout en autorisant des pixels corrompus.
   Le test exige désormais **100 % des pixels intérieurs**
   sur une seule translation `(dx,dy)`, sans tolérance.
   Tout pixel RGB avec une coordonnée décodable mais une translation
   incorrecte doit faire échouer le test.

## Nouveaux critères temporels

- `SpatialOracle::observe` prend un identifiant de trame
  (valeur par défaut 0 pour les anciens tests unitaires).
- Pour **chaque trame** : comptage exact des échantillons DE,
  unicité des coordonnées de sortie, unicité des coordonnées source,
  contrôle du nombre de pixels et refus des trames manquantes.
- La comparaison spatiale est commune à toutes les trames :
  une translation qui dérive d'un pixel d'une trame à la suivante
  échoue. L'intérieur exclut encore les pixels de bord, **mais les
  doublons de coordonnées sont recherchés sur l'intégralité des trames**.
- Le pilote stock RTL `test_linebuf_spatial.cpp` transmet au
  moteur les index des trois trames observées, appelle
  `pass(3*320*224,50000,3)` et affiche les compteurs de doublons.

**Limite :** les index de trames proviennent ici du raster d'entrée de
laboratoire et non d'une preuve indépendante du front VSYNC réel
du composant. Le nouveau critère peut refuser un flux valide si
le banc découpe les trames à une phase différente ; dans ce cas
il faudra mesurer les transitions de synchronisation du RTL, et non
élargir arbitrairement la tolérance.

## Exécution réelle du test autonome

Un compilateur **g++ 14.2.0** présent sur l'hôte a recompilé
le moteur et le test C++ avec
`-std=c++17 -O2 -Wall -Wextra -Werror`, puis l'exécutable a
terminé avec le code de retour 0 et la ligne :

```text
PASS NEOOSSC_V43_SPATIAL_CHECKER_SYNTHETIC_ONLY input_coordinates=101376 frame_pixels=71680 unique=71680 dominant_dx=56 dominant_dy=24 real_RTL_executed=false NOT_QUALIFIED
```

Les cas positifs testent le décalage arbitraire `(56,24)`,
mais également **`(28,24)`** sans changer le moteur, ainsi qu'un
rejeu de deux trames distinctes. Huit cas négatifs rejettent
les lignes décalées, colonnes répétées, RGB illisible, image figée,
nombre de pixels incorrect, **une seule couleur erronée mais
correctement décodable**, identifiants de trames répétés et
dérive de phase inter-trame d'un pixel.

Le texte précis de l'essai local et ses limitations est dans :
[`validation/video_spatial_v43/NATIVE_STRICT_ORACLE_RUN.txt`](../validation/video_spatial_v43/NATIVE_STRICT_ORACLE_RUN.txt).

Le modèle est **testé de façon autonome avec stimuli synthétiques**,
pas encore connecté à une exécution réussie du FPGA.

## CI GitHub découplée

`.github/workflows/host-validation.yml` dispose maintenant
d'un job supplémentaire `spatial-native` qui compile le test
C++ sans Verilator ni PyPI, vérifie les sources originales, puis
lance les tests de l'orchestrateur à sept étapes avec simulateurs
fictifs explicitement étiquetés comme tels.

Ce découplage permet de valider la logique du test même si
l'installation de Verilator échoue, **à condition qu'un runner
GitHub soit attribué**. La cause des échecs avant allocation
des runners est encore inconnue, et aucun PASS GitHub Actions
ne peut être revendiqué.

## Reprise de la qualification

1. Restaurer l'exécution des GitHub Actions puis exécuter réellement
   `VERILATOR=verilator python tests/video_integrated_rtl/run_tests.py --linebuf --spatial`.
2. Mesurer `it_x`, `it_y`, `it_de` et les fronts HS/VS, vérifier
   le découpage des trames puis les marges non utilisées par
   l'histogramme spatial.
3. Vérifier les deux horloges distinctes `PCLK_CAP/PCLK_OUT`,
   la vraie RAM Intel `altera_mf` et les conditions de collisions.
4. Poursuivre l'oracle externe CPU 1.12 : 16 Kio M9K
   `0x12000` et `0x14000` toujours absents et
   exécution authentique historiquement bloquée à `PC=0x14966`.

**Aucune opération de flashage. État : `NOT_QUALIFIED`.**
