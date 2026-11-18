# v0.46 — déphasages des deux PCLK et correction de la porte RTL

Date : **19 novembre 2026**. Périmètre : NeoOSSC, OSSC Classic 1.8 / Bitfunx, `marqs85/ossc` officiel firmware 1.12-aud épinglé à `429b0f720178f98e96b7ab63ff79934ed6026536`.

**Statut : test natif des horloges réellement exécuté : PASS (synthétique). Simulation du RTL stock sous Verilator : NON EXÉCUTÉE. NOT_QUALIFIED ; FW112_BOOTED=false ; flash_permission=false.**

## Régression existante détectée et corrigée

La commande `tests/video_integrated_rtl/run_tests.py` effectue d'abord les assertions de provenance de `test_vendor_fidelity.py`, avant de compiler. Deux assertions exigeaient encore exactement
`p.error("--gradient/--spatial requires --linebuf")`, alors que le vrai lanceur v0.45 utilisait `p.error("--gradient/--spatial/--dual-clock requires --linebuf")`.

**Conséquence vérifiée par lecture des fichiers : tous les modes RTL échouaient dès l'autotest de provenance**, même si Verilator avait été installé. Les deux assertions ont été corrigées, ainsi que les références obsolètes au schéma et à l'artefact v0.45.

## Test vidéo étendu à sept phases

Le pilote `test_linebuf_dualclock.cpp` accepte maintenant `--phase-units=N` où `N` doit être compris **entre 1 et 399**. Un module partagé `dual_clock_schedule.h` calcule les fronts de capture et de sortie. Les périodes nominales sont de **400 unités** chacune.

Le lanceur `--phase-sweep` compile **une fois** le RTL d'origine, puis lance **sept processus distincts**, avec les phases `1, 50, 100, 199, 200, 300, 399`. Le code de sortie de **chaque** simulation est contrôlé ; toute phase en échec fait échouer la porte de validation.

```sh
VERILATOR=verilator python tests/video_integrated_rtl/run_tests.py \
  --linebuf --dual-clock --phase-sweep

# Diagnostic d'une dérive de période (pas une preuve de tolérance de CDC) :
VERILATOR=verilator python tests/video_integrated_rtl/run_tests.py \
  --linebuf --dual-clock --clock-slip --phase-units 100
```

La 8e étape de l'agrégateur `tools/validate_video_chain_v36.py` impose le **balayage complet**. Le schéma de sortie v0.46 sépare `linebuf_output_phase_sweep_executed` de `linebuf_independent_frequency_qualified=false`. Le drapeau `flash_permission=false` demeure invariant.

Les fichiers RTL officiels restent intacts. Le modèle de `altsyncram` reste **TEST-ONLY**, sans qualification des collisions ni du timing Intel.

## Résultat réellement exécuté sans simulateur HDL

Le moteur `dual_clock_schedule.h` est compilé et exécuté avec un test C++ natif `test_dual_clock_schedule.cpp` sur **les mêmes sources exactes que GitHub**. Commandes :

```sh
g++ -std=c++17 -O2 -Wall -Wextra -Werror \
  -Itests/video_integrated_rtl \
  tests/video_integrated_rtl/test_dual_clock_schedule.cpp \
  -o /tmp/neoossc_phase_sweep_v46
/tmp/neoossc_phase_sweep_v46
```

Sortie réellement mesurée :

```text
PASS NEOOSSC_V46_PHASE_SWEEP_SYNTHETIC_ONLY cap_edges=1000 output_edges=1000 nominal_phase_units=100 skew_period_units=401 skew_output_edges=998 skew_coincident_events=2 phase_cases=7 rejected_invalid_configs=5 real_verilator_executed=false timing_closure_qualified=false NOT_QUALIFIED
```

Les essais positifs vérifient sept décalages sans coïncidence à période égale. Cinq entrées dangereuses (taille de simulation nulle, période nulle, phase nulle, phase hors plage, dépassement d'entier sur la durée) sont rejetées. À période de sortie **401** unités, deux coïncidences numériques de fronts ont été détectées sur la fenêtre d'essai.

Empreintes Git des **sources réellement exécutées** :

| Source | Git blob SHA1 |
|---|---|
| `tests/video_integrated_rtl/dual_clock_schedule.h` | `35f1fa6cd22f3f49b984e8642a45763c8ee0d54b` |
| `tests/video_integrated_rtl/test_dual_clock_schedule.cpp` | `6ac2aef6ba1d8f7edb67ee143d44c507d10c3db7` |

[Journal d'exécution natif v0.46](../validation/video_spatial_v46/NATIVE_PHASE_SWEEP_RUN.txt).

## Pourquoi Verilator ne tourne toujours pas

- Le binaire `verilator` n'existe pas dans cet environnement d'exécution, pas plus que `iverilog`.
- Le téléchargement d'une wheel Linux Verilator 5.48.0 depuis PyPI a échoué ; la wheel a été identifiée et son empreinte consultée, mais **aucune exécution** n'est possible par cette voie ici.
- Les GitHub Actions du dépôt échouent encore **avant allocation d'un runner** : les jobs restent `runner_id=0, steps=[]`. Ces symptômes ne permettent pas, sans les annotations ou la facturation associées au compte, de conclure à une cause unique.
- Le workflow GitHub inclut désormais le test natif à sept phases, mais ne l'a **pas exécuté** sur GitHub tant que cette panne d'allocation persiste.

Il ne faut donc **pas** annoncer que les sept phases du véritable RTL ont été exécutées : seul le composant de planification a passé les tests natifs.

## CPU authentique M9K — blocage inchangé

La source officielle v1.12, les branches et les outils de reconstruction ont été révisés au lot v0.45 : **aucun ELF/HEX CPU indépendant exact** n'a été trouvé. Les deux blocs logiques **0x12000 et 0x14000** (8 Kio chacun) restent non reconstruits ; le programme RV32E authentique ne boote pas entièrement. Ni un nouveau JIC de contenu équivalent, ni une recompilation non attestée, ni une table remplie de zéros ne constitue une preuve suffisante.

[Audit des preuves CPU v0.45](../validation/m9k_v45/official_112_cpu_oracle_source_audit.json).

**Prochain passage obligé : obtenir un runner fonctionnel ou un hôte pouvant exécuter Verilator, relever les premières traces RTL numériques, puis poursuivre le remappage M9K sur un oracle indépendant. Aucune opération de flash.**
