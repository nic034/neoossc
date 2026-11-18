# v0.40 — passage TVP → FPGA OSSC 1.12 → BRAM originale → broches IT6613

Date : 18 novembre 2026. Référence : `marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536`.
**Résultat : code publié, simulation RTL intégrée non exécutée, NOT_QUALIFIED.**

## Contexte et sources

Le v0.38 raccordait déjà les deux blocs Verilog **réels** (frontend
`tvp7002_frontend.v` puis `scanconverter.v`) mais transmettait les
pixels via `ext_sync_mode=1`, sans utiliser la mémoire de lignes.

Le v0.39 a ensuite importé le fichier **officiel** `linebuf.v`,
son wrapper Intel `altsyncram` de 4096 × 24 bits, et préparé un
modèle de simulation **TEST-ONLY**, distinct du modèle fournisseur.

Ce lot v0.40 réutilise intégralement ces sources et ajoute un mode
qui requiert le passage réel des pixels par `linebuf_top.v` et
`linebuf.v`, sans injecter de RGB de contournement à la sortie.

## Schéma du banc

```text
raster numérique 384×264, RGB 8 bits (Neo Geo synthétique)
           |    HS/VS numériques séparés
           v
reference112/rtl/tvp7002_frontend.v
           |   RGB / DE / datavalid / xpos / ypos / frame_change
           v
reference112/rtl/scanconverter.v   (stock 1.12, inchangé)
           |  ext_sync_mode=0 ; lb_enable=1
           v
reference112/rtl/linebuf_top.v     (stock 1.12, inchangé)
           |
reference112/rtl/linebuf.v         (wrapper Intel officiel, inchangé)
           |
altsyncram_linebuf_behavior.sv    (simulation TEST-ONLY, PAS Intel)
           |
scanconverter postprocessing original (masques/scanlines = 0)
           |
registre RGB / HS / VS / DE → entrée parallèle IT6613
```

Le top `tests/video_integrated_rtl/neoossc_rtl_video_link.sv`
choisit explicitement **`USE_LINEBUF=1`** pour le nouveau mode
expérimental. Dans ce mode :

- `lb_enable=1`, `ext_sync_mode=0` ;
- les trois `ext_R/G/B` sont forcés à **zéro**, afin qu'un retour
  accidentel au bypass échoue sur le contrôle des pixels ;
- `lb_write_event` expose le `linebuf_wren` **réel du module
  officiel** via son generate-block RTL, non une valeur reproduite
  en Python ;
- la sortie conserve son dernier registre parallèle, mais le
  composant IT6613 réel **n'est pas exécuté**.

## Nouveaux contrôles

`tests/video_integrated_rtl/test_linebuf_connected.cpp` :

1. Excite un raster 384 × 264 pendant **sept trames** numériques ;
   quatre trames d'établissement, puis trois observées.
2. Exige de voir la fenêtre d'activité du véritable frontend TVP.
3. Compte les demandes d'écriture du véritable `linebuf_top.v`.
4. Exige **320 × 224 pixels actifs par trame observée** sur les
   broches de sortie numérique, après le pipeline `scanconverter`.
5. Exige que chaque pixel actif soit `RGB=34/56/78` (hexadécimal),
   injecté à l'entrée analogique déjà quantifiée ; les pixels de
   contournement étant nuls, un faux passage ne peut réussir.
6. Échoue immédiatement si un critère manque, en imprimant les
   compteurs (frontend, écritures, DE, erreurs RGB).

`tests/video_integrated_rtl/run_tests.py --linebuf` sélectionne
les **vrais** fichiers RTL stock et le modèle mémoire de laboratoire.
Le mode sans argument conserve le précédent banc de base qui
contourne la RAM afin d'isoler les régressions.

L'orchestrateur
`tools/validate_video_chain_v36.py` (chemin conservé pour compatibilité)
passe de **quatre à cinq** étapes ; la quatrième étape est désormais
la vraie jonction linebuffer, obligatoire pour `all_digital_checks_passed`.
Le rapport JSON utilise le schéma `NEOOSSC_V40_FIVE_STAGE_DIGITAL_VALIDATION`
et distingue `linebuf_rtl_path_executed` de
`altera_mf_vendor_model_executed=false`.

## Exécution reproductible

Dans un clone local disposant de Verilator et d'un compilateur C++ :

```sh
python -m unittest discover -s tests/video_integrated_rtl -p test_vendor_fidelity.py -v
VERILATOR=verilator python tests/video_integrated_rtl/run_tests.py
VERILATOR=verilator python tests/video_integrated_rtl/run_tests.py --linebuf
VERILATOR=verilator python tools/validate_video_chain_v36.py \
  --output validation/video_chain_v40/report.json
```

Le workflow `.github/workflows/host-validation.yml` appelle
désormais cette cinquième étape et publiera
`video_chain_v40_ci.json` dans un artefact GitHub, même si un
contrôle échoue après allocation du runner.

**Pas de PASS réel certifié :** aucun Verilator n'est installé sur
l'hôte de cette session. Dans les runs GitHub consultés, les jobs
échouent avant l'attribution d'un runner et n'exécutent aucune étape.

## Prochaines limites bloquantes

- Exécuter le mode `--linebuf` avec Verilator et corriger les
  éventuelles différences dans les trames, le `frame_change`,
  les phases `VSYNC` et le pipeline ; **le seul ajout du code
  ne suffit pas à démontrer son bon fonctionnement**.
- Valider la simulation sous **les modèles de RAM `altera_mf`
  officiels d'Intel**, notamment collisions, horloges séparées,
  timing d'écriture et lecture. Le modèle comportemental actuel
  n'est **pas** un oracle physique.
- Introduire des domaines `PCLK_CAP`/`PCLK_OUT` distincts,
  les cas PAL et les mesures d'oscillation du RGBS Neo Geo AES.
- Reconstruire uniquement à partir de preuves les deux blocs CPU
  M9K `0x12000` et `0x14000` (16 Kio) :
  le programme 1.12 ne démarre pas au-delà de `PC=0x14966`.
- Ajouter une simulation indépendante du TVP7002 analogique puis
  la configuration I²C et la sérialisation TMDS du vrai IT6613.

**`FW112_BOOTED=false`, `NOT_QUALIFIED`, `flash_permission=false`.**
