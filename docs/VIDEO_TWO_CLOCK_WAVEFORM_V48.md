# NeoOSSC v0.48 — impulsions PCLK_CAP / PCLK_OUT à durée finie

20 novembre 2026. OSSC Classic Bitfunx 1.8, firmware 1.12-aud. **NOT_QUALIFIED.**

## Défaut et correctif

Le pilote v0.47 de simulation RTL activait et désactivait chaque horloge
lors de la même évaluation temporelle : la largeur de l'état haut était
**nulle**. Le C++ recevait des fronts montants ordonnés, mais ce montage
n'exprimait pas deux formes d'onde indépendantes réalistes.

Le nouveau `tests/video_integrated_rtl/dual_clock_waveform.h` programme
**toutes les transitions** : capture montante, capture descendante,
sortie montante et sortie descendante. Les fronts de capture sont
espacés de 400 unités de temps numérique. Leur durée haute vaut
200 unités. La sortie nominale a aussi une période de 400 unités
avec durée haute de 200 ; la phase de sortie varie de 1 à 399.
Le mode de glissement 401 unités donne 200 unités hautes et 201 basses.

Les deux domaines sont distincts ; les événements à horodatage
identique sont ordonnés de manière déterministe :
descendant CAP, descendant OUT, montant CAP, montant OUT.
Cela **ne résout pas la métastabilité** et n'implique aucune
garantie sur les contraintes physiques Intel.

Le pilote `test_linebuf_dualclock.cpp` :
- n'injecte un nouveau pixel et ne compte `fe_de/lb_write_event`
  que lors des montées de **PCLK_CAP** ;
- ne lit `it_de/RGB/X/Y` que lors des montées de **PCLK_OUT** ;
- produit réellement les descentes des deux horloges à
  des instants distincts, puis vérifie
  `cap_falls==cap_cycles` et `out_falls==out_cycles` ;
- refuse les collisions de **fronts montants**, sans confondre
  ces collisions avec une montée de OUT en face d'une descente CAP ;
- conserve les sept déphasages du lot v0.46 et la validation
  strictement bloquante.

Le Verilog `reference112/rtl` reste **inchangé**.

## Test C++ réellement exécuté

```bash
g++ -std=c++17 -O2 -Wall -Wextra -Werror \
 -Itests/video_integrated_rtl \
 tests/video_integrated_rtl/test_dual_clock_waveform.cpp \
 -o /tmp/neoossc_waveform_v48
/tmp/neoossc_waveform_v48
```

Résultat obtenu :

```text
PASS NEOOSSC_V48_TWO_CLOCK_FINITE_DUTY_SYNTHETIC_ONLY tested_phases=7 cap_rises=1000 cap_falls=1000 out_rises=1000 out_falls=1000 slow_out_edges=998 fast_out_edges=2000 skew_posedge_collisions=2 rejected_invalid_configs=6 high_width_cap=200 real_verilator_executed=false NOT_QUALIFIED
```

Les fichiers compilés ont les mêmes Git blob SHA que le dépôt :
- `dual_clock_waveform.h` : `c6b5f7059863fee477f1c48403c4898282db23e7`
- `test_dual_clock_waveform.cpp` : `18b0054251518d84dedb28966cc240ecaf8087b2`

Le test comprend sept phases nominales, 1000 fronts montants et
descendants CAP et OUT par phase, deux périodes OUT supplémentaires
(401 et 200 unités) et six entrées dangereuses rejetées.
Le test autonome ne simule aucun FPGA.

[Journal réel](../validation/video_spatial_v48/NATIVE_FINITE_DUTY_WAVEFORM_RUN.txt).

## Portes de qualification

Le `spatial-native` GitHub Actions compile le test sans Verilator.
L'agrégateur en huit étapes expose
`linebuf_finite_pclk_waveform_executed` seulement si la vraie
étape RTL de balayage revient **PASS**. Les timings
`altera_mf`, PLL, TVP7002 analogique, sortie IT6613 TMDS et
synchronisation Neo Geo AES restent non qualifiés.

**Blocage externe :** `verilator` absent, téléchargement de wheel
PyPI impossible, jobs GitHub sans runner (issue
[GitHub #2](https://github.com/nic034/neoossc/issues/2)).
La simulation du vrai Verilog OSSC v1.12 n'a **pas** été exécutée.

**Blocage CPU :** les 16 Kio des deux blocs M9K
`0x12000` et `0x14000` restent non reconstruits par oracle
indépendant. Aucun octet synthétique n'est admissible.

**FW112_BOOTED=false ; flash_permission=false ; NOT_QUALIFIED.**
