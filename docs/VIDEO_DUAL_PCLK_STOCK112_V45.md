# v0.45 — horloges de capture et de sortie séparées du RTL OSSC 1.12

Date : 18 novembre 2026. Cible : OSSC Classic/Bitfunx PCB 1.8,
firmware stock 1.12-aud ; source immuable
[`marqs85/ossc@429b0f7`](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536).

**Résultat réel : planificateur des deux horloges compilé et exécuté avec g++ :
PASS synthétique. Chaîne Verilator OSSC NON exécutée. NOT_QUALIFIED ;
FW112_BOOTED=false ; flash_permission=false.**

## Raccordement exact, sans toucher au RTL officiel

Dans `tests/video_integrated_rtl/neoossc_rtl_video_link.sv`, le paramètre
`SEPARATE_CLOCKS` vaut **0 par défaut** : tous les tests précédents continuent
d'utiliser `clk` pour la capture et la sortie. Avec
`SEPARATE_CLOCKS=1` :

```text
clk      ─── tvp7002_frontend.PCLK_i ──────────┐
             scanconverter.PCLK_CAP_i           ├── linebuf_top.PCLK_CAP_i
             [RAM write / linebuf.v wrclock] ───┘

clk_out  ─── scanconverter.PCLK_OUT_i ──────────┐
             [RAM read / linebuf.v rdclock]     ├── sortie enregistrée RGB/DE/X/Y
             [sync, scanlines, vidéo numérique]─┘
```

Le RTL `reference112/rtl/{tvp7002_frontend,scanconverter,
linebuf_top,linebuf}.v` demeure **strictement identique** à la source
officielle. La RAM Intel `altsyncram` utilise toujours le modèle
comportemental TEST-ONLY, pas la bibliothèque `altera_mf`.

Le lancement expérimental est :

```sh
VERILATOR=verilator python tests/video_integrated_rtl/run_tests.py --linebuf --dual-clock
```

Le lanceur compile avec `-GUSE_LINEBUF=1` et
`-GSEPARATE_CLOCKS=1`, puis instancie
`test_linebuf_dualclock.cpp`. Ce pilote déplace explicitement
l'horloge simulée `VerilatedContext::timeInc` aux fronts calculés par
`dual_clock_schedule.h`. Les fronts de capture et de sortie sont
des événements **distincts** : période de capture **400 unités**,
période de sortie **400 unités** et phase initiale **100 unités**
(90°). Les pixels d'entrée évoluent uniquement aux fronts de
capture ; les pixels de sortie sont lus uniquement aux fronts
de sortie. Les 3 trames complètes sont mesurées depuis les
coordonnées et DE du vrai pipeline stock avec
`output_frame_capture.h`.

**Attention :** des horloges à période égale et à phases
différentes sont des domaines numériques distincts, mais
**ne constituent pas un essai de tolérance à des fréquences
indépendantes**. Le mode `--clock-slip` impose une période
de sortie **401** unités en conservant 400 en entrée. Ce mode
sert au **diagnostic de dérive et de coïncidence quantifiée** ;
il n'autorise aucun succès de qualification de CDC/PLL.
Toute coïncidence d'événements provoque le refus de la
validation numérique, faute de modèle métastable authentique.

## Résultat réellement obtenu sans Verilator

Le même algorithme de planification est partagé, **à l'identique**,
avec un exécutable C++ natif autonome :

```sh
g++ -std=c++17 -O2 -Wall -Wextra -Werror \
  -Itests/video_integrated_rtl \
  tests/video_integrated_rtl/test_dual_clock_schedule.cpp \
  -o /tmp/neoossc_clock_schedule_v45
/tmp/neoossc_clock_schedule_v45
```

Sortie effectivement obtenue sur cet hôte Debian 13 (g++ 14.2.0) :

```text
PASS NEOOSSC_V45_DUAL_CLOCK_SCHEDULER_SYNTHETIC_ONLY cap_edges=1000 output_edges=1000 nominal_phase_units=100 skew_period_units=401 skew_output_edges=998 skew_coincident_events=2 real_verilator_executed=false timing_closure_qualified=false NOT_QUALIFIED
```

Les deux sources exécutées ont les empreintes exactes des
blobs GitHub :

| Fichier | SHA du blob Git |
|---|---|
| `dual_clock_schedule.h` | `83fd81f7734a2d0a33a317070683357601139f0f` |
| `test_dual_clock_schedule.cpp` | `cdfddd61ec39f6a6d2026cc0876d39f5c403fb84` |

[Journal de test v0.45](../validation/video_spatial_v45/NATIVE_DUAL_PCLK_SCHEDULER_RUN.txt).

Ce PASS démontre **uniquement** l'ordre et la périodicité des fronts
de ce pilote C++ ; il ne démontre pas qu'un seul pixel ait réellement
traversé l'OSSC en simulation Verilog.

## Porte de non-régression et état d'exécution réel

L'agrégateur numérique contient **huit étapes**, la septième
(index 6) exigeant le vrai Verilator `--linebuf --dual-clock`.
Un échec de cette étape bloque toute validation, même si
les tests mono-horloge réussissent. Son JSON distingue
`linebuf_separate_pclk_phase_executed` de
`linebuf_independent_frequency_qualified=false`,
`altera_mf_vendor_model_executed=false` et
`flash_permission=false`.

Un test natif C++ dans le job GitHub Actions `spatial-native`
vérifie le planificateur sans installer Verilator.

**Essais d'exécution de Verilator :**
- `verilator`, `iverilog`, `yosys` absents du conteneur.
- L'accès réseau local échoue à résoudre les hôtes Debian,
  empêchant l'installation de paquets.
- Le paquet Debian 13 `verilator_5.032-1+b2_amd64.deb`
  a été localisé publiquement, mais son téléchargement a échoué.
- Une relance réelle du job de GitHub Actions 44415346649
  (tentative **2**) a été acceptée par l'API, puis a de nouveau
  échoué **avant allocation du runner** (`runner_id=0`,
  `steps=[]`). Aucun test Verilator n'a été exécuté.

Aucune cause racine de l'échec du runner n'a été établie :
il serait trompeur d'inférer une raison de facturation ou de quotas
à partir du seul symptôme.

## CPU stock 1.12 : recherche d'oracle indépendant

La même intervention a revérifié **tous les 344 éléments**
du Git tree officiel v1.12 (`429b0f7`), plusieurs branches
amont, la release GitHub par tag et les recherches de code.
Aucun **ELF CPU exact** ni
`software/sys_controller/mem_init/sys_onchip_memory2_0.hex`
compilé de ce build n'a été identifié. L'unique
`epcq_controller_0.hex` stocké sous `mem_init` fait **12 octets**
et n'est **pas** un programme CPU.

Le constat sourcé et borné de cette recherche est
[`validation/m9k_v45/official_112_cpu_oracle_source_audit.json`](../validation/m9k_v45/official_112_cpu_oracle_source_audit.json).

Les **16 Kio** `0x12000..0x15fff` restent inconnus ; aucun
octet n'a été créé, requalifié ni injecté dans le guest.
Le pipeline existant `independent_elf_oracle.py` /
`dual_oracle.py` pourra vérifier une image CPU 1.12
indépendante si elle est découverte, avec deux ancrages M9K,
64 plans de bits et refus des équivoques.

## Critères de la prochaine vraie validation

- Exécuter les huit étapes sur une machine avec Verilator ;
  récupérer un `PASS/FAIL` **réel et les premiers écarts**
  du canal mémoire et des deux PCLK.
- Ensuite faire varier la fréquence des deux clocks dans une
  simulation mesurable, avec un modèle `altera_mf` officiel,
  et comparer les scénarios RGBS AES/PLL.
- Obtenir une source CPU indépendante **exactement correspondante**
  avant toute écriture des blocs M9K manquants ou tout essai de
  démarrage à `PC=0x14966`.

**NE PAS FLASHER. État : NOT_QUALIFIED.**
