# OSSC Neo Geo CRT — 0.1.0, lot 001

> Reprise au lot 002 : voir [PORTAGE_VIDEOREF.md](PORTAGE_VIDEOREF.md). Le banc RTL
> du post-traitement externe est maintenant exécuté ; la compilation Quartus
> et les essais matériels restent à faire. Ce document décrit le lot initial.

## Résultat

Première base de développement pour OSSC classique, cible matérielle 1.8,
avec un menu **Neo Geo CRT** et trois actions de rendu. Ce lot configure les
moteurs de scanlines et de masques déjà présents dans l'OSSC. Il ne contient
aucun bloc récupéré du firmware Videoref et ne constitue pas un portage
fonctionnel de celui-ci. Les réglages proposés sont des points de départ
artistiques ; ils ne sont pas issus de mesures d'un tube d'arcade.

Base : https://github.com/marqs85/ossc, branche `v1-series`, commit
`8dc29d36bab4878a721fb505837e81309a40a1d1`, version déclarée 1.22.
Le projet Quartus cible `EP4CE15E22C8` dans `ossc.qsf`.
Tous les sous-modules ont été récupérés à leurs commits figés, y compris
Ibex et riscv-dbg ; voir `SOURCE_MANIFEST.json`.

## Utilisation prévue après compilation et validation matérielle

1. Partir d'un profil OSSC qui affiche correctement la Neo Geo. Sauvegarder
   ce profil avant de changer les effets.
2. Ouvrir **Neo Geo CRT** dans le menu principal.
3. Valider une action avec OK. La sélection est immédiatement appliquée à la
   configuration cible ; la boucle de contrôle existante détecte les changements.
4. Ajuster éventuellement les options Scanlines et Post-proc. existantes.
5. Sauvegarder avec le mécanisme normal des profils OSSC.

| Action | Scanlines | Hybride | Masque RGB |
|---|---|---|---|
| Clean pixels | Désactivées | 0 | Désactivé |
| Arcade lines | Auto, horizontales, intensité nominale 50 % | 50 % | Désactivé |
| RGB grille | Auto, horizontales, intensité nominale 37,5 % | 50 % | A-Grille existant, intensité 50 % |

Ces pourcentages sont les réglages nominaux du menu, pas une mesure de
luminosité. Le traitement hybride dépend du contenu. Le masque RGB peut
renforcer certains canaux et les saturer suivant le pixel et sa position.
La luminosité globale et les motifs doivent être évalués sur le téléviseur.
En mode Auto, les scanlines sont coupées en passthrough ; le masque, lui,
reste actif pour RGB grille. Son motif suit les pixels de sortie.

Les trois actions neutralisent l'ancien réglage de reverse LPF, utilisent
la multiplication des scanlines et un alignement stable. Elles préservent
les définitions de scanlines personnalisées, les timings, la phase
d'échantillonnage, la multiplication de lignes, le cadrage, l'audio, les
niveaux du convertisseur analogique et le mode HDMI.
Elles ne détectent pas automatiquement une Neo Geo et ne sélectionnent pas
encore un cadrage 304/320 pixels.

Les valeurs d'effets sont déjà couvertes par les champs de profil existants.
Aucun champ persistant n'est ajouté. Le nom du préréglage n'est pas mémorisé :
on évite ainsi un nom devenu faux après un ajustement manuel.

## Changements de code

- `neogeo_presets.c/.h` : application contrôlée des dix réglages d'effets,
  rejet des paramètres invalides sans écriture.
- `neogeo_menu.c/.h` : trois actions avec les vrais types du menu OSSC.
- `menu.c` : raccordement au menu principal sans décaler les entrées des
  sous-menus utilisés par les raccourcis scanlines et masques.
- `Makefile` : ajout des deux sources C.
- `firmware.h` : suffixe de développement `ng01`, ou `ng01j` en japonais,
  pour distinguer une future compilation de la version amont.

Aucun fichier RTL ni format de profil n'est modifié. Les calculs d'effets
restent ceux de `rtl/scanconverter.v`. La place du code C, la pile et la
fermeture temporelle restent à contrôler lors de la compilation cible.

## Vérifications exécutées

Depuis la racine :

```sh
python3 tests/neogeo_crt/run_tests.py
```

Compilation des deux nouveaux fichiers C et des véritables actions du menu
avec GCC 14.2, les en-têtes réels du projet, `-fshort-enums`, avertissements
traités en erreurs (hors fonctions/variables inutilisées d'en-têtes amont).
Exécution en debug avec AddressSanitizer/UndefinedBehaviorSanitizer puis
en `-Os` :

- 768 applications vérifient les valeurs et chaque octet hors des dix champs
  d'effets autorisés ;
- 768 répétitions vérifient l'idempotence ;
- 2 304 transitions vérifient l'absence d'effets hérités du préréglage précédent ;
- valeurs invalides et pointeur NULL rejetés sans modification ;
- les trois callbacks du menu sont appelés et comparés aux rendus attendus ;
- raccordement du menu, liste des sources de compilation et présence des
  champs dans le registre de sauvegarde contrôlés.

LeakSanitizer est désactivé, car il échoue sous le traçage du conteneur ;
ce module n'alloue pas de mémoire. Les contrôles ASan et UBSan restent actifs.
Le journal se trouve dans `validation/host_tests.log`.

Une tentative distincte d'analyse syntaxique du fichier `menu.c` complet
avec les en-têtes natifs x86-64 rencontre un conflit de typedef `DWORD`
dans les dépendances amont. Elle ne valide donc pas le menu complet sur
la cible RISC-V ; aucun contournement des types amont n'a été ajouté.

## Validation restant à faire

Ni Quartus ni la chaîne RISC-V/Picolibc ne sont installés dans cet environnement.
Il n'y a **aucun nouveau .rbf/.jic/.bin de mise à jour** à charger depuis ce lot.
La compilation complète, l'occupation FPGA/ROM/RAM, les timings, les essais
OSD/LCD, la sauvegarde/relecture réelle de profils et le rendu HDMI n'ont pas
été validés. Le snapshot conserve les données d'initialisation et les polices
amont nécessaires au projet ; ce ne sont pas un firmware de ce lot.

Pour la construction complète, suivre le README amont : génération Platform
Designer/Quartus, chaîne RV32EMC/Picolibc, liaison du contrôleur puis création
de l'image combinée. Utiliser le suffixe `ng01` pour le conteneur de mise à jour.
Les sous-modules sont déjà inclus dans l'archive, même sans métadonnées Git.

## Plan du lot suivant

1. Installer/retrouver la chaîne de construction et compiler la base amont
   puis la variante pour comparer l'occupation et les timings.
2. Simuler le chemin réel scanlines/masques, avec mires synthétiques,
   changements de mode et échantillons aux limites, avant d'ajouter un effet.
3. Tester sur un OSSC 1.8 identifié : image Neo Geo RGB, phase, cadence et
   modes Line2x à Line5x compatibles avec l'écran.
4. Évaluer un profil de faisceau plus progressif, puis un adoucissement
   horizontal léger si le budget FPGA et la mémoire le permettent.
5. Ajouter des réglages de cadrage Neo Geo 304/320 séparés des effets, après
   validation des timings AES/MVS retenus. Ne pas imposer une cadence de 60 Hz.
6. Réutiliser un bloc du projet REA VIDEOREF seulement après identification
   fonctionnelle et preuve d'équivalence. Les effets VIDEOREF ne sont pas encore identifiés.

## Reprise et licence

Le manifeste fige la provenance et les empreintes de fichiers. L'archive
comprend les sources, les sous-modules, les tests et un patch du lot.
Les copyrights et licences amont sont conservés. Les ajouts sont sous
GPL-3.0-or-later. Le dépôt du projet est `https://github.com/nic034/neoossc`.
