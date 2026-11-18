# v0.42 — coordonnées RGB réversibles et oracle spatial du vrai chemin linebuffer OSSC 1.12

Date du lot : **18 novembre 2026**, cible OSSC Classic PCB 1.8 / firmware 1.12-aud.
Référence HDL immuable : `marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536`.

**Statut final : TEST NATIF SYNTHÉTIQUE EXÉCUTÉ ET PASSÉ ;
RTL CONNECTÉ NON EXÉCUTÉ ; NOT_QUALIFIED ; flash_permission=false.**

## Résultat nouveau et effectivement démontré

Le code natif indépendant
[`test_coordinate_oracle.cpp`](../tests/video_integrated_rtl/test_coordinate_oracle.cpp)
et le moteur
[`coordinate_oracle.h`](../tests/video_integrated_rtl/coordinate_oracle.h)
sont **compilés réellement avec g++ 14.2.0, -O2 -Wall -Wextra -Werror**,
puis exécutés. Leur sortie est conservée, avec détails de l'environnement :

[validation/video_spatial_v42/NATIVE_SYNTHETIC_CHECKER_RUN.txt](../validation/video_spatial_v42/NATIVE_SYNTHETIC_CHECKER_RUN.txt).

Résultat observé :

```text
PASS NEOOSSC_V42_SPATIAL_CHECKER_SYNTHETIC_ONLY
input_coordinates=101376 frame_pixels=71680 unique=71680
dominant_dx=56 dominant_dy=24 real_RTL_executed=false NOT_QUALIFIED
```

Le test positif et les **cinq contrôles négatifs** sont dans le même
exécutable, qui termine en erreur si l'un d'eux est incorrect.

## Encodage RGB unique des coordonnées

Au lieu du gradient v0.41, une couleur RGB24 contient les deux
coordonnées entières du raster source **384 × 264** :

```text
R = x & 0xff
G = y & 0xff
B = ((x>>8)&3)<<6 | ((y>>8)&3)<<4 | ((x^y)&15)
```

Ce codage conserve 10 bits possibles par coordonnée et un nibble de
parité simple : **les 101 376 pixels source ont des valeurs RGB
distinctes et réversibles**. Un pixel reçu peut être décodé en
`(src_x,src_y)`, et une couleur invalide est refusée.

Le vérificateur confronte chaque pixel issu du scanconverter à
`(out_x,out_y)` issu du **même pipeline RTL**. Sur les pixels
intérieurs (hors marges de 16 pixels et 4 lignes), il construit un
histogramme des décalages `dx=src_x-out_x`,
`dy=src_y-out_y`. Il exige qu'au moins 99,5 % des pixels
intérieurs partagent **le même couple (dx,dy)**, dans la plage
configurée pour le banc. Il impose également un minimum de 50 000
positions source distinctes.

Cette méthode détecte un glissement d'une partie de l'image,
des colonnes répétées, des lignes décorrélées, une trame figée,
une corruption RGB et un nombre incorrect de pixels actifs.
Elle tolère volontairement un décalage global fixe ; **elle ne
certifie donc pas la phase absolue ni les bords non mesurés par
l'histogramme**.

## Intégration dans la chaîne originale

Le fichier
`tests/video_integrated_rtl/neoossc_rtl_video_link.sv` expose
maintenant les coordonnées RTL `xpos_o/ypos_o` sous
`it_x/it_y`, enregistrées **au même front** que les pins
`it_r/g/b/de` destinées au parallèle IT6613. Aucun fichier
`reference112/rtl/*.v` officiel n'a été modifié.

`test_linebuf_spatial.cpp` stimule 7 trames :
4 d'établissement et 3 d'observation. Il impose le
passage par `tvp7002_frontend → scanconverter → linebuf_top →
linebuf` en utilisant `--linebuf --spatial` et le modèle
`altsyncram` **TEST-ONLY**.

```sh
# Test natif réellement reproductible sans Verilator :
g++ -std=c++17 -O2 -Wall -Wextra -Werror \
  -Itests/video_integrated_rtl \
  tests/video_integrated_rtl/test_coordinate_oracle.cpp \
  -o /tmp/neoossc_spatial_checker
/tmp/neoossc_spatial_checker

# À exécuter quand Verilator est disponible :
VERILATOR=verilator python tests/video_integrated_rtl/run_tests.py \
  --linebuf --spatial

# Agrégateur à sept étapes :
VERILATOR=verilator python tools/validate_video_chain_v36.py \
  --output validation/video_spatial_v42/run.json
```

Le contrôle numérique **v0.42 a sept étapes**, dont les trois
modes intégrés du même chemin stock : constante, gradient et
spatial. Le test de gate synthétique doit **échouer** si
le mode spatial échoue alors que les deux précédents ont
réussi. `linebuf_spatial_oracle_executed` ne peut
devenir vrai qu'après exécution effective du sept-stage
orchestrator. `linebuf_spatial_alignment_verified`
reste **false** en l'absence de qualification matérielle.

La CI compile aussi le test natif C++ et conserve
`video_chain_v42_ci.json` lorsque le contrôleur se lance.

## Contraintes et blocages toujours réels

- Le hôte de cette session ne possède ni `verilator` ni `iverilog` ;
  aucune simulation complète OSSC/FPGA n'a été effectuée.
  Le paquet `verilator==5.48.0` n'était pas disponible depuis
  l'index PyPI accessible sur cet hôte lors du contrôle.
- Les jobs Actions du dépôt privé échouaient toujours sans allocation
  de runner ni exécution des étapes lors des précédentes vérifications.
- Le modèle RAM n'est pas celui d'Intel `altera_mf` ;
  `PCLK_CAP` et `PCLK_OUT` sont encore connectés à un seul
  générateur ; pas de validation analogique de synchro AES,
  de PLL/ADC ni de sérialisation HDMI IT6613.
- Le **firmware CPU 1.12 authentique n'a pas démarré** : les deux
  blocs M9K manquants, `0x12000` et `0x14000`, totalisent
  16 Kio. Blocage historique au `PC=0x14966`.
  Ne jamais remplacer ces octets par une reconstruction spéculative.

**Prochain jalon : lancer réellement Verilator sur ce nouveau mode,
analyser les écarts de phase et les pertes de pixels, puis confronter
l'IP mémoire au modèle Intel officiel. Aucun flash autorisé.**
