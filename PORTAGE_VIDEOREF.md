# Portage vidéo Videoref → NeoOSSC — lot 002, 14 novembre 2026

> État actuel : le paquet VIDEOREF **1.99.30** et les adaptations AES 240p du
> dossier de travail `1.22n3aes` sont décrits dans
> [l'analyse récente](docs/VIDEOREF_199300_ANALYSIS.md). Le reste de ce document
> conserve les résultats historiques du lot 002.

Objectif : porter les traitements vidéo et effets d'écran utiles à la Neo Geo
sur OSSC classique 1.8. Le lot reprend le dépôt `nic034/neoossc` au commit
`15288e67872db3fb2de2af9744defe2607e14ac9`, dont l'arbre local a été comparé
exactement à l'arbre GitHub `b06736e91cf0a5a6dce3497c2ed11ae4012255a6`.

> Analyse préalable complémentaire : [A01](research/videoref/analysis/ANALYSE_AVANT_PORTAGE.md).
> Elle confirme un retour local de registre côté CE et la sélection ADDER côté Pro.
> Aucune intégration dans le firmware ne découle des seuls fragments.

## Sources et reconstruction disponibles

Le checkpoint `REA_VIDEOREF_checkpoint_20261113_lot006.zip` contient le firmware
1.9.6, ses bitstreams et le code d'analyse/reconstruction. Ses 197 empreintes
SHA256 ont été contrôlées ; ses 42 tests passent à nouveau. Voir
`validation/lot002.json` et `validation/rea_checkpoint_tests.log`.
Il ne contient pas de source applicatif C/Verilog original récupéré, ni de
fonction vidéo identifiée. Le C des fragments décrit des tables physiques.

Deux fragments de LUT A ont été transcrits en SystemVerilog portable dans
`research/videoref/raw_lut4a.sv`, avec le C reconstruit et les preuves de provenance.
Les 16 combinaisons de chacun concordent entre C, SV et table brute (32 cas).
Le contrôle ne démontre pas la correspondance entre ces tables et les valeurs
électriques aux ports LUT. Ces modules restent exclus du projet Quartus.

| Fragment | Masque brut | Routes d'entrée | Qualification |
|---|---|---|---|
| CE LAB.002.002 ALM 4 | f5f4 | A/B/C/D : parités fixes paires dans Mistral | Table brute seulement |
| Pro LAB.001.039 ALM 5 | ff6a | A/B/C/E0 : parités fixes paires dans Mistral | Table brute seulement |

`tools/import_videoref_reference.py CHEMIN/REA_VIDEOREF` reproduit l'import depuis le
checkpoint extrait. Il vérifie les empreintes des configurations, leurs lignes,
les tables de vérité et les routes corrigées du lot 006 ; il n'importe pas les
binaires du firmware. La frontière des routes exclut le driver source et inclut
les drivers intermédiaires et destination. La parité des routes ne résout pas
les inversions internes aux ports LUT, les sélecteurs de sortie ni les registres.

## Vérification du moteur vidéo cible

`tests/video_rtl/run_tests.py` compile le véritable `rtl/scanconverter.v`,
`videogen.v` et les deux wrappers de multiplication. Les pixels proviennent de
l'entrée RGB externe. Le tampon de lignes est remplacé par un stub nul et ne
fait pas partie de la validation. Les primitives LPM utilisent un modèle de
simulation borné aux paramètres effectivement employés : produit non signé,
conservation des bits de poids fort et pipeline d'un cycle.

Référence primaire pour la troncature : Intel, Integer Arithmetic IP Cores
User Guide, UG-01063 / 683490, table 8, LPM_MULT Output signals :
https://www.intel.com/programmable/technical-pdfs/683490.pdf
Les paramètres et latences sont aussi conservés dans les wrappers du dépôt.
Ce modèle ne remplace pas une comparaison avec les bibliothèques constructeur.

La simulation compare un oracle arithmétique C++ au pipeline :

- 4 352 plateaux RGB : toutes les forces 0–15, hybrides 0–16, deux méthodes et
  huit motifs RGB ; couleurs/gains déterministes, noir/blanc et saturations ;
- 9 938 pixels actifs d'un flux variable, effets désactivés/scanlines/masque/les
  deux, avec huit cycles entre l'échantillonnage RGB externe et la sortie ;
- configurations changées entre plateaux puis stabilisées ; aucune validation
  d'absence de déchirure lors d'un changement de registre en pleine ligne.

Le calcul hybride multiplicatif utilise la luminance RGB avant masque ; la
méthode soustractive utilise les canaux après masque. L'oracle tient compte de
cet ordre et des troncatures entières. Les cycles hors DE et l'amorçage sont
exclus des comparaisons de pixels.

Une erreur de déclaration bloquait l'élaboration stricte : `bfi_frame` était
un `wire` malgré ses affectations dans un bloc séquentiel. Il est maintenant
un `reg`. C'est la seule modification du RTL de production. Aucune latence ni
nouvel effet n'est ajouté. Les 71 avertissements de largeur/timescale amont
ne constituent pas une validation de synthèse et restent à auditer séparément.

## Reproduction

Python 3, GCC/G++, make et Verilator sont nécessaires. Par exemple :

```sh
python3 -m pip install verilator==5.48.0
python3 tests/neogeo_crt/run_tests.py
VERILATOR='python3 -m verilator' python3 tests/video_rtl/run_tests.py
VERILATOR='python3 -m verilator' python3 research/videoref/test_raw_lut.py
```

Le paquet utilisé est 5.48.0 ; sa bannière de simulation indique Verilator 5.49.
Le workflow GitHub reprend ces trois commandes ; son résultat distant doit
être consulté après publication. Il ne télécharge pas les gros bitstreams.

## Suite du portage

1. Résoudre la polarité des ports LUT avec une fixture indépendante comportant
   source, placement et bitstream Cyclone V ; la parité fixe seule ne suffit pas.
2. Reconstituer un cône complet avec les sélecteurs de sortie, registres/reset
   et domaines d'horloge, puis identifier son rôle par des preuves vidéo.
3. Pour un effet identifié, vérifier l'équivalence du bloc porté dans ce banc,
   avec mires, paramètres extrêmes et changements de mode. Le scanconverter
   constitue désormais une référence simulable côté OSSC.
4. Construire la cible Quartus/RISC-V, vérifier l'occupation et les contraintes
   temporelles, puis essayer une vraie Neo Geo sur un OSSC identifié. La
   [construction `1.22n3aes`](docs/N3AES_BUILD_AND_SMOKE_2026-12-20.md)
   passe ; l'essai sur matériel reste à effectuer.

État livré : banc vidéo et transcription de deux tables brutes vérifiés.
Aucun effet VIDEOREF, firmware flashable, pinout Videoref, capture analogique,
tampon de lignes, sauvegarde réelle de profils ou sortie HDMI n'est validé.
Les préréglages Neo Geo existants restent ceux du moteur OSSC.

`SOURCE_MANIFEST.json` reste le manifeste historique du lot 001.
`LOT002_MANIFEST.json` décrit les fichiers ajoutés/modifiés par le présent lot,
relativement au commit de reprise ; il ne se hache pas lui-même.

## Résultats supplémentaires avec NeoOSSC 1.22n3

Les profils AES/MVS de l’image SD Videoref-4K 1.9.6 confirment sept paires 304 × 224 et 320 × 224. Le décodage des modèles CE et Pro a identifié 19 liaisons à proximité des huit registres du lot 023. Le rôle de ces registres dans le traitement vidéo reste à établir.

Sur le frontend OSSC, une impulsion H manquante ou ajoutée pendant la zone active a donné respectivement 263 et 265 lignes, alors que le verrouillage numérique restait présent. Les préréglages AES/CD et MVS de NeoOSSC règlent l’acquisition du TVP7002. La récupération de cadence Wide Tolerance exige encore une validation au niveau FPGA et sur une source analogique.

[Profils et liaisons décodés](research/videoref/neoossc_122n3/) · [Firmware NeoOSSC et portée de la validation](firmware/neoossc-v1.22/README.md).
