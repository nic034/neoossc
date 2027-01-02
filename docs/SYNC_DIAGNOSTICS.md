# Diagnostics de synchronisation NeoOSSC

Firmware actuel : [NeoOSSC 1.22-n4hdr3](../firmware/README.md). Voir aussi [réglages HDMI et comparaison stock 1.22](HDMI_COMPATIBILITY.md).

## Lancer Signal Check sur NeoOSSC 1.22-n4hdr3

1. Dans **Menu → Diagnostics → Signal Check**, choisir **5, 30 ou 60 secondes** avec gauche et droite. La durée initiale est de 5 secondes. Un test long permet de surveiller un défaut intermittent.
2. Appuyer sur **OK** et reproduire le défaut. La vidéo continue normalement. Il est inutile de mettre le jeu en pause pour tester la synchro.
3. Le bilan **Signal Check** apparaît automatiquement. Le temps affiché est celui de la fenêtre terminée. **Droite** relance la même durée et **BACK** revient au menu.
4. Appuyer sur **OK** pour obtenir le QR unique `N4-` et le scanner. Si la sortie HDMI est illisible, les touches **gauche/droite** font défiler **cinq fragments LCD**, numérotés `1/5` à `5/5`. Recopier les caractères de chaque fragment dans cet ordre, sans les numéros de page. **BACK** ou **MENU** ferme le QR.

Un seul QR regroupe le rapport. Le firmware ajuste la taille à la résolution de sortie et centre le carré avec son message. En cas d’échec de la génération, **OK** réessaie sans ouvrir les pages LCD d’un ancien test.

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

Le format historique `N3` conserve les 110 bits de synchronisation `N2` puis ajoute les statistiques de capture, les réglages, les timings de sortie et les informations EDID annoncées par l’écran. Le format actuel `N4` complète N3 avec la signalisation HDR sélectionnée/demandée et l’autorisation HPLL2x. Le décodeur PC lit N2, N3 et N4. Les cœurs et l’indication de qualité de phase restent locaux : photographier le bilan si ces symboles sont nécessaires.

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

## Procédure d’analyse après lecture du QR `N4` (et N2/N3 historiques)

![Exemple simulé du QR N3 sur l’OSD](images/NeoOSSC-N3-QR-example.png)

Cet exemple simulé de diagnostic illustre la présentation du QR. Les firmwares récents produisent N4 et le script accepte aussi les anciens N3. Le téléphone doit capturer tout le carré blanc et sa bordure.

Pour relire directement cette capture, lancer la commande suivante.

```sh
python3 tools/analyze_sync_qr.py --image docs/images/NeoOSSC-N3-QR-example.png --json
```

1. Scanner le QR et conserver le texte intégral `N4-...`. Sur PC, lancer
   `python3 tools/analyze_sync_qr.py 'N4-...' --json --save essai-01.json`.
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
   matrice sélectionnée et effective, HDR sélectionné/demandé, Full TX setup et répétition de pixels. Lire aussi `input_settings.tvp_hpll2x`.
   Un Line3x de 720 lignes actives n’est pas nécessairement un timing 720p
   HDMI standard. Pour une source SDR, HLG/PQ ne sont que des indicateurs ; Off (SDR) est la référence sans signalisation HDR.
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

Pour la Philips 50PUS8545/12, un testeur a confirmé la stabilité du stock
1.22 en HDMI RGB, Generic 4:3 Line3x, HDR flag On (HLG), Full TX setup On
et TVP HPLL2x On. Ce résultat ne prouve pas encore la stabilité de NeoOSSC.
Dans n4hdr3, commencer par reproduire séparément ces réglages, tester aussi
Off (SDR) et YCbCr444 / matrix Auto, puis noter
le mode HDMI Ultra HD de la TV. Le manuel Philips donne
**Réglages → Paramètres généraux → HDMI Ultra HD → port HDMI → Standard/Optimal**
avec la source HDMI sélectionnée. Ce point ne change pas automatiquement dans
le firmware. [Manuel Philips officiel](https://www.documents.philips.com/assets/20230306/292728eadd9d428dabe7afbd00f9686c.pdf#page=56).

### Champs du rapport `N4` (champs N3 communs)

| Groupe JSON | Mesures et réglages |
|---|---|
| `sample`, `stable_reference` | Entrée AV1/AV2/AV3, verrouillage Wide, lignes, durée de champ et largeur HSYNC en cycles de 27 MHz, total horizontal configuré et tolérance. |
| `health` | Durée du test, échantillons valides, pertes de synchro, min/max de période et drapeaux d’interruption/récupération. Les compteurs de 10 bits saturent à 1023. |
| `input_settings` | Phase, seuils et filtres de synchro, coast, filtre vidéo, méthode Wide, cadence et niveau de traitement, cadrage et recadrage Neo Geo, modes 2×/3×, autorisation TVP HPLL2x et dimensions actives d’entrée. |
| `output` | Dimensions actives, totaux, porches, impulsions H/V, pixel clock arrondi au kHz, VIC, RGB/YCbCr/DVI, matrice demandée/effective, HDR sélectionné/demandé, Full TX setup, audio, aspect, ITC, répétition et état d’acquisition au moment du QR. |
| `sink_edid` | Validité de la base et du CTA, fabricant, produit et numéro de série EDID, mode préféré, extensions, YCbCr444/422 annoncés dans le CTA, capacités audio, PQ, HLG et BT.2020 RGB. Zéro si l’EDID est indisponible. |
| `firmware` | Version majeure/mineure et empreinte CRC-16 du suffixe ; le CRC-16 final protège le rapport saisi sur LCD. |

Le premier décrochage après établissement de la référence reste enregistré. Les statistiques continuent ensuite sur la même entrée. Si la source change, le bilan signale une capture incomplète. Les compteurs de relevés et de pertes plafonnent chacun à 1 023. Le décodeur affiche alors `1023+` et indique cette limite dans le JSON.

Le firmware lit les réglages et l’EDID **à l’ouverture du QR**. Un débranchement détecté pendant la lecture invalide le relevé EDID. Une base valide sans extension CTA lisible ne suffit pas pour conclure que la TV refuse le YCbCr ou le HDR. Le contrôleur vérifie au maximum quatre extensions et arrête la lecture si le bus ne répond plus. Les réglages peuvent donc décrire un autre instant que celui de l’écran noir. Le code est un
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

## Format `N3` depuis le firmware `n4syncv`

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

## Format actuel `N4` (depuis n4hdr1, utilisé dans n4hdr3)

Le QR reste unique, de version 5-M, avec **122 caractères au total** (préfixe
`N4-` + 119 caractères Base32). Les anciens N2 et N3 restent décodables.
N4 remplace les quatre anciens bits de bourrage par EOTF sélectionné (2 bits,
0 = Off, 2 = PQ, 3 = HLG), requête HLG du TX (1 bit) et autorisation TVP
HPLL2x (1 bit). Ces quatre bits précèdent le CRC-16, qui protège dorénavant
les 579 bits de données. Le bit historique PQ indique la dernière requête
PQ du TX, non une mesure sur le câble. `hdr_selected` et `hdr_requested`
permettent de distinguer la sélection de l'état demandé au transmetteur
(par exemple DVI). `tvp_hpll2x` représente l'autorisation, pas la preuve que
la fréquence interne a effectivement doublé. Le bit `full_tx_setup` reste
inchangé. Aucun de ces champs n'atteste l'acceptation HDR par la TV.

L’encodeur est dérivé de Nayuki QR Code generator v1.8.0 sous licence MIT. NeoOSSC applique les huit masques sur des groupes de bits et interrompt l’évaluation d’un masque dès que son score ne peut plus battre le meilleur. Le test différentiel vérifie l’égalité de chaque module avec la version antérieure. [Sources C du générateur](https://github.com/nayuki/QR-Code-generator/tree/v1.8.0/c)

## Rejouer le test du QR

Avec Python 3, Unicorn, Pillow, la bibliothèque système ZBar, Verilator,
Make et un compilateur C++, lancer depuis la racine du dépôt

```sh
python3 tests/neo_tune/signal_check.py chemin/firmware.bin /tmp/neoossc-signal
python3 tests/ossc122/test_sync_qr.py
python3 tests/sync_transition/run_tests.py
python3 tests/hdmi_edid/run_tests.py
python3 tests/ossc122/test_qr_encoder.py
python3 tests/ossc122/run_diagnostic_qr.py chemin/firmware.bin /tmp/neoossc-qr
```

Le banc vérifie les trois durées et la relance. Le test photo nécessite Pillow et zxing-cpp. Les tests C couvrent les transitions de synchro, la reprise après une erreur de génération et le pilote DDC du transmetteur IT6613 avec des registres simulés. Le test différentiel utilise la révision Git locale `0638676af3a3a90c0378d434bdc80703977434d6` comme référence. Il compare 1 440 configurations et 1 024 rapports N3.

La dernière commande démarre le contrôleur du BIN et simule la télécommande. Le banc couvre une entrée stable, une absence de signal, une perte, une reprise, une annulation et un écran fictif avec EDID. Pour chaque capture terminée, ZBar relit le QR du rendu Verilator et le banc compare son texte aux cinq pages LCD. Pour `n4syncz`, il contrôle aussi dix formats de sortie et compte les écritures vers la mémoire des caractères. Les images et les rapports JSON restent dans le dossier de sortie.

Les durées internes du simulateur servent uniquement à comparer les versions sur le même banc. Le démarrage à froid, la réception analogique, les coupures HDMI, la conservation des profils et le retour au firmware officiel restent à qualifier sur carte.
