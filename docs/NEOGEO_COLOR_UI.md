# Lot 005 — couleur, faisceau horizontal et accueil ng03

> Mise à jour prioritaire : Nicolas a commandé un OSSC 1.8 livré en 1.12.
> La qualification de migration depuis 1.12 est obligatoire avant livraison ;
> voir [la règle de compatibilité](OSSC18_FW112_COMPATIBILITY.md). La portée
> « référence de conteneur » ci-dessous décrit uniquement le lot historique.

## Référence de firmware demandée

La famille retenue est [OSSC v1-series](http://www.infocult.com/m/ossc/fw/v1-series/).
Son README, récupéré le 14 novembre 2026, la destine aux PCB 1.8 ; les PCB
antérieurs nécessitent une modification. La copie et les empreintes de contrôle
sont dans `research/upstream/`. Ce projet vise le PCB 1.8.

Le répertoire propose actuellement les images 1.01 à 1.12. L'image officielle
1.12-aud sert de référence de conteneur ; les sources modifiées restent celles
de `marqs85/ossc`, branche `v1-series`, commit
`8dc29d36bab4878a721fb505837e81309a40a1d1`, qui annoncent 1.22. Une image 1.12
et ces sources de développement 1.22 ne sont pas déclarées équivalentes. Aucun
désassemblage du binaire 1.12 n'est substitué aux sources.

La charge utile 1.12 s'arrête avant l'offset logiciel 0x50000 prévu par notre
base 1.22. Elle ne permet donc pas de valider l'organisation FPGA/CPU de la
1.22 ni sa relocalisation secondaire. Seul son format de conteneur est comparé.

L'image officielle téléchargée mesure 322 817 octets, avec 322 305 octets de
charge utile. Les deux CRC et la taille exacte sont corrects. Cette charge
n'est pas multiple de quatre : l'ancien précontrôle était trop strict et la
rejetait. Il accepte maintenant ce format et rapporte les trois octets de fin
de mot que l'updater écrirait au-delà de la charge déclarée, toujours dans le
secteur effacé. Le contenu de ces octets n'est pas supposé connu. Cette
inspection ne valide ni flashage ni démarrage. Les nouveaux tests couvrent les
trois restes possibles avec le véritable empaqueteur C.

## Nouvel accueil

| Page | Fonction |
|---|---|
| Look presets | Actions de rendu existantes |
| Scanlines | Intensité, alternance, méthode, profils personnalisés |
| CRT masks | Masques et réglages de bordure existants |
| Framing | 320 intégral ou 304 centré |
| Color / gamma | Trois nouveaux sélecteurs numériques |
| Sync / RGBS | Réglages OSSC de synchro, seuils, tolérance et coast |
| Profiles/setup | Profils, OSD et réglages système |
| Advanced | Ancienne arborescence OSSC conservée |

Les libellés tiennent sur seize colonnes. Le tableau de navigation passe à
quatre niveaux pour accueillir l'ancienne arborescence sous Advanced, avec
garde de débordement. Le graphe complet des menus est contrôlé contre les cycles
et sa profondeur maximale de quatre niveaux. Les tables C réelles du nouvel
accueil et des pages couleur/cadrage sont compilées dans le banc hôte. Les
corps des anciennes pages sont des fixtures de liaison dans ce test ; leurs
effets matériels ne sont pas exécutés.

![Accueil et pages réelles rendus sur hôte](../validation/menu_preview.png)

Cette vue est un rendu hôte des tables compilées, pas une capture de l'OSD
matériel. Le LCD et le générateur OSD amont restent les moteurs d'affichage.

## Traitement numérique ajouté au FPGA

`rtl/neogeo_pixel.v` est déclaré dans le projet Quartus et instancié dans le
scanconverter, avant les masques et les scanlines. Le chemin combinatoire
effectue : niveaux → gamma → adoucissement horizontal. Il n'ajoute aucun
registre au chemin RGB : la latence externe testée reste huit horloges.
Son timing réel et son occupation FPGA doivent encore être mesurés sous Quartus.

| Sélecteur | Positions |
|---|---|
| Gamma curve | Off, Lift 0.85, Darken 1.15, Darken 1.35 |
| Digital levels | Full range, Lift shadows, Contrast, Dim 15/16 |
| H softening | Off, Light, Medium, Soft |

Les gamma sont des courbes artistiques originales, pas des tables VIDEOREF ni une
calibration d'écran. Chaque courbe comporte dix-sept points à pas de seize
codes, interpolés linéairement avec arrondi ; le code 255 conserve l'extrémité
255. Le fichier `tests/neogeo_pixel/knots.json` consigne les points et les
exposants. Les trois canaux utilisent la même courbe.

Les niveaux sont définis en entier sur 0–255 :

* Full range : identité.
* Lift shadows : `v + floor((255-v)/32)`.
* Contrast : zéro jusqu'à 8, puis `min(255, floor((v-8)*17/16))`.
* Dim : `floor((15*v+8)/16)`.

L'adoucissement utilise les valeurs déjà corrigées : Light = `(3v+p)/4`,
Medium = `(v+p)/2`, Soft = `(v+2p+q)/4`, avec arrondi au plus proche. `p` et `q`
sont les deux précédents pixels visibles. C'est un filtre causal : les contours
s'étalent vers la droite, jusqu'à un retard de contenu d'environ un pixel pour
Soft, sans retard supplémentaire des synchros. Il agit sur les pixels de sortie,
donc son apparence dépend du multiplicateur horizontal ; il ne reconstruit pas
un faisceau analogique calibré ni un filtre horizontal centré.

Le premier pixel visible est sans mélange ; le deuxième de Soft utilise la
moyenne de deux pixels. Hors zone visible, au reset ou lors d'un changement
de configuration, l'historique est invalidé. Les bordures et les lignes
précédentes ne doivent donc pas contaminer le début d'une ligne visible.

Les trois sélecteurs valent zéro par défaut. Le contrôleur ne les active que
sur RGBS progressif synchronisé, AV1 ou AV3. Ce n'est pas une détection
automatique de la Neo Geo : le rendu est choisi manuellement. Les autres
entrées restent en bypass. Les bits 25–30 auparavant réservés de misc_config
portent ces six bits de réglage ; les autres champs sont conservés.

Les trois octets de configuration sont ajoutés en fin de structure, sans
déplacer les anciens champs. Les IDs de profil 70–72 leur sont affectés ; les
lecteurs flash et SD remettent d'abord ces réglages en bypass pour les anciens
profils qui ne les contiennent pas. L'écriture physique des profils n'est pas
simulée par ce lot.

![Courbes et filtre calculés par le nouveau bloc RTL](../validation/color_preview.png)

## Vérification

`tools/run_bug_bench.py` exécute désormais sept étapes. Le nouveau bloc est
comparé à un oracle indépendant fondé sur les exposants et l'interpolation :
70 401 échantillons RGB, 64 combinaisons, chaque code d'entrée, impulsions,
marches, retours de lignes, changements de réglage et resets. La monotonie et
les extrémités gamma sont contrôlées. Les tests d'intégration du scanconverter
contrôlent 8 192 pixels changeants avec seize couples gamma/niveaux, combinés
aux masques et aux scanlines, en plus des 7 424 plateaux et 9 938 pixels de
non-régression existants. Le filtre en flux est vérifié au niveau de son bloc ;
le tampon de lignes réel et le timing de la mémoire des masques restent exclus.

`tools/run_preview_bench.py` produit aussi l'aperçu de l'accueil et une mire
du nouveau bloc (245 760 pixels RGB comparés à l'oracle). Ce sont des simulations
de blocs, pas des acquisitions Neo Geo ou des captures HDMI.

## Synchro AES et suite du portage

Le banc AES NTSC/PAL reste validé pour les sorties logiques normalisées de
l'ADC, les parasites synthétiques, la perte et la réacquisition. Il ne démontre
pas la tolérance à toutes les formes CSYNC AES non standard. Le mode VIDEOREF
Wide Tolerance est documenté mais son algorithme n'est pas reconstitué.

Les prochains critères sont une forme CSYNC traçable à une mesure ou à un
schéma précis, l'extraction ADC et son coast, puis les cas de détection de
trames et de verrouillage. Aucun réglage automatique expérimental de synchro
n'est activé sur la base de parasites inventés. Les profils verticaux de
faisceau, l'aperçu du raster complet, le lien CPU, Quartus et la récupération
sans JTAG restent à terminer. Voir [la qualification OSSC 1.8](OSSC18_VALIDATION.md).

