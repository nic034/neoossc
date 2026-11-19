# NeoOSSC v0.47 — correction des compteurs PCLK_CAP / PCLK_OUT

**20 novembre 2026 — OSSC Classic Bitfunx 1.8 / firmware stock 1.12-aud.**

**État : test C++ natif réellement exécuté : PASS (stimuli synthétiques).
Test Verilator des fichiers RTL officiels : NON EXÉCUTÉ.
`NOT_QUALIFIED` ; `FW112_BOOTED=false` ; `flash_permission=false`.**

## Défaut constaté à la lecture du banc v0.46

Le pilote `tests/video_integrated_rtl/test_linebuf_dualclock.cpp` s'appuie
sur deux horloges explicitement séparées :
`clk = PCLK_CAP` (TVP7002 et écriture du linebuffer) et
`clk_out = PCLK_OUT` (lecture mémoire et sortie vidéo).

Mais le code relevait `d.fe_de` et `d.lb_write_event`
à **chaque front de sortie**, et non à chaque front de capture.
Lorsque les fréquences sont différentes, cela peut **compter deux fois
ou manquer** des événements liés à l'écriture de RAM. Même lorsque les
fréquences sont égales, cela ne prouve pas le comportement temporel
de l'interface de capture.

**Correction :**
- Ajouter `capture_domain_witness.h` sans modifier le Verilog original.
- Appeler `witness.capture_rising(d.fe_de,d.lb_write_event)`
  juste après `d.clk=1; d.eval()` : exclusivement dans la branche
  de l'horloge de capture.
- Appeler `witness.output_rising(d.it_de)` juste après le front
  `d.clk_out=1; d.eval()` : exclusivement dans la branche de
  l'horloge de sortie.
- N'ouvrir les compteurs qualifiés qu'après **200 cycles CAP** dans le
  test autonome, ou quatre trames CAP dans le pilote RTL.
- Imposer les seuils d'activité du TVP et des écritures RAM **dans le
  domaine CAP** (`sufficient_capture_traffic`), indépendamment du
  nombre de fronts OUT.
- Renforcer `test_vendor_fidelity.py` pour interdire la réintroduction
  de lectures `fe_de/lb_write_event` dans la branche OUT.

## Test autonome réellement exécuté

Le fichier `test_capture_domain_witness.cpp` réutilise
**le planificateur v0.46 existant** pour créer trois scénarios :

| Période PCLK_OUT (PCLK_CAP = 400) | Fronts OUT | DE frontend CAP | Écritures RAM CAP |
|---|---:|---:|---:|
| 400 (nominale) | 1000 | 200 | 114 |
| 401 (plus lente) | 998 | 200 | 114 |
| 200 (plus rapide) | 2000 | 200 | 114 |

Le test vérifie aussi les comptages de pixels DE sur OUT,
les bornes d'établissement du banc et le refus de seuils de trafic
supérieurs aux mesures effectives.

Commande reproductible, sans Verilator :

```sh
g++ -std=c++17 -O2 -Wall -Wextra -Werror \
  -Itests/video_integrated_rtl \
  tests/video_integrated_rtl/test_capture_domain_witness.cpp \
  -o /tmp/neoossc_v47_capture_domain
/tmp/neoossc_v47_capture_domain
```

**Sortie réellement obtenue** (g++ 14.2.0, code de retour 0) :

```text
PASS NEOOSSC_V47_CAPTURE_DOMAIN_WITNESS_SYNTHETIC_ONLY cap_edges=1000 cap_frontend_de=200 cap_linebuf_writes=114 nominal_out_edges=1000 slow_out_edges=998 fast_out_edges=2000 real_RTL_executed=false NOT_QUALIFIED
```

Les empreintes Git des fichiers compilés ont été calculées et
comparées aux blobs enregistrés sur GitHub :

| Source | Git blob SHA1 |
|---|---|
| `capture_domain_witness.h` | `2cbf497c2d119ec5815e221025e1cd14fef56573` |
| `test_capture_domain_witness.cpp` | `612b608a757de5edfc184103e4bdf530d1598a18` |
| `dual_clock_schedule.h` (v0.46, réutilisé) | `35f1fa6cd22f3f49b984e8642a45763c8ee0d54b` |

[Journal source et sortie d'exécution](../validation/video_spatial_v47/NATIVE_CAPTURE_DOMAIN_WITNESS_RUN.txt).

Le nouveau test a été ajouté au job GitHub `spatial-native`,
sans dépendance à Verilator ni à PyPI, mais ce job ne peut
s'exécuter tant que les runners échouent avant l'allocation.

## Timeout de la vraie simulation

La porte `tools/validate_video_chain_v36.py` imposait **300 s**
par étape, y compris pour compiler une fois le RTL puis lancer
**sept processus** Verilator avec un délai potentiel de 90 s chacun.
Cette enveloppe pouvait interrompre une exécution légitime avant
son terme.

Le lot v0.47 donne **1200 s distincts** à la septième étape RTL
(index 6), et conserve **300 s** pour chacune des autres étapes.
L'option CLI `--phase-timeout` accepte **900 à 1800 s**.
Deux tests Python ont été ajoutés pour contrôler le délai
effectivement transmis et le refus d'un faux succès quand le
balayage dépasse cette durée.

**Attention :** il s'agit d'un correctif de capacité d'exécution,
**pas** d'un résultat Verilator réussi. Le seuil de timeout
n'est pas une preuve de simulation.

## État de qualification

- Logiciel C++ observateur : **test autonome PASS**.
- RTL stock v1.12, `linebuf_top`, `linebuf.v`, capture/lecture
  à deux horloges : **non exécutés par Verilator dans cet environnement**.
- RAM Intel `altera_mf`, collision de ports, CDC métastable, PLL :
  **non qualifiés**.
- TVP7002 analogique, synchronisation RGBS Neo Geo AES,
  IT6613 TMDS/HDMI : **non qualifiés**.
- CPU RISC-V original 1.12 : deux blocs M9K `0x12000` et `0x14000`
  de 8 Kio chacun toujours sans référence indépendante authentifiée.

Le blocage GitHub Actions (sans runner attribué, `steps=[]`)
est suivi dans [l'issue P0 #2](https://github.com/nic034/neoossc/issues/2).

**Aucun flashage sur la carte Bitfunx 1.8.**
