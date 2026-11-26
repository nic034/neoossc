# NeoOSSC 1.22n3r — reconstruction des sources (25 novembre 2026)

**Branche de travail, non flashable.** Le suffixe n3r distingue cette reconstruction du binaire historique n3. Base complète : `e7a73074bd59a8e6a458ea3c4034953a8a6917a7` (sources ng03, dernier changement CPU/RTL 8eba06a). Le patch n1 historique est conservé et consulté, mais n'est pas appliqué sur la base de développement différente. Les références de comportement sont `validation/v122/neoossc_122n3.json` et le BIN CPU de laboratoire, jamais utilisé comme bitstream.

## Reconstitué dans le code de production
- AV1 RGBS par défaut sur configuration neuve ; données flash existantes conservées. Valeurs de départ AES/CD et actions AES/CD, MVS, standard (tolérance / pré-coast / post-coast observés : 65/3/3, 54/1/2, 6/1/0).
- Accueil anglais à six rubriques, raccourcis AV1/AV3, profils et accès aux options historiques.
- Quatre profils d'affichage 320/304, 384x264 total, 320x224 actif, Line2x et tuiles existantes RGB/slot/shadow. Les porches et la largeur H sont **estimés**, à comparer à la référence et aux captures physiques. Application explicite sous verrouillage progressif RGBS de 260–266 lignes ; pas de conversion PAL automatique.
- A/B du masque via le seul bit enable du registre misc_config, à partir d'un shadow logiciel (registre FPGA write-only), sans réécrire la RAM ni les timings. Pas de changement de format des profils persistants.
- OSD vert à la détection RGBS, badge ASCII TV, fréquence, largeur H en clocks et amplitudes crête-à-crête des codes ADC par image (pas de voltage). Les extrêmes 0/255 sont indiqués par `!`, sans prétendre démontrer une saturation analogique. Mire FPGA reconstruite à barres, gris et damier, avec étage RGB enregistré inchangé.

## Écarts et portes de validation
- Le rendu exact de la mire et du pictogramme n3 n'est pas récupéré ; les compteurs min/max RGB ADC sont reconstruits à l'étage 2, avant LPF et lumacode. La boîte aux lettres CDC maintient la donnée jusqu'à acquittement ; son implémentation physique et ses contraintes restent à valider. Le nouveau registre read-only 0x0f préserve les offsets historiques ; le bit 31 de fe_status signale sa présence (absent sur stock et émulateur CPU). La mire pendant le retour d'une perte de verrouillage n'est pas modifiée : ce comportement exige une étude de changement d'horloge et de timing. L'équivalence exacte au n3 historique n'est donc pas démontrée.
- Tests C ajoutés pour les profils, la géométrie et les mutations interdites. Vérification statique des ancres lors de la génération ; tests C/RTL et compilation réelle **non exécutés à cette étape**. Les anciens rapports n3 ne constituent pas des résultats de n3r. Ne pas flasher.
- Vérifier aussi la table de navigation, l'OSD réel, la compatibilité des tests existants, le RISC-V link, les marges TimeQuest, le démarrage en émulation et la migration depuis 1.12-aud avant qualification. Aucun BIN produit.

## Récupération et compilation (Linux / WSL2)
```sh
git clone --branch firmware/1.22n3-reconstruction https://github.com/nic034/neoossc.git neoossc-n3r
cd neoossc-n3r
git -c url.https://github.com/marqs85/.insteadOf=git@github.com:marqs85/ submodule update --init --recursive
python3 tests/neogeo_crt/run_tests.py
python3 tests/neogeo_crt/run_framing_tests.py
# Avec Icarus Verilog installé :
iverilog -g2012 -s tb_rgb_meter -o /tmp/n3r-meter rtl/tvp7002_frontend.v tests/neogeo_crt/tb_rgb_meter.v && vvp /tmp/n3r-meter
python3 tools/build_custom_firmware.py --sources "$PWD" --quartus-root "$HOME/altera_lite/24.1std" --suffix n3r --verify-boot
```
Le kit Windows v1.1.3 ne propose pas cette cible ; le choix n3 original reste bloqué tant que les sources authentiques ne sont pas récupérées. Ne pas renommer n3r en n3. L'intégration au kit Windows doit utiliser une révision épinglée de cette branche.

## Mise au point du placement FPGA — 25 novembre 2026

Essai utilisateur `20261125-225649-6416c1`, commit `64fea0ffb4f94e19d59abfbfef30ee6e97a32093` : Platform Designer et compilation/link CPU RISC-V terminés ; le Fitter Quartus 24.1 Lite échoue avec 170012 (980 LAB requis pour 963 disponibles sur EP4CE15E22C8). L'export des rapports Windows ne signale plus d'erreur. Premier correctif de configuration : `CYCLONEII_OPTIMIZATION_TECHNIQUE AREA` et `OPTIMIZATION_MODE "AGGRESSIVE AREA"`. Aucun changement de RTL, du CPU, du composant, du pinout ni des contraintes SDC. Les marges TimeQuest restent bloquantes (setup/hold et autres marges rapportées). L'amélioration d'occupation et le timing ne sont pas mesurés avant une nouvelle compilation Quartus. Si le Fitter échoue encore, analyser `04-quartus.log`, `ossc.map.rpt` et `ossc.fit.rpt` avant modification fonctionnelle. Référence : [Altera Standard Design Optimization, Optimize Synthesis for Area, Not Speed](https://docs.altera.com/r/docs/683230/18.1/quartus-prime-standard-edition-user-guide-design-optimization/guideline-optimize-synthesis-for-area-not-speed). Aucun flash autorisé.

## Périmètre allégé
Voir [Neo Geo 240p et 480p RGBS](NEOGEO_240P_SLIM.md) : les deux familles progressives restent prises en charge ; le Lumacode et le testeur de latence ne sont plus synthétisés. Le banc Windows v1.1.8 récupère désormais le dernier main automatiquement, ou la référence ng03 épinglée.
