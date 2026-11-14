# Lot 006 — validation du faisceau horizontal dans le scanconverter

Le périmètre reste OSSC classique 1.8 : Neo Geo RGBS, scanlines réglables,
masques CRT, cadrage 320/304, petites tables couleur/gamma et faisceau léger.
Courbure, halo étendu, rémanence et rendu 4K60 restent hors du premier lot.

Le lot 005 testait le filtre horizontal dans son bloc mais l'intégration ne
couvrait que les seize couples gamma/niveaux, sans historique FIR. Le banc
`tests/video_rtl/test_video.cpp` vérifie maintenant les 64 réglages du bloc
couleur et du filtre, dans le véritable scanconverter, avec masques et
scanlines, pour les deux méthodes de scanlines et deux géométries de cadrage.

Les données RGB sont conservées dans une file indépendante de huit cycles.
L'oracle de filtre consomme les données retardées avec DE et les coordonnées
publiques de sortie ; il ne lit aucun état interne du filtre RTL. L'historique
est effacé à chaque période invisible et dans les bordures cadrées. L'oracle
applique ensuite les gains du masque et la méthode de scanlines testée.

Résultats locaux :

- 70 401 échantillons du bloc couleur/FIR ;
- 131 072 pixels supplémentaires dans le scanconverter ;
- 3 584 débuts de ligne ou de zone cadrée ;
- 28 672 pixels de bordure ;
- conservation des 8 192 pixels intégrés couleur, 7 424 plateaux et 9 938
  pixels changeants des contrôles précédents ;
- latence RGB externe vers sortie toujours égale à huit cycles dans ce banc.

Deux mutations sont rejetées spécifiquement par le nouveau contrôle FIR :
forcer les bits de filtre à zéro et forcer la visibilité à un, ce qui laisse
l'historique franchir les bordures. Le script réalise ces mutations dans des
copies temporaires. Il exige une erreur FIR, pas simplement un échec de
compilation ou d'un autre contrôle.

```sh
VERILATOR='python3 -m verilator' python3 tests/neogeo_pixel/run_tests.py
VERILATOR='python3 -m verilator' python3 tests/video_rtl/run_tests.py
VERILATOR='python3 -m verilator' python3 tests/video_rtl/check_fir_mutations.py
```

Le banc utilise une source RGB externe, des multiplicateurs LPM modélisés et
un tampon de lignes factice à sortie zéro. Les mots de masque sont fixes :
la RAM de masque et sa latence d'adressage ne sont pas exercées. La géométrie
réduite (32 × 8 pixels actifs, cadrage central 24 × 6) sert à vérifier les
frontières ; elle ne constitue pas une acquisition AES 320/304.

La synthèse et le placement Quartus, le chemin ADC/tampon de lignes, le lien
CPU, la synchro AES analogique et le retour sans JTAG restent à qualifier.
Ces contrôles ne permettent pas encore de publier un binaire flashable.
Aucun algorithme vidéo récupéré du RetroTINK n'a été ajouté par ce lot.
