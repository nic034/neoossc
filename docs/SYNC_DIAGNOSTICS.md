# Diagnostics de synchronisation NeoOSSC

1. Sur la télécommande, ouvrir **Menu**, choisir **Diagnostics** et appuyer sur **OK**.
2. Pendant les cinq secondes affichées, refaire la manipulation qui provoque
   le problème. Si le défaut est permanent, laisser simplement la capture se terminer.
3. Scanner ou photographier le QR qui s’affiche automatiquement et le partager
   avec le nom de la console ou de la carte. Si l’écran reste noir, recopier les
   deux fragments affichés sur le LCD, du préfixe `N2-` jusqu’au dernier caractère
   avant **BACK**.

**Back** ou **Menu** arrête le diagnostic ou ferme le QR. Un nouvel **OK**
sur **Diagnostics** lance une nouvelle capture.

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
python tools/analyze_sync_qr.py --image firmware/neoossc-v1.22/candidates/1.22n3aesw/osd-example.png --source "Simulation AES" --save essai-01.json
```

Pour suivre les essais, joindre le fichier JSON au relevé de test avec la
version exacte du firmware, le câblage et la manipulation effectuée.
`--source` est une indication fournie par l’utilisateur. Le QR ne permet pas
d’identifier automatiquement la console ou son oscillateur. `--save` refuse
d’écraser un fichier existant. `--json` envoie le rapport sur la sortie
standard. Les deux options fonctionnent aussi avec le texte du LCD.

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
   (0 pour AV1 et 2 pour AV3). Les bits 2 à 6 indiquent, dans cet ordre,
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

Les codes QR sont générés avec Nayuki QR Code generator v1.8.0, sous licence
MIT. [Sources C du générateur](https://github.com/nayuki/QR-Code-generator/tree/v1.8.0/c)

## Rejouer le test du QR

Avec Python 3, Unicorn, Pillow, la bibliothèque système ZBar, Verilator,
Make et un compilateur C++, lancer depuis la racine du dépôt

```sh
python3 tests/ossc122/test_sync_qr.py
python3 tests/sync_transition/run_tests.py
python3 tests/ossc122/run_diagnostic_qr.py chemin/firmware.bin /tmp/neoossc-qr
```

Le premier test vérifie les valeurs de référence et le calcul des fréquences.
Son test photo nécessite Pillow et zxing-cpp. Le deuxième teste le contrôleur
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
