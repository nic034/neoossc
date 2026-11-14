# Périmètre vidéo Neo Geo : cinq axes retenus

14 novembre 2026. Cette feuille de route applique les priorités demandées :
scanlines, masques CRT, cadrage 320/304, couleurs/niveaux/gamma et faisceau léger.
Cible actuelle : OSSC classique 1.8, base `nic034/neoossc`.

> Périmètre précisé : [Neo Geo RGBS uniquement](NEOGEO_RGBS_SCOPE.json).
> La sortie HDMI OSSC et les cinq effets restent retenus ; les fonctions
> exclusivement 4K ou liées aux autres entrées sont écartées.
> Recherche de tables : [audit mémoire A02](VIDEOREF_MEMORY_AUDIT_A02.md).

## État et choix de travail

| Axe | Base vérifiée dans OSSC | Travail nécessaire |
|---|---|---|
| Scanlines réglables | Intensité, méthode multiplicative/soustractive, hybride, phase haut/bas et profils personnalisés | Profils doux adaptés au multiplicateur, contrôles de périodicité et de transition |
| Grille RGB, slot mask, shadow mask | Motifs A-Grille/TV/PVM/etc., table personnalisable et intensité | Qualifier des motifs distincts par géométrie, phase et rendu ; les noms TV/PVM ne prouvent pas une catégorie donnée |
| Cadrage 320/304 et bordures | Masques H/V, couleur/luminosité de bordure, taille et décalage de la fenêtre | Profils explicites 320 complet / 304 centré / manuel, exprimés en pixels source et traduits suivant le mode |
| Couleurs, niveaux, petites tables gamma | Gain/offset analogiques par canal dans le pilote TVP7002 | Ajouter ou récupérer un chemin numérique LUT RGB ; aucune LUT gamma générique RGB n'est identifiée dans ce scanconverter |
| Adoucissement horizontal et faisceau | Profil vertical réalisable en partie par scanlines personnalisées ; LPF analogique et reverse LPF existants | Qualifier un petit filtre horizontal et son placement dans le pipeline ; le reverse LPF existant est un renforcement, pas ce filtre |

Les blocs VIDEOREF correspondant à ces cinq fonctions restent à identifier. La
logique CE/Pro A01 ne leur est pas attribuée. Une fonctionnalité construite à
partir d'OSSC devra être décrite comme telle ; une équivalence VIDEOREF exige un
bloc source identifié et des comparaisons fonctionnelles et temporelles.

## 1. Scanlines : intensité, alternance, profil

Sources : `inc/avconfig.h`, `src/menu.c` et `av_controller.c` dans
`software/sys_controller`, puis `rtl/scanconverter.v`.

- Intensité générale codée sur 4 bits, affichée par pas nominaux de 6,25 %.
  La désactivation utilise le mode/overlay ; une force zéro codée n'est pas
  synonyme d'une transmission parfaitement transparente.
- Hybride : **0 à 28** dans le menu, registre de 5 bits. Le précédent banc
  balayait 0 à 16 ; il a été étendu à la limite réelle du firmware.
- Profil vertical : six intensités personnalisées. Zéro signifie sous-ligne
  sans overlay ; 1–16 sélectionnent les forces codées 0–15.
- Profil horizontal logiciel : six colonnes personnalisées ; le matériel a
  dix emplacements. Les quatre emplacements restants doivent rester inactifs.
- Phase haut/bas : placement spatial des lignes. `sl_altern` intervient dans
  l'initialisation de phase pour le bob de contenu entrelacé ; ce champ ne
  constitue pas un effet générique de clignotement une image sur deux.

Pour la Neo Geo progressive, commencer par des profils spatiaux stables.
L'alternance temporelle éventuelle doit être une option spécifiée et testée
séparément, avec sa conséquence visuelle. La forme des profils doit être
adaptée à Line2x…Line6x ; ne pas supposer six sous-lignes dans tous les modes.

**Défaut corrigé avant exploitation des profils :** le constructeur de
colonnes parcourait dix éléments de `sl_cust_c_str[6]`. UBSan reproduit les
lectures hors limites et le test constate que les réglages voisins deviennent
des colonnes fictives. Une borne à la taille réelle du tableau laisse les
colonnes matérielles supplémentaires désactivées. Aucun champ ni format de
profil persistant n'est agrandi.

## 2. Trois familles de masques CRT

Sources : `software/sys_controller/src/shmask_arrays.c`,
`software/sys_controller/av_controller.c`, `ip/sc_config/sc_config_top.sv`
et les calculs de masque dans `rtl/scanconverter.v`.

Le matériel conserve 256 mots de **11 bits**, adressés par deux compteurs de
4 bits : une période maximale 16 × 16. Le conteneur logiciel utilise des mots
32 bits ; cela ne rend pas les motifs matériels RGB 24 bits. Chaque mot code
la sélection des canaux renforcés, un renforcement commun et une atténuation.
Le moteur multiplie puis sature à 255 ; un gain peut augmenter la luminosité.

Motifs à qualifier :

- **Grille RGB** : bandes verticales par canal, répétition horizontale ;
- **Slot mask** : ouvertures allongées séparées par des ponts horizontaux ;
- **Shadow mask** : motif de points/triades décalés entre rangées.

Les motifs proposés seront des tables explicites, avec intensité et phase.
Vérifier leur ancrage à la fenêtre visible, le comportement après recadrage,
la répétition à chaque ligne et la cohérence selon le multiplicateur. Les
compteurs OSSC suivent les pixels de sortie : une période en pixels de sortie
ne conserve pas automatiquement sa taille en pixels source.

Tests nécessaires : mire blanche et rampes RGB, gain moyen, saturation,
périodicité 2D, changement de motif sans mélange partiel de tables. Aucun des
trois rendus ne sera présenté comme une émulation calibrée d'un tube réel
sans mesures et référence de tube.

## 3. Cadrage Neo Geo, 320/304 et bordures

Sources : `software/sys_controller/src/video_modes.c` et les comparateurs de
fenêtre `X_OFFSET/X_SIZE/Y_OFFSET/Y_SIZE` dans `rtl/scanconverter.v`.

Le wiki NeoGeo documente une largeur active de 320 pixels, et une hauteur
active de 224 en NTSC ou 256 en PAL. La proposition **304 centré** est donc
une fenêtre de cadrage choisie : `320 - 8 - 8 = 304`, pas un autre mode matériel
Neo Geo établi par cette analyse. Ne pas en déduire que tous les jeux utilisent
la même zone ou qu'une bordure noire doit être supprimée automatiquement.

Profils de travail :

| Profil | Fenêtre source souhaitée | Commandes indépendantes |
|---|---|---|
| 320 complet | Toute la largeur active échantillonnée et validée | Position H/V, bordures facultatives |
| 304 centré | 8 pixels masqués de chaque côté d'une base 320 | Position et ajustement manuel |
| Manuel | Largeur et décalage explicites | Bordures H/V, couleur et luminosité |

Dans les modes où la répétition entière s'applique,
`x_size=(h_active-2*mask.h)*(x_rpt+1)` et `x_start_lb=mask.h`. Le code dispose
cependant de branches particulières selon le mode ; il faut les vérifier avant
de traduire huit pixels source en échantillons ou pixels de sortie. Dans un
mode générique, le nombre d'échantillons n'est pas nécessairement 320.

Le cadrage ne doit pas changer implicitement cadence, synchronisations,
phase d'échantillonnage ou ratio. Garder le réglage vertical indépendant,
tenir compte de PAL/NTSC et distinguer masquage des bords, zone active HDMI
et changement de timing. Essais : mire de coordonnées, repères aux quatre
coins, fenêtres décentrées, jeux utilisant les extrêmes, tous les modes cibles.

Sources externes consultées le 14 novembre 2026 :
https://wiki.neogeodev.org/index.php/Display_timing
https://wiki.neogeodev.org/index.php/Frame_size
Le wiki est une documentation communautaire du matériel ; une mesure sur la
console/OSSC cible reste nécessaire pour le profil d'échantillonnage retenu.

## 4. Couleurs, niveaux et gamma par petites tables

Les gains/offsets de `color_setup_t` pilotent le TVP7002. Ils ne prouvent pas
l'existence d'une correction gamma numérique. La RAM de palette Lumacode
sert au décodage de Lumacode et ne remplace pas trois lectures RGB arbitraires
pour l'entrée Neo Geo analogique.

Option de conception à évaluer : trois LUT de 256 valeurs de 8 bits,
une par canal, soit **768 octets de données**. Le coût physique dépend des
ports de lecture, de la granularité des RAM et d'un éventuel double tampon ;
768 octets n'est pas une mesure de l'occupation FPGA.

Spécification minimale : identité exacte par défaut, noir/blanc réglables,
correction par canal et convention de gamma documentée. Construire les tables
hors du chemin pixel ; ne pas exécuter de puissance flottante par pixel.
L'ordre gamma/masques/scanlines et les arrondis doivent être définis avant le
raccordement. Une atténuation en RGB codé n'est pas une simulation physique
d'un traitement en lumière linéaire.

Tests : 256 entrées de chaque table, identité sans perte, monotonie, gris
neutres, extrêmes, saturation, chargement cohérent entre canaux et absence de
mélange de deux versions de table pendant l'affichage.

## 5. Adoucissement horizontal et faisceau léger

Le LPF analogique existant et le reverse LPF ne suffisent pas à démontrer un
filtre horizontal numérique équivalent au VIDEOREF. Étudier un noyau FIR très
court, par exemple `[1,2,1]/4`, comme **référence de conception OSSC** à comparer,
pas comme un algorithme VIDEOREF retrouvé.

Contraintes : force nulle transparente, somme des poids conservant un aplat,
arrondis bornés, traitement des bords, aucun mélange entre deux lignes et
latence fixe identique en bypass. Pour un noyau centré à trois points, les
échantillons voisins et le retard de la sortie centrale doivent être
raccordés avec DE/HSYNC/VSYNC et les coordonnées.

Exprimer la largeur souhaitée en pixels source et vérifier sa conversion dans
chaque mode de répétition/échantillonnage. Placer conceptuellement ce traitement
sur l'image avant le motif de phosphore pour éviter de flouter la grille RGB ;
le point exact et l'ordre avec les LUT couleur restent à qualifier.
Le profil vertical du faisceau peut d'abord exploiter les sous-lignes OSSC,
avec une éventuelle dépendance à la luminance déjà disponible via l'hybride.

Tests : impulsion, marche noir/blanc, damier, texte, aplat, première/dernière
colonne et changements de ligne. Vérifier que l'intensité, la largeur et les
bords sont stables lors des changements de multiplicateur.

## Recherche ciblée dans la reconstruction VIDEOREF

| Axe recherché | Indices structurels à suivre | Preuve à obtenir avant portage |
|---|---|---|
| Scanlines | Compteurs de sous-ligne, phase/champ, multiplication/atténuation | Relier coordonnées et coefficients au flux RGB, puis reconstruire le bloc complet |
| Masques CRT | Tables périodiques 2D et sélection de gains par canal | Décoder contenu/adressage et montrer que le bloc module les canaux vidéo |
| Cadrage | Comparateurs de coordonnées, limites, blanking/DE | Identifier unités, référence de coordonnées et effet exact sur la fenêtre |
| Gamma/niveaux | Mémoires de tables, rampes monotones, trois voies | Extraire tables et ports, résoudre sélections, polarités et latence |
| Faisceau/adoucissement | Retards courts de pixels, sommes pondérées, coefficients DSP | Prouver voisinage horizontal, poids, arrondis, saturation et synchronisation |

Le checkpoint contient des champs M10K/DSP, notamment largeurs de ports,
sélections de sorties, coefficients et cascades dans les références. Ils
constituent des pistes. Une petite mémoire ou un additionneur isolé ne prouve
aucun des effets ci-dessus. Les alias DSP et conversions de ports non validés
restent des frontières explicites de l'analyse.

## Ordre des lots et validation actuelle

1. Sécuriser et qualifier scanlines/profils ; cadrage explicite 320/304.
2. Définir et tester les trois familles de masques.
3. Qualifier les LUT couleur/niveaux/gamma et leur chargement.
4. Qualifier le filtre horizontal et le profil de faisceau léger.
5. Pour chaque lot, distinguer origine OSSC, bloc VIDEOREF identifié, proposition
   nouvelle, test numérique, simulation du pipeline et essai matériel.

La compilation C isolée de la boucle réelle de colonnes passe désormais
1 024 configurations en debug ASan/UBSan et en release. Le banc RTL a été
étendu à toutes les valeurs hybrides du menu : 7 424 plateaux et 9 938 pixels
actifs passent, sur l'entrée RGB externe avec primitives LPM modélisées.
Ce banc ne qualifie pas encore les phases spatiales des nouveaux motifs, les
réglages en pleine image, la capture analogique, le tampon de lignes ni le HDMI.

Journaux : `validation/custom_columns_fixed.log`,
`validation/five_axes_presets.log`, `validation/five_axes_video_rtl.log`.
La construction complète RISC-V/Quartus et les essais sur matériel restent à
exécuter. Aucun firmware à flasher n'est livré par ce lot.
