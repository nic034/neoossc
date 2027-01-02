# Plan d'optimisation NeoOSSC — 240p/480p RGBS

**État au 2 janvier 2027 :** [1.22-n4hdr3](../README.md) a passé Fitter et TimeQuest (14 835 / 15 408 LE, +0,117 ns setup et +0,101 ns hold). [Rapport exact](../n4hdr3-evidence/README.md). Les lots et résultats plus anciens ci-dessous sont conservés sans réécrire leur historique.

Base avant P1 : d91c1cc48817eaffd1dd0c5037e7d379632c74f9. Cible exclusivement OSSC Classic PCB 1.8 EP4CE15E22C8, Quartus 24.1. Garder ng03 épinglé, audio, OSD, profils et récupération depuis 1.12-aud. Aucun flash avant qualification. Objectif indicatif 75–80 % LAB (722–770 sur 963), sans affaiblir SDC.

| Phase | Action | Critère de passage | État |
|---|---|---|---|
| P0 | Mesure de référence de la base exacte et ng03 séparément | CPU, Fitter, STA, LAB/LE/M9K/multiplicateurs | Ancien essai 980/963, nouvelle base non mesurée |
| P1 | Retrait Reverse LPF | Comparaison bypass, alignement, Fitter, 240p/480p | Code publié, contrôle statique réussi, Quartus non exécuté |
| P2 | Gamma ROM synchrone | 1024 valeurs exactes, 4096 couples niveaux/gamma, HDL, alignement, Fitter/M9K | Étude scaler RTL isolée validée ; Fitter requis |
| P3 | Simplifier sync RGBS | AV1/AV3, polarité, perte/reprise, rejet entrelacé | Premier allègement publié ; chaîne physique à valider |
| P4 | Optimiser masques/scanlines | Équivalence pixel à pixel et coût réel | Seuil exact publié ; optimisations restantes à mesurer |
| P5 | Nettoyer CPU/menus | Conserver indices, structures flash, profils, SD et mise à jour | Nettoyage initial publié et testé |
| P6 | Qualification | CPU/FPGA/STA, émulateur, profils, matériel et migration/récupération 1.12-aud | Bloquée par accès matériel/Quartus |
| P7 | Nouveaux effets CRT originaux | Coût mesuré par fonctionnalité et qualité | Après qualification |

## P1
Suppression des trois multiplications RGB du Reverse LPF, soustractions et registres associés. Les trois cycles de transit et les affectations de pipeline RGB/DE/HSYNC/VSYNC/FID/coordonnées sont identiques au bypass historique. Diagnostic RGB et filtre analogique conservés. Le champ historique du profil demeure à sa position et la valeur matérielle est forcée à zéro. Aucun changement de pinout, d'horloge ou de SDC. Validation statique sur les trois blobs exacts, pas une simulation HDL.

## P2
Trois ROM 1024x8 synchrones estimées à trois M9K. Reproduire les courbes existantes, conserver les niveaux et l'historique de l'adoucissement. La ROM peut être placée dans l'étage de sélection source actuel, puis calculer le soften en aval avec historique et métadonnées retardés : vérifier bit à bit avant intégration. Référence Altera : https://docs.altera.com/r/docs/683323/18.1/quartus-prime-standard-edition-user-guide-design-recommendations/inferring-rom-functions-from-hdl-code. Ne pas modifier le pipeline de production avant la mesure P1.

## Mesure et discipline
Comparer sur même composant, version d'outil, contraintes, graine et source SHA. Archiver build.json, 04-quartus.log, ossc.map.rpt, ossc.fit.rpt, ossc.sta.rpt et summaries. Contrôler les ressources par hiérarchie, setup/hold/recovery/removal/pulse width. Aucun gain chiffré sans Fitter. Ne pas confondre code mort supprimé et ressources réellement libérées. Le banc Windows v1.1.9 récupère le dernier main automatiquement. Les modifications restent candidates non flashables.

## Exécution complémentaire — 26 novembre 2026

- P1 : publié au commit `9cde6523d9e091efbcbd271347559042cee57e5d`, contrôle statique. Aucun résultat de Fitter pour cette révision.
- P2 : prototype ROM, générateur et tests déposés dans `tests/optimization/gamma` ; modèle vérifié 1024 entrées, 4096 couples et 116449 cycles / 349347 canaux. CI indépendante compile les deux cellules avec Icarus. Pas encore activé dans ossc.qsf, intégration complète et M9K à mesurer.
- P3 : sélecteur VSYNC du top fixé à la valeur RGBS historique 0 (TVP séparateur) ; le CPU ne peut plus activer le mode RGBHV. Conserver le compteur de trames, la référence SOG et la détection entrelacée. Équivalence de chaîne, transitions de sync et matériel à vérifier.
- P4 : seuil de scanline développé en concaténation exacte sur 16 valeurs. Les autres calculs hybrides et masques ne sont pas modifiés tant que leur équivalence et leur coût ne sont pas démontrés.
- P5 : sélection des deux familles avant parcours des presets, suppression des branches mortes, contrôles d'indices de multiplicateurs, 480p générique indépendant des réglages optimisés 240p, ancien réglage PSP normalisé en Auto, champs flash préservés. Tests de cadrage 288p remplacés par rejet explicite ; nouvelles assertions 480p. Ne pas modifier le stock 1.12.
- Outils : `tools/quartus_resources.py` intégré à `build_custom_firmware.py` ; données dans `build.json.quartus_resources` même en cas d'échec. Ne pas interpréter les estimations map ou les valeurs de fit échoué comme un fit réussi. 7 tests locaux du parseur ; ancien journal réel 980/963 confirmé. Le banc Windows v1.1.8 récupère le compilateur actualisé et exporte déjà build.json et les rapports ; aucun changement client nécessaire.
- CI historique du commit P1 (https://github.com/nic034/neoossc/actions/runs/45874299253) : presets et colonnes passent, cadrage échoue sur l'ancienne attente 288p ; échecs distincts des bancs stock 1.12 (marqueur de version natif, syntaxe Icarus de la référence et oracle M9K HEX). Ne pas les masquer ni altérer les références historiques. CI progressive indépendante ajoutée, résultats à consulter pour le nouveau commit.

P6 reste bloquée sans Quartus et carte, P7 attend la réserve réelle. L'occupation 75–80 % est une cible, non un résultat. Le firmware reste non flashable à ce stade.

## P2 — banc comparatif isolé

CI `52b8d5d` : https://github.com/nic034/neoossc/actions/runs/45875577706 — succès des deux jobs. 512 cas de cadrage isolé, 14 cas moteur/UI, 624 mots de masque, 1024 configurations de colonnes, 7 tests du parseur, 16 seuils de scanline. Icarus : 3072 comparaisons gamma, équivalence du moteur ROM enregistré et test fonctionnel du mailbox RGB. Les tests de capture/CDC physiques et M9K ne sont pas prouvés par ces résultats.

`tools/gamma_rom_study.py` retime la source RGB dans une copie isolée : la ROM occupe l'ancien étage de sélection, le soften est en sortie de ROM, sans modifier les indices de synchronisation, de masque, de luminance ou de scanline. Le runner Verilator existant accepte `NEOOSSC_GAMMA_ROM_STUDY=1` et compare les pixels au modèle indépendant sur le scaler de production transformé (source externe, LPM modélisées). La CI du commit `c1f077a` (https://github.com/nic034/neoossc/actions/runs/45875862972) réussit ses trois jobs : 131072 pixels FIR, 8192 pixels couleur, 7424 cas stables et 9938 pixels en flux ; latence externe RGB vers sortie de 8 cycles. Périmètre : source externe, LPM modélisées ; capture, linebuffer, HDMI et carte exclus.

Comparatif physique (checkout n3r propre et sous-modules vérifiés, WSL2) :

```sh
python3 tools/build_custom_firmware.py --sources "$PWD" --quartus-root "$HOME/bench/tools/24.1std" --suffix n3r --output "$HOME/bench/studies/p2" --gamma-rom-study
```

La variante est volontairement non activée dans le firmware normal. `--gamma-rom-study` applique uniquement le réagencement à la copie du build, puis s'arrête après Fitter/TimeQuest sans fabriquer de BIN ni lancer l'émulateur. Comparer les rapports à un build normal du même commit et mêmes contraintes, graine et outils. P2 ne sera promu dans le firmware normal qu'après résultats physiques compatibles. Aucun flash.

## Banc graphique v1.1.9

30 tests locaux réussis. Lancer d'abord **Compiler automatiquement**, puis **Étude gamma P2** (main, suffixe n3r seulement). Les deux rapports doivent porter le même `source_commit`. Le mode étude refuse ng03, ne lance pas l'émulateur et ne génère ni n'exporte de BIN. Il exige un Fitter réussi et des marges TimeQuest non négatives ; l'export des rapports d'échec demeure possible. WSL et Quartus existants sont conservés. Comparer les rapports bruts et `build.json.quartus_resources`. Le gain individuel de P1/P3/P4/P5 ne peut pas être déduit de la mesure de la base cumulée ; aucun chiffre de gain avant mesure.

## Priorité immédiate — FirstFit, 28 novembre 2026

Le kit complet est publié dans [tools/firstfit](../../tools/firstfit/README.md), avec patch P4, comparateur P2, matrice et mode premier placement valide, 43 tests locaux et procédure de reprise. Il utilise la base exacte `b2aeaf36e0598dee01dee12e5e762170b3a32202` dans une worktree distincte. Les simulations P4 avec gamma standard et ROM gamma passent dans la [CI FirstFit](https://github.com/nic034/neoossc/actions/runs/46116417663). Le contrôle du seuil lit le nombre de LAB occupés sur 963 avec le libellé du rapport Cyclone IV. Les mesures Fitter et TimeQuest restent à produire.

Ordre : A1 référence actuelle ; A2 gamma ROM ; A3 P4 ; A4 gamma+P4. Arrêt si Fitter/STA réussissent et LAB ≤962, même si la référence n'a pas tenu. Un CPU/Qsys défaillant, une preuve invalide ou un rapport incomplet bloque la décision. Les variantes P4 exigent leur simulation HDL. A5 seulement si nécessaire : optimiser le compteur RGB sans perdre le diagnostic, la synchronisation CDC ni la mesure sur trame complète. A6 : exploiter les rapports hiérarchiques. A7 : effort et graines de placement si le design tient mais le timing ou routage échoue, contraintes intactes. A8 : qualification de la variante retenue ; émulateur, chaîne capture/linebuffer/HDMI, profils, migration et récupération depuis 1.12-aud, PCB 1.8. A9 : stabiliser ≤914 LAB puis viser ≤770 LAB avant les effets CRT nouveaux.

Le dernier résultat physique connu reste 980 LAB demandés sur 963, sur une ancienne révision. Aucun nouveau Fitter ni BIN généré par cette publication. La référence ng03 épinglée et le firmware n3r normal sont inchangés.
