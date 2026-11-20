# NeoOSSC v0.49 — temps d'établissement des entrées RGB/HS/VS

**20 novembre 2026 — OSSC Classic 1.8 Bitfunx, base firmware officiel 1.12-aud.**

**Résultat : le test C++ natif du stimulus passe sur 7 déphasages. La simulation Verilator réelle du RTL OSSC 1.12 reste non exécutée. `NOT_QUALIFIED`, `flash_permission=false`.**

## Défaut corrigé dans le banc v0.48

Le pilote `test_linebuf_dualclock.cpp` plaçait `tvp_r/g/b` et
`tvp_hs/vs` **au moment exact du front montant PCLK_CAP** :
le niveau échantillonné était certes calculé, mais le banc ne
modélisait aucun temps d'établissement des signaux vidéo numériques.

La sortie pouvait ainsi paraître fonctionnelle dans un modèle événementiel
même si l'interface de capture était alimentée avec un timing irréaliste.

Le banc v0.49 utilise `capture_input_setup.h` :

- Le tout premier pixel est initialisé avant la première évaluation.
  Sa montée au temps zéro est **explicitement non qualifiée** comme
  temps d'établissement ; elle tombe dans la période de chauffe.
- Chaque front montant CAP vérifie que le pixel attendu a été préparé
  **exactement 200 unités de temps** plus tôt.
- Après chaque front descendant CAP, les valeurs **du prochain pixel**
  et de ses signaux HS/VS sont écrites puis évaluées dans le banc.
  Elles restent stables jusqu'au prochain front montant CAP.
- Les pixels suivent le raster synthétique original `384×264`,
  et `encode_position(x,y)` du banc existant est réutilisé sans
  modifier le Verilog OSSC.
- Chaque oubli de préparation, changement trop tardif ou saut d'index
  de pixel provoque un refus par le contrôleur.

Ce générateur ne remplace pas le TVP7002 analogique : il assure uniquement
un contrat temporel numérique de laboratoire pour sa sortie parallèle.

## Preuve locale réellement exécutée

Compilation sur Debian, `g++ 14.2.0`, `-std=c++17 -O2 -Wall -Wextra -Werror` :

```sh
g++ -std=c++17 -O2 -Wall -Wextra -Werror \
  -Itests/video_integrated_rtl \
  tests/video_integrated_rtl/test_capture_input_setup.cpp \
  -o /tmp/neoossc_capture_input_setup_v49
/tmp/neoossc_capture_input_setup_v49
```

Résultat observé :

```text
PASS NEOOSSC_V49_CAPTURE_INPUT_SETUP_SYNTHETIC_ONLY phases=7 qualified_rises=6993 falling_pixel_updates=6993 opposite_edge_coincidences=1000 setup_ticks=200 real_RTL_executed=false NOT_QUALIFIED
```

Les **7 phases** testées sont 1, 50, 100, 199, 200, 300 et 399 unités.
Chacune compte 1000 fronts CAP ; seul le tout premier est de démarrage
à temps zéro et ne reçoit pas de garantie artificielle d'établissement.
Les **999 suivants par phase**, soit **6993 mesures**, possèdent tous
leur préparation par le front descendant précédent.

Le test fait échouer volontairement une capture non initialisée,
un échantillonnage sans préparation, une écriture au même front que
la capture, un setup inférieur à 200 unités, une séquence de pixels
désordonnée et une écriture hors du front descendant. Il valide
également le retour `x=0,y=0` après une trame d'entrée.

Les sources compilées ont été vérifiées par `git hash-object` et
comparées aux blobs exacts de `main` :

| Fichier | Git blob SHA1 |
|---|---|
| `coordinate_oracle.h` original | `b7ce4e3c22b04e32037fa5731d2e3264922fd90e` |
| `dual_clock_waveform.h` v0.48 | `c6b5f7059863fee477f1c48403c4898282db23e7` |
| `capture_input_setup.h` nouveau | `5702141a124233b3caf370059c6217787b8dfd27` |
| `test_capture_input_setup.cpp` | `7881410ca668a0e9ccf86b70ea33c85959974c2c` |

Le test C++ natif v0.48 des impulsions CAP/OUT à largeur finie a
**également été recompilé et exécuté : PASS**, sans régression constatée.

[Journal des deux tests réellement exécutés](../validation/video_spatial_v49/NATIVE_CAPTURE_SETUP_RUN.txt).

## Intégration RTL et limites

`test_linebuf_dualclock.cpp` consomme maintenant le même
`CaptureInputSetup` testé en natif. Les écritures des entrées TVP
n'apparaissent plus dans la branche montant CAP ; les témoins
`fe_de/lb_write_event` restent mesurés seulement sur CAP et les
pixels de sortie sur OUT.

Les assertions de provenance dans `test_vendor_fidelity.py`
surveillent explicitement le maintien de cette séparation.
Le job GitHub `spatial-native` contient le nouveau test C++
et la porte numérique en huit étapes expose
`tvp_cap_input_setup_verified_rtl` **uniquement après succès
de la vraie étape Verilator à deux horloges**. Le premier pixel
reste marqué non qualifié.

**À ne pas interpréter comme validation :** l'absence locale
de Verilator/iverilog et l'échec d'attribution de runners GitHub
(issue [#2](https://github.com/nic034/neoossc/issues/2))
empêchent encore l'exécution du HDL officiel 1.12. Les timings
`altera_mf`, les deux PLL matérielles, les métastabilités,
le TVP7002 analogique, l'IT6613 TMDS et le boot RV32E ne
sont toujours pas démontrés.

Les deux blocs M9K CPU `0x12000` et `0x14000` (16 Kio)
demeurent sans oracle source indépendant. Aucun octet n'a été
fabriqué et aucune image flashable n'a été générée.

**FW112_BOOTED=false — flash_permission=false — NOT_QUALIFIED.**
