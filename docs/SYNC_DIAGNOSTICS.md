# Diagnostics de synchronisation NeoOSSC

## Lancer Signal Check sur le firmware 1.22-n4syncv

1. Dans **Menu → Diagnostics → Signal Check**, choisir **5, 30 ou 60 secondes** avec gauche et droite. La durée initiale est de 5 secondes. Un test long permet de surveiller un défaut intermittent.
2. Appuyer sur **OK** et reproduire le défaut. La vidéo continue normalement. Il est inutile de mettre le jeu en pause pour tester la synchro.
3. Le bilan **Signal Check** apparaît automatiquement. Le temps affiché est celui de la fenêtre terminée. **Droite** relance la même durée et **BACK** revient au menu.
4. Appuyer sur **OK** pour obtenir le QR unique `N3-` et le scanner. Si la sortie HDMI est illisible, les touches **gauche/droite** font défiler **cinq fragments LCD**, numérotés `1/5` à `5/5`. Recopier les caractères de chaque fragment dans cet ordre, sans les numéros de page. **BACK** ou **MENU** ferme le QR.

Les anciens firmwares qui affichent directement le QR après cinq secondes gardent leur fonctionnement initial.

## Interpréter le bilan

- **♥** indique une correspondance ponctuelle ou partielle. Pour la phase, il s’agit seulement d’une comparaison locale favorable avec les deux échantillons voisins lors du précédent contrôle passif. Ce test ne déplace pas la phase.
- **♥♥** indique que le critère de la ligne est satisfait sur l’ensemble de la fenêtre. Un double cœur sur la fréquence exige en plus une correspondance avec le profil de référence.
- **!** signale un contrôle à faire. Une perte de synchro et une récupération interne du détecteur Wide sont des événements distincts. Un épisode de perte continu compte pour une seule coupure.
- **–** indique une information brute, un réglage inactif ou un contrôle indisponible. La largeur HSYNC et le numéro de phase ne suffisent pas à noter la netteté. La valeur de phase va de 0 à 31.

**STABLE** signifie que les observations progressives sont cohérentes pendant la fenêtre. Le diagnostic exige au moins deux observations, des compteurs renseignés, le même nombre de lignes et le même total horizontal. L’écart maximal entre périodes mesurées ne doit pas dépasser un quart de ligne. Une interruption, un échantillon manquant, une récupération Wide ou un défaut de verrouillage Wide lorsque celui-ci est activé empêche la double note. **CHECK MODE** invite à vérifier le choix AES 264p ou PAL 312p. Un signal arcade stable hors des références garde une appréciation de stabilité sans validation de sa fréquence.

### Repères de fréquence

Les compteurs utilisent l’horloge de référence de 27 MHz de l’OSSC. Pour chaque famille, la période minimale et la période maximale doivent toutes deux se trouver à moins d’un quart de ligne de la même référence, borne incluse. Ce choix reprend le seuil de cohérence du diagnostic N2. C’est une règle du banc de test, sans valeur de certification constructeur.

| Famille et horloge simulée | Total H × V | Horizontal | Vertical | Ticks par image |
|---|---:|---:|---:|---:|
| Neo Geo 24,000 MHz | 384 × 264 | 15,625 kHz | 59,1856 Hz | 456192 |
| Neo Geo 24,167828 MHz | 384 × 264 | 15,7343 kHz | 59,5995 Hz | 453024 |
| PAL, modèle 24,000 MHz | 384 × 312 | 15,625 kHz | 50,0801 Hz | 539136 |
| PAL, modèle 24,167828 MHz | 384 × 312 | 15,7343 kHz | 50,4303 Hz | 535392 |
| Arcade, timing CPS2 à 8 MHz | 512 × 262 | 15,625 kHz | 59,6374 Hz | 452736 |

Les paramètres Neo Geo à 24 MHz viennent de [MAME 0.276, horloges](https://github.com/mamedev/mame/blob/mame0276/src/mame/neogeo/neogeo.h) et [totaux](https://github.com/mamedev/mame/blob/mame0276/src/mame/neogeo/neogeo_spr.h). Le second oscillateur vient du [banc AES](../tests/sync_rtl/test_aes.cpp). Les deux variantes PAL sont des projections à 312 lignes, à confirmer sur une AES PAL physique. Le cas CPS2 utilise les [constantes de MAME](https://github.com/mamedev/mame/blob/mame0276/src/mame/capcom/cps1.h) et [leur utilisation dans CPS2](https://github.com/mamedev/mame/blob/mame0276/src/mame/capcom/cps2.cpp). Une concordance seule ne permet pas d’identifier la carte.

La fréquence verticale est 27 000 000 divisée par le nombre de ticks. Le résultat multiplié par le nombre de lignes donne la fréquence horizontale. Ces deux valeurs partagent la même mesure. La ligne **Samples / line** indique la configuration de l’OSSC. Aucun taux optimal universel n’est déduit. Le bilan utilise le dernier relevé progressif valide même si le signal a ensuite disparu.

## Contenu du QR

Le nouveau format `N3` conserve les 110 bits de synchronisation `N2` puis ajoute les statistiques de capture, les réglages, les timings de sortie et les informations EDID annoncées par l’écran. Le décodeur PC lit toujours les anciens codes `N2`. Les cœurs et l’indication de qualité de phase restent locaux : photographier le bilan si ces symboles sont nécessaires.

Le rapport contient le relevé à la fin de la capture. Si la synchro ou un
verrouillage Wide décroche, il conserve le premier décrochage et le dernier
relevé stable qui l’a précédé. Deux observations valides et concordantes
suffisent pour établir ce relevé stable. La lecture exploite les registres
existants du frontend et la configuration en service. L’acquisition vidéo
continue pendant le compte à rebours. Un défaut plus court que l’intervalle
entre deux relevés peut échapper au diagnostic. Quand la synchro est perdue,
les compteurs du frontend peuvent encore contenir leurs dernières valeurs.

## Analyse sur PC

Le [script Python](../tools/analyze_sync_qr.py) analyse le relevé en local.
Il ne communique ni avec la carte ni avec un service en ligne. Pour lire le
texte, Python 3.10 ou plus récent suffit. Depuis la racine du dépôt, essayer
ce relevé simulé issu du banc avec une perte de synchronisation.

```sh
python tools/analyze_sync_qr.py N2-4AIHN2QRAAMAYDCCDOTID5
```

On peut aussi recopier les deux lignes du LCD entre guillemets en les
séparant par une espace, par exemple `"N2-4AIHN2QRAAM AYDCCDOTID5 BACK"`.
Le mot BACK est facultatif. Pour lire le texte depuis l’entrée standard,
remplacer le code par `-`.

Pour analyser une photo PNG ou JPEG, inclure un seul QR avec sa bordure
blanche. Installer les deux dépendances une fois, puis lancer le script.
L’image ci-dessous est fournie avec le dépôt.

```sh
python -m pip install Pillow zxing-cpp
python tools/analyze_sync_qr.py --image tests/ossc122/osd-example.png --source "Simulation AES" --save essai-01.json
```

Pour suivre les essais, joindre le fichier JSON au relevé de test avec la
version exacte du firmware, le câblage et la manipulation effectuée.
`--source` est une indication fournie par l’utilisateur. Le QR ne permet pas
d’identifier automatiquement la console ou son oscillateur. `--save` refuse
d’écraser un fichier existant. `--json` envoie le rapport sur la sortie
standard. Les deux options fonctionnent aussi avec les cinq fragments LCD.

## Procédure d’analyse après lecture du QR `N3`

![Exemple simulé du QR N3 sur l’OSD](images/NeoOSSC-N3-QR-example.png)

Cet exemple vient du banc sans TV HDMI connectée ; ses champs EDID sont donc
indisponibles. Le téléphone doit capturer tout le carré blanc et sa bordure.

1. Scanner le QR et conserver le texte intégral `N3-...`. Sur PC, lancer
   `python3 tools/analyze_sync_qr.py 'N3-...' --json --save essai-01.json`.
   L’analyse se fait localement, sans serveur. Le script vérifie le CRC-16 et
   indique une erreur si le code a été recopié incorrectement.
2. Noter à côté du JSON : téléviseur et port HDMI, mode **HDMI Ultra HD**
   choisi sur la TV (**Standard** ou **Optimal**), câble ou intermédiaire,
   console, minute de la coupure, image affichée à la TV et BIN exact. Ces
   éléments ne sont **pas lisibles** dans l’EDID. Dans la notice Philips,
   Standard est conseillé pour un appareil ancien ou une image instable ;
   ce choix peut changer les capacités annoncées à l’OSSC.
3. Lire `event`, `loss_recorded`, `health.sync_drops` et la référence stable.
   Une perte de synchro d’entrée oriente d’abord vers la source RGBS, le
   câble, le seuil et la stratégie Wide. Si ces valeurs restent stables pendant
   un écran noir TV, la capture **ne prouve pas** l’état du lien HDMI : comparer
   la sortie, l’EDID et le comportement de la TV.
4. Lire `output` : résolution active, totaux H/V, fréquence calculée à partir
   du pixel clock calculé par le contrôleur, porches, VIC, mode RGB/YCbCr,
   matrice sélectionnée et effective, requête PQ et répétition de pixels.
   Un Line3x de 720 lignes actives n’est pas nécessairement un timing 720p
   HDMI standard. Pour une source SDR, la requête PQ doit être désactivée.
5. Lire `sink_edid` : identifiants fabricant/produit, résolution et fréquence
   préférées, CTA YCbCr444/422, son, PQ/HLG/BT.2020. Ce sont les **capacités annoncées**
   par la TV lors de la lecture EDID, pas la preuve du format accepté à cet
   instant. `valid=0` signifie que la lecture a échoué ou a été évitée faute
   de hotplug HDMI ; refaire le test sur le même port et comparer avec un
   autre câble ou mode TV.
   Les indicateurs YCbCr444/422 sont ceux du bloc CTA lu ; leur absence
   ne constitue pas un test de liaison HDMI.
6. Faire deux captures comparables en ne changeant **qu’un réglage à la fois**
   (par exemple 2×/3×, RGB/YCbCr444 ou Standard/Optimal). Comparer les JSON,
   la présence des coupures et les timings. Joindre les deux rapports au
   retour de test ; le QR seul ne permet pas de détecter un écran noir généré
   ou signalé uniquement par le récepteur HDMI de la TV.

Pour la Philips 50PUS8545/12, commencer par **HDMI (YCbCr444)**,
**YCbCr matrix = Auto** et **PQ signal test = Off** dans NeoOSSC, puis noter
le mode HDMI Ultra HD de la TV. Le manuel Philips donne
**Réglages → Paramètres généraux → HDMI Ultra HD → port HDMI → Standard/Optimal**
avec la source HDMI sélectionnée. Ce point ne change pas automatiquement dans
le firmware. [Manuel Philips officiel](https://www.documents.philips.com/assets/20230306/292728eadd9d428dabe7afbd00f9686c.pdf#page=56).

### Champs du rapport `N3`

| Groupe JSON | Mesures et réglages |
|---|---|
| `sample`, `stable_reference` | Entrée AV1/AV2/AV3, verrouillage Wide, lignes, durée de champ et largeur HSYNC en cycles de 27 MHz, total horizontal configuré et tolérance. |
| `health` | Durée du test, échantillons valides, pertes de synchro, min/max de période et drapeaux d’interruption/récupération. Les compteurs de 10 bits saturent à 1023. |
| `input_settings` | Phase, seuils et filtres de synchro, coast, filtre vidéo, méthode Wide, cadence et niveau de traitement, cadrage et recadrage Neo Geo, modes 2×/3× et dimensions actives d’entrée. |
| `output` | Dimensions actives, totaux, porches, impulsions H/V, pixel clock arrondi au kHz, VIC, RGB/YCbCr/DVI, matrice demandée/effective, PQ demandé, audio, aspect, ITC, répétition et état d’acquisition au moment du QR. |
| `sink_edid` | Validité de la base et du CTA, fabricant, produit et numéro de série EDID, mode préféré, extensions, YCbCr444/422 annoncés dans le CTA, capacités audio, PQ, HLG et BT.2020 RGB. Zéro si l’EDID est indisponible. |
| `firmware` | Version majeure/mineure et empreinte CRC-16 du suffixe ; le CRC-16 final protège le rapport saisi sur LCD. |

Les mesures d’entrée sont figées au premier décrochage de la capture. Les
réglages et l’EDID sont lus **à l’ouverture du QR** ; ils peuvent donc ne pas
décrire exactement la milliseconde d’un écran noir antérieur. Le code est un
symbole QR version 5-M, affiché d’un seul tenant sur les deux sections OSD.
Les cinq fragments LCD ne sont qu’une copie paginée du même code. Le rapport
contient aussi le numéro de série annoncé dans l’EDID : retirer cette valeur
avant de publier un rapport si l’on ne souhaite pas partager cet identifiant.

### Interprétation

Dans cet exemple, AV1 était verrouillée en Wide sur 264 lignes totales à
59,599 Hz avant la perte. Les compteurs du premier décrochage sont conservés
dans `sample`, avec des fréquences à `null` car le timing était invalide.
`stable_reference` contient le dernier relevé stable ou `null` s’il manque.

- `sync_lost` indique un timing devenu invalide après un relevé stable.
- `wide_lock_lost` indique une perte de verrouillage Wide avec un timing encore valide.
- `no_valid_timing` indique un timing invalide sans référence stable.
- `valid_without_stable_reference` indique qu’aucune paire stable n’a été confirmée.
- `recent_recovery` indique une correction récente signalée par le FPGA.
- `no_loss_recorded` indique qu’aucun décrochage n’a été enregistré.

Après le premier décrochage, le rapport est figé. Une reprise ultérieure
ne peut pas être déduite du QR. Une seconde capture permet de vérifier
l’état courant. En entrelacé, la fréquence verticale est celle des champs.
La largeur HSYNC est exprimée en microsecondes. Le total horizontal est un
réglage du scanconverter. Le format N2 ne comporte pas de somme de contrôle
du texte. Le script rejette les incohérences détectables, mais une erreur
de transcription plausible peut passer ces contrôles.

## Format `N2`

Le texte comprend le préfixe `N2-` et 22 caractères de l’alphabet
`ABCDEFGHIJKLMNOPQRSTUVWXYZ234567`. Chaque caractère porte cinq bits,
du plus significatif au moins significatif. Le QR est en version 1-L.
Les 110 bits se lisent dans l’ordre suivant.

1. Décrochage observé et présence d’un relevé stable, un bit chacun.
2. Drapeaux du relevé principal sur 7 bits. Les bits 0–1 indiquent l’entrée
   (0 pour AV1, 1 pour AV2 et 2 pour AV3). Les bits 2 à 6 indiquent, dans cet ordre,
   entrelacement, timing valide, verrouillage Wide, récupération récente
   et fonction Wide activée.
3. Total vertical, période de trame ou de champ et largeur de HSYNC
   sur 11, 20 et 8 bits respectivement. Les durées sont en cycles de 27 MHz.
   Wide rapporte le total nominal de 264 lignes lorsqu’il est verrouillé.
4. Total horizontal configuré dans le scanconverter et tolérance de longueur
   de ligne du TVP7002 sur 12 et 7 bits respectivement. Un total horizontal
   nul indique que le générateur sans signal fournit l’image.
5. Relevé stable sur 43 bits. Les quatre drapeaux à partir du bit 2 du relevé
   principal depuis entrelacement jusqu’à récupération récente sont suivis
   du total vertical, de la période et de la largeur de HSYNC, dans les
   mêmes unités et tailles. Le bloc vaut zéro en l’absence de relevé stable.

Pour un relevé valide, la fréquence verticale est 27 MHz divisés par la
période. La fréquence horizontale est le produit de la fréquence verticale
et du total vertical, divisé par deux en entrelacé.

## Format `N3` (firmware `n4syncv`)

Le texte comprend `N3-` et 119 caractères Base32, soit **595 bits**. Les
champs sont rangés du bit de poids fort au bit de poids faible ; les champs
non disponibles valent zéro. L’ordre précis est celui de
`sync_diag_make_qr()` et de `decode()` dans les sources. Ce tableau permet de
vérifier la frontière des groupes lors d’une modification ultérieure.

| Groupe | Bits | Contenu |
|---|---:|---|
| Synchronisation `N2` | 110 | Les champs N2 ci-dessus, identiques bit pour bit. |
| Santé de capture | 72 | Durée 6, bons relevés 10, pertes 10, drapeaux 6, minimum et maximum de période 20 chacun. |
| Réglages d’entrée | 103 | Phase, seuils, filtres, Wide, cadrage, recadrage, modes de lignes, dimensions actives. |
| Sortie et HDMI | 137 | Raster actif et total, fréquence pixel en kHz, porches, impulsions, VIC, mode TX, matrice, PQ, répétition, audio et autres réglages TX. |
| EDID TV | 125 | Validité, ID fabricant/produit, série, mode préféré, formats YCbCr CTA, son et capacités HDR annoncées. |
| Identification et contrôle | 48 | Version 5+7, CRC-16 du suffixe firmware, CRC-16/CCITT du paquet, puis 4 bits nuls. |

Le CRC-16/CCITT utilise le polynôme `0x1021`, l’état initial `0xFFFF`, et
traite les **575 premiers bits de données**, sans le préfixe `N3-`. Le
décodeur le recalcule et rejette également les quatre bits de bourrage non
nuls. La fréquence de sortie est déduite de l’horloge pixel arrondie au kHz
et des totaux H/V ; il ne s’agit pas d’une mesure externe du signal reçu
par la télévision.

Les codes QR sont générés avec Nayuki QR Code generator v1.8.0, sous licence
MIT. [Sources C du générateur](https://github.com/nayuki/QR-Code-generator/tree/v1.8.0/c)

## Rejouer le test du QR

Avec Python 3, Unicorn, Pillow, la bibliothèque système ZBar, Verilator,
Make et un compilateur C++, lancer depuis la racine du dépôt

```sh
python3 tests/neo_tune/signal_check.py chemin/firmware.bin /tmp/neoossc-signal
python3 tests/ossc122/test_sync_qr.py
python3 tests/sync_transition/run_tests.py
python3 tests/ossc122/run_diagnostic_qr.py chemin/firmware.bin /tmp/neoossc-qr
```

La première commande mesure les trois durées et la relance. Le test du décodeur vérifie les valeurs de référence et le calcul des fréquences.
Son test photo nécessite Pillow et zxing-cpp. Le test de transition vérifie le contrôleur
C. Le dernier test démarre le contrôleur du BIN dans un modèle des périphériques.
Il envoie les touches de la télécommande, simule une réception stable, une
absence de signal, une perte, puis une perte suivie d’une reprise. Il vérifie
aussi l’annulation par Back. Pour les quatre captures terminées, Verilator
rejoue les caractères de l’OSD avec la ROM de police du projet. ZBar lit le
QR dans chaque image et le test compare le résultat au LCD et aux mesures
injectées. Le même décodeur Python produit un fichier `report.json` par capture
terminée. Les images du compte à rebours et du QR en cas de perte sont
enregistrées dans le dossier de sortie. La réception analogique et le
transport HDMI restent à vérifier sur la carte.
