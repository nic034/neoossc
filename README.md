# NeoOSSC

NeoOSSC réunit un émulateur de l’OSSC Classic, un banc de test et un firmware expérimental pour la Neo Geo AES/MVS en RGBS. Le port firmware repose sur OSSC Classic v1.22.

## Démarrer l’émulateur

1. Téléchargez [NeoOSSC_Windows11.pyw](NeoOSSC_Windows11.pyw) et ouvrez-le avec Python 3.11 ou plus récent et Tkinter. Le moteur rapide utilise CPython x64 sous Windows ou Linux.
2. Pour tester NeoOSSC, téléchargez [NeoOSSC_1.22n1_simulation.bin](firmware/neoossc-v1.22/NeoOSSC_1.22n1_simulation.bin) et sélectionnez-le avec **Choisir la ROM**. Le lanceur sélectionne le moteur rapide. Sans sélection, il télécharge et vérifie le firmware officiel 1.22-aud au premier démarrage.
3. Cliquez sur **OFF** pour allumer la carte simulée. Appuyez sur **M** pour ouvrir le menu. Utilisez les flèches, **Entrée** et **Échap** pour naviguer.

Les boutons **?** expliquent les commandes au survol ou quand ils reçoivent le focus au clavier. La LED verte clignote pendant les échanges. Les indicateurs à droite montrent l’état et l’activité des composants. Le LCD rétroéclairé et l’OSD affichent les messages du firmware.

En mode rapide, les réglages sous l’image permettent de choisir les barres RVB, le damier, le dégradé, la grille ou **Démo CRT**. Cette dernière enchaîne une courte intro et une mire animée. **Aperçu → Brut / Traité** montre les scanlines réglées par le firmware avec le même menu OSD. Le zoom automatique s’adapte à la fenêtre jusqu’à 2×. Les réglages 1× et 1,5× abaissent ce plafond.

| Moteur | Usage | Préparation |
| --- | --- | --- |
| **Rapide · mire logicielle** | Démarrage, menus et réglages du firmware avec une mire redimensionnable jusqu’à 2×. Environ 60 images simulées par seconde mesurées sous Linux. | Le lanceur installe Unicorn. |
| **Précis · co-simulation RTL** | Vérification des cycles de l’Ibex, de la chaîne vidéo et des traces avec le firmware officiel. | Verilator et un compilateur C++ construisent le moteur au premier lancement. Les lancements suivants réutilisent le binaire en cache. |

**Banc de test** exécute la recette du moteur sélectionné avec les images officielles. En ligne de commande, utilisez `python NeoOSSC_Windows11.pyw --test-rapide bin`, `--test-rapide jic` ou `--test` pour le RTL. La validation de l’interface et de la cadence sur Windows 11 natif reste ouverte.

Pour mesurer la marge de calcul du moteur rapide, exécutez `python NeoOSSC_Windows11.pyw --test-rapide bin --duree 15 --sans-limite`. Sous Linux, la médiane de trois essais de 900 images simulées est passée de 152 à 271 images par seconde avec les mêmes journaux LCD, OSD et télécommande. La session interactive conserve sa cadence cible de 60 images simulées par seconde.

## Vérifier un firmware

**Choisir la ROM** contrôle le format de l’image et son intégrité. Le bouton **Vérifier ROM** effectue ensuite, quand l’émulateur est arrêté, un essai du démarrage, du LCD et de la commande Menu en moteur rapide. En ligne de commande, utilisez `python NeoOSSC_Windows11.pyw --verifier-rom fichier.bin`.

Le rapport `diagnostic.json` indique l’étape bloquante, son motif et, lorsqu’il est disponible, le dernier état du LCD. Le conteneur NeoOSSC `NEOSIM1` exige un programme compatible Ibex OSSC 1.22, une empreinte SHA-256 cohérente et un saut de démarrage RISC-V vers une adresse du programme. Une erreur d’exécution indique l’adresse de l’instruction en cause lorsqu’elle est fournie par le moteur. La vérification couvre le simulateur et les cinq premières secondes simulées.

## Bancs de performance et de recherche de bugs

Depuis un clone du dépôt, utilisez les commandes suivantes. Indiquez `--assets` avec le dossier des BIN et JIC 1.22-aud pour utiliser les fichiers officiels déjà téléchargés.

```sh
python tools/neoossc_qa.py performance --output validation-local/performance
python tools/neoossc_qa.py bugs --output validation-local/bugs
```

- **Performance** mesure le moteur sans limite de cadence sur le firmware officiel et le custom, avec et sans la Démo CRT. Le rapport JSON contient le débit médian, le 95e percentile du temps entre deux images simulées et les empreintes des binaires et des journaux. `--launcher` permet d’appliquer le même banc à une version précédente du lanceur sur la même machine.
- **Recherche de bugs** compare les journaux des BIN et JIC officiels, rejette des images altérées, parcourt les menus du firmware custom jusqu’à « RGB grille », puis vérifie l’OSD, la Démo CRT et les diagnostics d’un mauvais vecteur ou d’une instruction invalide. Les tests unitaires et le banc CPU complètent la recette.

Sur Linux, quatre essais alternés de 540 images avec la Démo CRT ont ramené
le 95e percentile du temps entre images de 6,95 ms à 5,28 ms. La composition
de l’OSD est passée de 3,96 ms à 0,49 ms par image dans le test isolé, avec
512 images comparées à l’identique. [Résultats du banc et du test RTL custom](validation/v122/neoossc_qa.json).

## Firmware NeoOSSC 1.22n1

Le firmware ajoute un accueil Neo Geo pour gérer les entrées AV1 Péritel et AV3 RGBS, le cadrage 320/304 px, les multiplicateurs 2× à 6×, les scanlines et les masques CRT, le gamma et les niveaux, la synchro et les profils. Il intègre les préréglages **Clean pixels**, **Arcade lines** et **RGB grille**. [Détail des fonctions et du banc](firmware/neoossc-v1.22/README.md).

Le programme a démarré en mode rapide sous Linux à environ 60 images simulées par seconde. Le banc dédié a également validé le menu, l’AV1 à 264 lignes et l’écriture du masque « RGB grille » dans la co-simulation RTL. Le BIN livré contient le programme RISC-V et est **réservé à la simulation**.

![Accueil Neo Geo du firmware simulé sur la mire RGBS](docs/NeoOSSC_Menu_NeoGeo.png)

La mise à jour du Bitfunx PCB 1.8 livré en 1.12 demeure **non qualifiée**. [Compatibilité depuis 1.12](docs/OSSC18_FW112_COMPATIBILITY.md).

## Documentation

- [Firmwares officiels et BIN de simulation](firmware/README.md)
- [Banc RTL et comparaison sur carte](docs/OSSC122_COSIM_BOARD.md)
- [Feuille de route 1.22](docs/ROADMAP_BANC_OSSC_18_FW122.md) et [validation du Bitfunx 1.8](docs/BITFUNX_18_FW112_VALIDATION.md)
- [Analyse et portage des effets CRT](PORTAGE_VIDEOREF.md)
- [Licence](LICENSE) et [crédits](CREDITS)

Le lanceur contient ses sources et licences. Pour les extraire, utilisez `python NeoOSSC_Windows11.pyw --extract-sources neoossc-sources`.
