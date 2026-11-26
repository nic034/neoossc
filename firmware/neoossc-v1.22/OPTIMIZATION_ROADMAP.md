# Plan d'optimisation NeoOSSC — 240p/480p RGBS

Base avant P1 : d91c1cc48817eaffd1dd0c5037e7d379632c74f9. Cible exclusivement OSSC Classic PCB 1.8 EP4CE15E22C8, Quartus 24.1. Garder ng03 épinglé, audio, OSD, profils et récupération depuis 1.12-aud. Aucun flash avant qualification. Objectif indicatif 75–80 % LAB (722–770 sur 963), sans affaiblir SDC.

| Phase | Action | Critère de passage | État |
|---|---|---|---|
| P0 | Mesure de référence de la base exacte et ng03 séparément | CPU, Fitter, STA, LAB/LE/M9K/multiplicateurs | Ancien essai 980/963, nouvelle base non mesurée |
| P1 | Retrait Reverse LPF | Comparaison bypass, alignement, Fitter, 240p/480p | Code modifié, contrôle statique réussi, Quartus non exécuté |
| P2 | Gamma ROM synchrone | 1024 valeurs exactes, 4096 couples niveaux/gamma, HDL, alignement, Fitter/M9K | Prototype et modèle, pas intégré |
| P3 | Simplifier sync RGBS | AV1/AV3, polarité, perte/reprise, rejet entrelacé | À étudier après P1 |
| P4 | Optimiser masques/scanlines | Équivalence pixel à pixel et coût réel | À étudier après P2 |
| P5 | Nettoyer CPU/menus | Conserver indices, structures flash, profils, SD et mise à jour | À faire |
| P6 | Qualification | CPU/FPGA/STA, émulateur, profils, matériel et migration/récupération 1.12-aud | Bloquée par accès matériel/Quartus |
| P7 | Nouveaux effets CRT originaux | Coût mesuré par fonctionnalité et qualité | Après qualification |

## P1
Suppression des trois multiplications RGB du Reverse LPF, soustractions et registres associés. Les trois cycles de transit et les affectations de pipeline RGB/DE/HSYNC/VSYNC/FID/coordonnées sont identiques au bypass historique. Diagnostic RGB et filtre analogique conservés. Le champ historique du profil demeure à sa position et la valeur matérielle est forcée à zéro. Aucun changement de pinout, d'horloge ou de SDC. Validation statique sur les trois blobs exacts, pas une simulation HDL.

## P2
Trois ROM 1024x8 synchrones estimées à trois M9K. Reproduire les courbes existantes, conserver les niveaux et l'historique de l'adoucissement. La ROM peut être placée dans l'étage de sélection source actuel, puis calculer le soften en aval avec historique et métadonnées retardés : vérifier bit à bit avant intégration. Référence Altera : https://docs.altera.com/r/docs/683323/18.1/quartus-prime-standard-edition-user-guide-design-recommendations/inferring-rom-functions-from-hdl-code. Ne pas modifier le pipeline de production avant la mesure P1.

## Mesure et discipline
Comparer sur même composant, version d'outil, contraintes, graine et source SHA. Archiver build.json, 04-quartus.log, ossc.map.rpt, ossc.fit.rpt, ossc.sta.rpt et summaries. Contrôler les ressources par hiérarchie, setup/hold/recovery/removal/pulse width. Aucun gain chiffré sans Fitter. Ne pas confondre code mort supprimé et ressources réellement libérées. Le banc Windows v1.1.8 récupère le dernier main automatiquement. Les modifications restent candidates non flashables.
