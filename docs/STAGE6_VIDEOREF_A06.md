# Lot 6 — composition des LUT et banc REA intégré

Les modes combinatoires D_E/C_E et leurs multiplexeurs sont désormais
modélisés en Python et C, sous l'hypothèse de lecture des schémas. Le modèle
propage les inconnues et conserve explicitement le désaccord entre le schéma
et nextpnr sur le sélecteur de registre FFT0. Voir
`main-overlay/research/videoref/a06/README.md` pour le périmètre de preuve exact.

Le nouveau lanceur `tools/run_videoref_rea_bench.py` rejoue A03–A06 depuis l'archive
complète du checkpoint. Huit étapes et vingt tests passent. La composition
est intégrée au banc REA ; aucun nouvel effet VIDEOREF n'est raccordé au FPGA,
car le rôle vidéo et l'équivalence matérielle restent non établis.

Le patch firmware reste celui du lot 3. Aucun commit ni push. Aucun binaire
flashable. Les sources, patch cumulatif et preuves des étapes précédentes
sont conservés ci-dessous.

---

# Lot 5 — codec MLAB Python/C ajouté au banc REA

Le codec inverse de représentation des masques MLAB du writer nextpnr a été
porté en Python et C, et intégré à l'analyse des résultats A04. Quatre tests
passent, dont les 64 bits de base et 4096 masques pseudo-aléatoires confrontés
à la fonction C++ originale compilée depuis le checkpoint.

La cellule réelle utilise un mode D_E/C_E hors du cas LUT5 simple validé.
Le masque normalisé n'est donc pas présenté comme un effet vidéo récupéré.
Voir `main-overlay/research/videoref/a05/README.md`. Aucun nouvel algorithme VIDEOREF
n'est raccordé au FPGA OSSC dans ce lot. Le firmware et son patch cumulatif
restent ceux du lot 3 ; les derniers résultats de tests précédents sont
conservés et distingués des nouveaux tests A05. Aucun commit ni push.

---

# Lot 4 — ajout du décodeur VIDEOREF A04 au banc REA

Le registre pilotant les mémoires candidates est maintenant décodé avec les
sélections PKREG corrigées suivant le miroir indiqué par nextpnr. Une septième
mémoire a été identifiée au-delà du filtre A02 ; les sept partagent le même
adressage B et le même net source aux 14 broches CLKIN.

A04 relit 61 champs dans 139 bits CRAM, recoupe 27 champs CSV et 12 champs BT.
Les six tests passent. La documentation, le décodeur et les résultats sont
dans `main-overlay/research/videoref/a04/`. Ils s'intègrent au banc REA ; aucun
nouvel algorithme vidéo Videoref n'est encore ajouté au FPGA OSSC, faute de
fonction complète et de rôle vidéo établis.

Le code firmware et le patch cumulatif sont identiques au lot 3, dont les
sources, mesures et derniers résultats de tests sont conservés ci-dessous.
Aucun commit ni push. Aucun binaire flashable.

---

# NeoOSSC 1.12 — lot 3 et analyse VIDEOREF A03

Lot local pour revue par Nicolas. Aucun commit, aucun push, aucun firmware
flashable. Le patch est cumulatif et remplace les lots 1/2 : l'appliquer sur
une source officielle 1.12 intacte, pas sur la source 1.22 ni par-dessus un lot
antérieur. Référence : marqs85/ossc v1.12,
`429b0f720178f98e96b7ab63ff79934ed6026536`.

## Application et contrôles

Conserver une source officielle intacte pour référence et une seconde copie
pour le patch. Dans la seconde copie :

```sh
git apply --check /chemin/fw112-backport-cumulative.patch
git apply /chemin/fw112-backport-cumulative.patch
```

Intégrer `main-overlay` dans le dépôt neoossc après revue ; fusionner AGENTS.md
avec toute modification personnelle. Les dépendances de tests existantes
`tests/video_rtl/lpm_mult_model.sv` et `tests/neogeo_pixel/{oracle.h,test_pixel.cpp}`
sont réutilisées. Depuis la racine du dépôt :

```sh
python3 tests/fw112_port/run_bug_tests.py --baseline /source-officielle-1.12 --candidate /source-1.12-modifiee
python3 tests/fw112_port/run_host_tests.py --candidate /source-1.12-modifiee
VERILATOR='python3 -m verilator' python3 tests/fw112_port/run_pixel_tests.py --candidate /source-1.12-modifiee
VERILATOR='python3 -m verilator' python3 tests/fw112_port/run_tests.py --baseline /source-officielle-1.12 --candidate /source-1.12-modifiee
python3 tests/fw112_port/measure_pixel.py --baseline /chemin/bench-baseline --candidate /source-1.12-modifiee --output /chemin/mesures
```

Les scripts s'appuient sur GCC/sanitizers, Verilator et yowasp-yosys (mesures
seulement). ASAN leak detection est désactivée pour cet environnement.
L'optimisation est une baisse de cellules génériques Yosys ; le gain en
ressources/timing sur Cyclone IV reste à mesurer sous Quartus.

La page couleur/FIR est de session : non sauvegardée, conservée au chargement
d'un profil et effaçable via Reset effects. Trois défauts hérités de 1.12 sont
corrigés ; voir `docs/FW112_STAGE3_BUGS_OPTIMIZATION.md` dans main-overlay.

## Reverse engineering Videoref

A03 analyse les 42 mémoires candidates et leur commande d'écriture. Quatre
tests recoupent 5240 enregistrements aux exports bruts. Le checkpoint REA
lot008 complet est nécessaire pour les rejouer ; il n'est pas dupliqué ici.
Voir `research/videoref/a03/README.md` et `topology.json` dans main-overlay.

Aucune fonction vidéo VIDEOREF n'est encore suffisamment établie pour intégration.
La commande commune à six banques Pro constitue la prochaine frontière
précise à reconstruire. Les traitements RGB/CRT actuels sont des ajouts
originaux NeoOSSC. Le manifeste maintient explicitement ces distinctions.

Le lien cible complet, le démarrage FPGA/CPU, les ressources/timings Quartus,
l'acquisition AES et la récupération sans JTAG restent à qualifier. Les
simulations utilisent des types hôte et un tampon de lignes factice : ne pas
interpréter leur réussite comme une autorisation de flashage.
