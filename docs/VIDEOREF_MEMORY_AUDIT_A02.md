# VIDEOREF A02 : mémoires candidates, périmètre Neo Geo RGBS

14 novembre 2026. Suite de l'analyse avant portage, depuis NeoOSSC `52eff2c`
et le checkpoint REA VIDEOREF lot 006. Le périmètre est désormais **entrée Neo Geo
RGBS → cinq familles d'effets retenues → sortie HDMI OSSC**, sans fonction
propre au 4K ni chemin d'entrée sans rapport avec RGBS.

## Résultat vérifié

Le contenu initial brut des mémoires M10K a été relu directement dans les
trames CRAM et confronté aux exports textuels et aux bases de routage.

| Mesure | CE | Pro |
|---|---:|---:|
| Blocs M10K inventoriés | 393 | 601 |
| Mots de 40 bits relus et comparés au BT | 100 608 | 153 856 |
| Bits de contenu initial relus | 4 024 320 | 6 154 240 |
| Champs globaux M10K relus | 3 930 | 6 010 |
| Parmi eux, champs explicites recoupés avec le BT | 1 546 | 2 305 |
| Cellules MLAB examinées | 6 780 | 13 380 |
| Champs TMODE/BMODE MLAB relus dans les bits | 13 560 | 26 760 |
| Cellules MLAB en mode RAM/ROM selon cette cartographie | 0 | 0 |
| M10K retenus comme candidats par géométrie | 18 | 24 |

Les **254 464 mots** initiaux valent tous `0xffffffffff` dans le modèle physique.
Le mot RAM n'est pas assimilé à une couleur blanche, ni à un mot logique à
l'adresse utilisateur. Aucune table gamma ou table de masque non uniforme
n'est donc extraite de cette initialisation M10K.

Cela ne prouve pas que ces fonctions sont absentes : les mémoires peuvent
changer après configuration ; des tables peuvent être réalisées dans des LUT
logiques, et leur emplacement pourrait être ailleurs. Aucun contenu de RAM en
cours d'exécution n'a été capturé, aucun rôle applicatif n'est attribué à ces
mémoires et aucun état de chargement dynamique n'est démontré ici.

## Groupes candidats à suivre

Critère de présélection : exactement huit broches ADDRB routées, issues de huit
sources nommées distinctes, et au moins huit broches de données DATABOUT
utilisées dans le graphe. Les nombres de broches distinctes et de routes de
fanout sont comptés séparément. Ce critère sélectionne une géométrie compatible
avec une recherche de petites tables ; il ne reconnaît ni gamma, ni RGB, ni
phosphore, ni écriture active.

| Variante | Groupes ayant exactement les mêmes sources ADDRB | Qualification |
|---|---|---|
| CE | Six groupes de trois mémoires | Structure commune d'adressage constatée |
| Pro | Six groupes de trois, plus un groupe de six | Structure commune d'adressage constatée |

Exemples :

- CE : `M10K.029.024`, `.029.025`, `.029.028` partagent les huit sources ADDRB ;
- Pro : `M10K.038.017`, `.038.019`, `.041.019` partagent les huit sources ADDRB.

La ressemblance de structure entre variantes est une piste de travail, pas
une équivalence de fonction démontrée. Trois banques communes ne suffisent
pas à nommer R/G/B. Le groupe supplémentaire Pro n'est pas classé « 4K »
sur le seul fait qu'il n'apparaît pas dans cette présélection CE.

Les ports A/B des candidats sont configurés sur une largeur de 40 dans le
modèle, tandis que seuls certains bits de sortie peuvent être routés. Les
huit bits d'adresse nommés ne sont pas nécessairement les broches 0 à 7 :
les signatures exactes sont conservées. L'ordre des 256 lignes physiques RAM
n'est pas présenté comme l'ordre d'adressage logique d'une LUT à porter.

`WREN` est visible sur certains blocs et absent du routage nommé de certains
autres. Son absence n'est pas une preuve d'absence d'écriture : il reste à
résoudre les sélecteurs de contrôle, constantes éventuelles et enables.

## Filtrage demandé : RGBS et Neo Geo uniquement

Le contrat de reprise est dans `NEOGEO_RGBS_SCOPE.json`.

À conserver dans le portage : capture RGBS utile à la Neo Geo, synchronisations,
coordonnées/DE, scanlines/profils, trois familles de masques CRT, cadrage
320/304, bordures, niveaux/gamma simples, adoucissement et faisceau léger,
ainsi que les contrôles, profils et sortie HDMI indispensables à ces fonctions.

À écarter : sortie 4K et logique exclusivement destinée à son scaler, autres
entrées et traitements spécifiques à d'autres sources, HDR/gamut étendu sans
besoin pour cette cible, traitements entrelacés inutiles au mode Neo Geo
progressif choisi, audio et périphériques sans lien avec le chemin vidéo.

Un bloc partagé reste utile si une fonction retenue en dépend. Un filtre
pouvant fonctionner en 4K n'est pas automatiquement une fonction exclusivement
4K ; sa partie générique RGB peut être réutilisable. Les 42 candidats restent
**non classés quant à leur lien RGBS**, jusqu'à résolution de leurs connexions.
L'analyse ne supprime pas les fonctions originales du firmware OSSC.

## Preuves et vérifications

`tools/analyze_videoref_memories.py` vérifie les empreintes de ses entrées contre
le manifeste du checkpoint et produit :

- `research/videoref/memory/m10k_inventory.csv` : les 994 blocs, leurs sélections,
  empreintes de contenu brut, compteurs de broches/routes et présélection ;
- `shared_address_groups.json` : tous les groupes candidats avec les huit
  sources d'adresse exactes ;
- `candidate_routes.json` : routes complètes de trois exemples par variante,
  source, destination et ligne d'origine ;
- `summary.json` : décomptes, empreintes, provenance et limites.

Les 10 240 coordonnées RAM d'un bloc M10K, décrites dans `m10k-mux.txt`, ont été
comparées une par une à la table C générée `bmux_cram_bpos`. Les champs sont
relus selon `pos2bit` et le modèle Mistral figé ; les 256 lignes de chaque bloc
concordent avec les lignes réelles du BT, dont la provenance est contrôlée.
Les deux champs de mode de chaque cellule MLAB concordent aussi avec le CSV
indépendamment relu depuis les bits. Les commandes ne reconstruisent ni ne
remplacent les bases IR corrigées du checkpoint.

Le code Mistral complémentaire est archivé sans modification dans
`research/videoref/reference/cv-bmux.cc`, avec sa licence BSD. Révision :
`de01f8ed2fc654c8035c9c36c4672fe071ed0045`, source :
https://github.com/Ravenslofty/mistral/blob/de01f8ed2fc654c8035c9c36c4672fe071ed0045/libmistral/cv-bmux.cc
La géométrie du dé/package du modèle ne constitue pas une validation du pinout
réel de la carte Videoref.

Tests de `research/videoref/test_memories.py` :

- 512 configurations asymétriques de 40 bits, comparées à un oracle C lisant
  une représentation CRAM linéaire, alors que l'extracteur lit les trames ;
- mutation d'un bit et contrôle de son poids exact dans le mot extrait ;
- contenus uniformes/non uniformes, tailles invalides, bornes de mots ;
- cohérence de l'inventaire, des groupes et de la qualification « rôle inconnu ».

Cette validation ne repose donc pas uniquement sur le cas réel uniforme,
qui pourrait masquer une permutation de bits. Elle valide la lecture dans
le modèle documentaire, sans établir les polarités et le comportement réel
des ports mémoire à l'exécution.

```sh
python3 tools/analyze_videoref_memories.py CHEMIN/REA_VIDEOREF
python3 research/videoref/test_memories.py
```

Les trois tests passent localement. Aucun code de firmware OSSC n'est modifié
dans ce lot ; aucun effet nouveau ni fichier à flasher n'est livré.

## Prochaine étape utile, sous le filtre RGBS

1. Partir des groupes d'adressage communs, résoudre leurs contrôles d'écriture,
   enables et constantes, puis suivre les bits de données vers leurs premières
   opérations consommatrices. Ne pas entreprendre un décodage des chemins
   d'entrée inutiles au RGBS ou des blocs exclusivement 4K.
2. Classer les groupes avec des preuves : lié au chemin RGB/effet retenu,
   exclusivement hors périmètre, ou encore inconnu. Ne pas identifier une
   table gamma à partir du seul nombre de banques ou de bits d'adresse.
3. Si une table utile est chargée à l'exécution, identifier sa source et son
   protocole de chargement ou capturer son contenu. L'uniformité de l'état
   initial n'en fournit pas les coefficients.
4. Qualifier le bloc complet et son oracle avant de le raccorder au banc OSSC.
   Les cinq axes restent ceux du document `NEOGEO_VIDEO_SCOPE.md`.
