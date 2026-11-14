# Analyse du code reconstruit avant intégration dans OSSC

14 novembre 2026 — analyse A01, basée sur NeoOSSC `e1d2815` et le checkpoint
`REA_VIDEOREF_checkpoint_20261113_lot006.zip`.

## Résultat

**Les deux fonctions récupérées décrivent des tables internes de LUT, pas des
effets vidéo complets. Leur intégration dans le firmware OSSC reste prématurée.**
Leurs tables brutes sont cohérentes entre le C reconstruit, le Verilog et les
bits de configuration. En revanche, elles omettent des parties du circuit qui
modifient leur comportement à la frontière des sorties physiques.

Cette analyse a relu les bits de **810 champs sur 30 cellules LAB** : les deux
cellules sélectionnées, les dix cellules de leurs LAB respectifs et leurs
voisins directement routés, sans doublon par variante. Les valeurs concordent
avec les CSV du checkpoint. **331 champs explicitement présents** concordent
aussi avec la base IR et les lignes du véritable fichier `.bt`. Les autres
valeurs ont été lues dans les bits ; elles ne sont pas devinées depuis
l'absence d'une ligne dans l'export.

Les empreintes des fichiers d'entrée sont vérifiées contre le manifeste du
checkpoint. Les preuves détaillées, positions octet/bit, lignes CSV/BT,
sélections et voisinages sont dans `reconstruction_audit.json`. Cette cohérence
interne porte sur la cartographie logicielle Mistral figée ; elle ne constitue
pas une mesure indépendante du matériel.

## Ce que fait réellement le code disponible

| Code disponible | Fonction établie | Rapport avec le traitement vidéo |
|---|---|---|
| `src/codec.c` du checkpoint | Décompression bornée de la configuration FPGA par nibbles | Outil d'analyse sur ordinateur, pas un filtre vidéo |
| `src/lut4a_model.c` | Lecture d'un bit d'une table brute de 16 entrées | Référence interne de LUT, sans routage ni état |
| `results/functional/fragments.c`, importé ici dans `../fragments.c` | Deux expressions booléennes spécialisées | Aucun pixel, canal RGB, compteur de ligne ou effet identifié |
| `src/route_fixed_model.c` | Accumulation d'une parité de routage fixe ; rejet d'une étape inconnue | Transfert logique de routage, sans LUT, registre ni horloge |
| `../raw_lut4a.sv` | Transcription combinatoire des deux tables brutes | Prototype de recherche exclu du projet Quartus OSSC |
| Payload de mise à jour VIDEOREF | Octets conservés, code applicatif non récupéré | Architecture CPU et sémantique du payload non établies |

Les expressions C normalisent chaque argument sur son bit de poids faible
avec `&= 1`. Ainsi, l'argument 2 se comporte comme 0 et 255 comme 1. Le C et
le Verilog n'ont ni état, ni reset, ni horloge ; leurs signatures ne permettent
pas à elles seules de préserver les dépendances temporelles du circuit source.
L'analyse a vérifié **512 appels C** avec les arguments 0, 1, 2 et 255.

## Fragment CE : logique mixte avec une entrée issue d'un registre

Cellule `LAB.002.002.4`, masque complet `ffd5fffdf4f0f5f4`, table A `f5f4`,
mode `D_F`, donc quatrième entrée brute `ta = D` dans le modèle documentaire.

Expression équivalente de la table brute :

```text
y = c OR ((NOT a) AND (b OR ta))
```

Les quatre arguments influencent la table. Elle contient 11 sorties à 1 et
5 à 0. Dans cette convention brute, elle décroît avec `a` et croît avec les
autres entrées. Ces propriétés ne nomment pas une fonction vidéo et peuvent
changer de présentation avec les polarités aux ports.

| Argument brut | Route entrante | Sélection à la sortie de la cellule source |
|---|---|---|
| a | `LAB.001.004.1:FFB1` | REG, chemin de registre sélectionné |
| b | `LAB.002.002.7:FFB1L` | NLUT, chemin combinatoire sélectionné |
| c | `LAB.001.004.9:FFT0` | NLUT, chemin combinatoire sélectionné |
| ta = D | `LAB.002.002.4:FFB0` | REG, registre de la même cellule |

Le nom d'un port `FF…` ne suffit donc pas à le classer comme sortie de registre :
les bits de sélection doivent être lus. C'est notamment visible sur `FFB1L`.

Constats supplémentaires sur la cellule sélectionnée :

- `ARITH_SEL = LUT`, directement relu comme encodage `0x6`, même si ce champ
  n'apparaît pas dans son export BT ;
- `TDFF0 = NLUT` : la sortie FFT0 contourne le registre correspondant ;
- `BDFF0 = REG`, `BCLK_SEL = CLK2` : D reçoit un chemin de registre local ;
- `BPKREG0 = BPKREG1 = 1`, `BEF_SEL = E` : le chemin d'entrée des registres
  doit aussi tenir compte du multiplexage E/F, documenté dans les références ;
- FFT0 dessert `LAB.001.004.4:F0` dans le graphe de routage corrigé.

Le retour `FFB0 → D` est un retour local via un registre sélectionné, **pas une
preuve que la sortie de la LUT A est rebouclée sur elle-même**. Les sélections
PKREG/E/F peuvent alimenter le registre par un autre chemin. Son contenu,
son reset et son évolution temporelle ne sont pas reproduits par la fonction C.
`CLK2` est un choix local de multiplexeur, pas une fréquence connue.

Enfin, `NLUT` désigne le chemin combinatoire de la cellule ; il ne démontre pas
que la table A isolée est directement la fonction complète à FFT0. Les autres
LUT internes, sélecteurs et modes doivent être composés avant d'affirmer cette
équivalence.

## Fragment Pro : cellule en mode additionneur

Cellule `LAB.001.039.5`, masque complet `0095ff00003cff6a`, table A `ff6a`,
mode `E_0`, donc `ta = E0` dans le modèle documentaire.

La table brute peut s'écrire :

```text
y = ta OR (a XOR (b AND c))
```

Elle contient 12 sorties à 1 et 4 à 0. Ses quatre arguments interviennent ;
`a`, `b` et `c` sont non monotones, `ta` est croissant dans la convention brute.
La présence d'un XOR ne suffit pas à identifier une somme de pixel ou un effet.

| Argument brut | Route entrante | Sélection à la sortie de la cellule source |
|---|---|---|
| a | `MLAB.003.035.6:FFB1` | Hors du modèle LAB de cet audit |
| b | `LAB.001.035.6:FFB0` | REG |
| c | `LAB.001.035.7:FFT0` | REG |
| ta = E0 | `LAB.001.038.8:FFT1` | REG |

Le nom MLAB ne prouve pas que cette cellule est employée en mémoire. Sa
configuration mémoire/logique demande un audit spécifique ; elle n'est pas
assimilée à une simple LUT LAB ici.

Constats supplémentaires :

- **`ARITH_SEL = ADDER`, encodage physique `0x1`**, concordant avec le BT ;
- `TDFF0 = BDFF0 = NLUT` : les deux sorties FFT0/FFB0 utilisées choisissent
  le chemin combinatoire de la cellule ;
- `TCLK_SEL = BCLK_SEL = OFF` pour cette cellule ; cela ne rend pas ses
  entrées indépendantes des registres présents dans les cellules sources ;
- dans le même LAB, les cellules 0 à 8 choisissent ADDER, la cellule 9 LUT ;
  cette proximité ne prouve ni la continuité d'une chaîne ni sa largeur utile ;
- FFT0 dessert `LAB.001.038.1:E1`, FFB0 dessert `LAB.001.038.2:B`.

La cellule exige donc l'analyse des autres LUT internes, du chemin arithmétique,
des retenues/partages et des sélecteurs de sortie. Le fragment `ff6a` seul ne
constitue pas le bloc arithmétique complet. Aucun lien avec scanlines, masques
CRT, gamma ou mise à l'échelle n'est établi.

## Inventaire physique : encodages, sans mesure d'occupation utile

| Variante | Cellules physiques LAB examinées dans les CSV | ARITH_SEL LUT | ARITH_SEL ADDER |
|---|---:|---:|---:|
| CE | 22 300 | 16 024 | 6 276 |
| Pro | 43 100 | 28 643 | 14 457 |

Ces nombres incluent les cellules sans utilisation démontrée. Ils ne mesurent
ni des additionneurs applicatifs actifs ni le budget nécessaire au portage sur
le Cyclone IV de l'OSSC. Les MLAB sont exclus de cet inventaire.

## Conditions manquantes avant intégration

| Point à établir | État après analyse |
|---|---|
| Tables brutes, champs et provenance locale | Recoupés sur le périmètre décrit |
| Routage des quatre entrées de chaque fragment | Identifié ; parités fixes paires dans l'audit précédent |
| Polarités réelles aux ports LUT | Non établies ; les réserves de nextpnr demeurent |
| Fonction complète à FFT0/FFB0 | Non établie : composition interne et sélection arithmétique manquantes |
| Registres, enables et resets | Sélections partielles connues, modèle temporel incomplet |
| Horloges et changements de domaines | Choix locaux identifiés sur le voisinage LAB ; fréquences et domaines non établis |
| Signification vidéo et interface d'un effet | Non identifiées |
| Équivalence d'un effet sur OSSC | Impossible à conclure avec les seuls fragments disponibles |

Les étapes suivantes doivent partir d'une frontière complète : identifier et
composer les sorties de cellule, qualifier les polarités, ajouter les registres
et leurs contrôles, puis relier ce circuit à un comportement vidéo observable.
Le banc OSSC pourra alors comparer un véritable bloc source à son adaptation.

## Reproduction et état du firmware

```sh
python3 tools/analyze_videoref_reconstruction.py CHEMIN/REA_VIDEOREF
python3 research/videoref/test_analysis.py
```

L'analyse utilise uniquement la bibliothèque standard Python, et GCC pour les
tests du C reconstruit. Les quatre tests vérifient les propriétés booléennes,
la reconstruction des tables par leur forme algébrique sur 279 masques,
la normalisation C et les limites de qualification de l'audit sauvegardé.

Les références exactes et leurs empreintes figurent dans le JSON :
`lab-mux.txt`, `lab-doc.txt`, `lab-cell.svg`, le code nextpnr archivé dans le
checkpoint, les trames CRAM, les exports et les bases de routage corrigées.
Mistral est figé à `de01f8ed2fc654c8035c9c36c4672fe071ed0045`, nextpnr à
`5e2718b6364e189e414c35b8eef3db4d5e3c0773` selon le checkpoint.

**Aucune modification du code du firmware OSSC dans cette analyse.** Les
modules de recherche restent exclus de `ossc.qsf`. Les résultats du banc vidéo
du lot 002 demeurent des résultats locaux de simulation. La CI du commit
`e1d2815` avait échoué sans exécuter de step ni produire de journal de job ;
la cause de cet échec n'a pas été établie.
