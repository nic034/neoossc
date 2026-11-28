# OSSC stock 1.12 — tentative d'exécution Verilator / premiers écarts (v0.50)

**21 novembre 2026. Dépôt privé : `nic034/neoossc`. RTL de référence non modifié : `marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536`.**

## Reprise de la simulation du 28 novembre 2026

Les huit fichiers RTL de référence ont les mêmes empreintes Git que la révision officielle. Le dépôt conserve leurs octets au checkout Windows. Le test TVP utilise Verilator pour compiler les palettes SystemVerilog du frontend stock. Pour le scaler, `stock112.vlt` limite l’exception `PROCASSWIRE` aux deux affectations de `bfi_frame`. Le banc désactive le BFI et conserve le RTL de référence intact.

Le test intégré avec le modèle RAM, le dégradé et le contrôle spatial passent. Les sept déphasages entre les horloges de capture et de sortie passent avec des périodes égales. Chaque phase journalise 358 400 écritures de linebuffer et 358 400 pixels actifs. Les traces ne signalent aucun candidat d’erreur de décodage RGB, de saut de coordonnées ou de changement de décalage. Le contrôle spatial mesure un décalage stable de 56 pixels et 24 lignes dans le banc.

La RAM utilise un modèle comportemental. La qualification du modèle Altera, des fréquences différentes, du démarrage du firmware officiel et de la sortie HDMI physique reste ouverte. `flash_permission=false`.

## Résultat de la tentative du 21 novembre

**Verilator n'a PAS démarré, et aucun RTL OSSC 1.12 n'a été exécuté.**
Le statut ne doit pas être interprété comme un test HDL échoué sur
des différences vidéo : aucun échantillon de sortie RTL réel n'existe
dans cet environnement.

Contrôles réellement effectués sur l'hôte Debian 13 :

- `verilator --version` → `command not found`.
- `iverilog -V` → `command not found`.
- `python -m verilator --version` → `No module named verilator`.
- `apt-cache policy verilator` → aucune version candidate installable
  dans l'index local (cache APT absent).
- `getent hosts deb.debian.org` → résolution DNS impossible (code 2).
- Essai de récupération du paquet Debian Verilator 5.032-1+b2
  depuis un miroir authentifié par index : téléchargement impossible.

Essai distant réellement effectué :

- GitHub Actions : [run 44878740634](https://github.com/nic034/neoossc/actions/runs/44878740634),
  tentative 2, après relance effective du job `spatial-native`.
- Résultat : `completed/failure`, `runner_id=0`,
  `steps=[]` pour le job relancé. Aucun compilateur HDL ou
  test natif n'a démarré dans cette tentative.
- Cause exacte de l'absence des runners non établie ; suivi dans
  [issue P0 #2](https://github.com/nic034/neoossc/issues/2).

## État des mesures le 21 novembre

| Chaîne | Premières valeurs RTL réelles | Verdict |
|---|---|---|
| RGB capture → linebuffer → sortie | **Aucune** | NON MESURÉ |
| HS / VS / DE capture et sortie | **Aucune** | NON MESURÉ |
| Écritures RAM de lignes sur PCLK_CAP | **Aucune** | NON MESURÉ |
| Lecture RAM de lignes sur PCLK_OUT | **Aucune** | NON MESURÉ (pas de témoin lecture brut exporté) |
| Alignement x/y et éventuel glissement de phase | **Aucune** | NON MESURÉ |

**Ne pas attribuer au RTL d'authentiques écarts injectés dans les
tests natifs synthétiques ci-dessous.**

## Lot effectivement réalisé pour capturer les premiers écarts

Le témoin `tests/video_integrated_rtl/video_first_diff_trace.h`
est relié au pilote `test_linebuf_dualclock.cpp` du
**vrai RTL stock**. Une fois Verilator disponible, chaque
phase enregistre (avec horodatage) :

- `CAP_SAMPLE`, `CAP_HS_EDGE`, `CAP_VS_EDGE` : entrée
  RGB/HS/VS au front montant PCLK_CAP.
- `RAM_WRITE_CAP` : événements d'écriture de linebuffer dans
  son domaine PCLK_CAP.
- `OUT_ACTIVE`, `OUT_HS_EDGE`, `OUT_VS_EDGE` : RGB/DE/HS/VS
  après le registre vidéo de sortie, sur PCLK_OUT.
- `OUT_XY_BOUNDS`, `OUT_XY_JUMP` : coordonnées de sortie
  hors limites ou séquencement non conforme au mode 320×224
  déclaré par le banc.
- `RGB_UNDECODABLE_CANDIDATE` et
  `RGB_PHASE_CHANGE_CANDIDATE` : anomalies **candidates**
  du motif couleur coordonné. Le décalage absolu du
  pipeline stock n'est **pas inventé** et les transformations
  couleur réelles devront être confirmées.
- `# summary` : compteurs complets des différentes classes,
  malgré une journalisation **bornée à 12 premiers événements
  de chaque classe**.

Lanceur :

```sh
VERILATOR='python -m verilator' python tests/video_integrated_rtl/run_tests.py \
  --linebuf --dual-clock --phase-sweep \
  --diagnostic-dir video_chain_v50_ci.phase-traces
```

La compilation est réalisée une seule fois et les sept
déphasages `1,50,100,199,200,300,399` sont exécutés
séparément. Le lanceur sauvegarde `verilator_build.log`
et `phase_001.log` … `phase_399.log`. Une simulation
en échec préserve son journal ; un timeout de phase préserve
sa sortie partielle quand elle existe. Il refuse d'écraser
un répertoire de diagnostic existant.

La porte à huit étapes peut lancer exactement la même
chaîne avec la commande suivante :

```sh
VERILATOR='python -m verilator' python tools/validate_video_chain_v36.py \
  --output video_chain_v50_ci.json
```

Le dossier de traces correspondant sera automatiquement
`video_chain_v50_ci.phase-traces/` et sera inclus dans
l'artefact GitHub Actions du même nom. **Même si les
étapes déclarent PASS, la porte numérique refuse le succès
si un seul des sept journaux réclamés est absent ou ne
contient pas l'en-tête, le résumé et le PASS du pilote.**

## Test natif réellement exécuté (NON RTL)

Le journaliseur a été compilé et exécuté sur l'hôte avec
`g++ -std=c++17 -O2 -Wall -Wextra -Werror` :

```sh
g++ -std=c++17 -O2 -Wall -Wextra -Werror \
  -Itests/video_integrated_rtl \
  tests/video_integrated_rtl/test_video_first_diff_trace.cpp \
  -o /tmp/neoossc_trace_v50
/tmp/neoossc_trace_v50
```

**Sortie réelle (code retour 0)** :

```text
PASS NEOOSSC_V50_FIRST_DIFFERENCE_TRACE_SYNTHETIC_ONLY cap_edges=32 writes=4 out_edges=12 rgb_decode_candidates=1 xy_jump_errors=5 xy_bounds_errors=1 cap_hs_edges=1 out_hs_edges=1 out_vs_edges=2 actual_rtl_executed=false NOT_QUALIFIED
```

Les anomalies ont été **volontairement injectées dans le test
natif**, afin de vérifier le collecteur. Aucune n'a été
observée sur le Verilog officiel.

Empreintes `git hash-object` des **trois fichiers réellement
compilés localement** ; comparées aux Git blobs du dépôt :

| Source | Git blob SHA1 |
|---|---|
| `coordinate_oracle.h` | `b7ce4e3c22b04e32037fa5731d2e3264922fd90e` |
| `video_first_diff_trace.h` | `3aa1d25d552ea9d4085d11eea36192642739fdc1` |
| `test_video_first_diff_trace.cpp` | `73cf70d8747b978ffd7e0916741dda632527fbd8` |

## Actions recensées le 21 novembre

1. **Un runner autorisé et fonctionnel**, ou un hôte pouvant
   démarrer Verilator 5.x et accéder au dépôt privé.
2. Lancement réel du RTL officiel stock avec les modèles
   `tvp7002_frontend.v`, `scanconverter.v`,
   `linebuf_top.v`, `linebuf.v` et RAM test-only ;
   récupération des fichiers par phase.
3. Analyse des **premières lignes réelles**, correction des
   défauts observés puis contrôle de non-régression.
4. Qualification ultérieure du modèle fournisseur `altera_mf`,
   de la synchronisation analogique Neo Geo AES et
   de la chaîne HDMI/IT6613 (non couvertes par ce lot).

**NE PAS FLASHER. `NOT_QUALIFIED`,
`FW112_BOOTED=false`, `flash_permission=false`.**
