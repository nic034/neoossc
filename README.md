> **Correction prioritaire du 15 novembre 2026 :** les sources officielles 1.12 utilisent RISC-V/PULPino. L'identification Nios II antérieure était erronée (ancien `system.h`). Le banc Nios II synthétique ne démarre pas cette version. Voir [les preuves et le plan corrigé](docs/OSSC112_CPU_ARCHITECTURE_CORRECTION.md).

État courant du banc : [Bitfunx OSSC 1.8 / firmware 1.12 — validations et blocages](docs/BITFUNX_18_FW112_VALIDATION.md).

Dernière vérification : [banc v10, contrôles exécutés et limites](docs/BANC_V10_VALIDATION.md).

# NeoOSSC

Firmware expérimental pour **OSSC classique 1.8**, orienté Neo Geo et effets CRT.

Basé sur [Open Source Scan Converter](https://github.com/marqs85/ossc), branche
`v1-series`, commit `8dc29d36bab4878a721fb505837e81309a40a1d1` (version 1.22).
La documentation de construction amont est conservée dans
[README_OSSC_UPSTREAM.md](README_OSSC_UPSTREAM.md).

## Règle prioritaire : mise à niveau depuis le firmware 1.12

Le matériel de Nicolas est un **OSSC classique 1.8 livré en firmware 1.12**.
Toute livraison doit être qualifiée depuis cette configuration, avec une
procédure de récupération documentée sans imposer de JTAG. La base actuelle
1.22 reste expérimentale : sa compatibilité de migration n'est pas démontrée.
Voir [la règle du projet](AGENTS.md) et [les critères de compatibilité](docs/OSSC18_FW112_COMPATIBILITY.md).
**Ne pas flasher une image NeoOSSC avant cette qualification.**

## Feuille de route de l'émulateur OSSC 1.8

Le [plan détaillé des travaux restants](docs/ROADMAP_BANC_OSSC_18_FW112.md)
décrit le **banc v8.1 consolidé dans GitHub** et ses validations restantes,
priorise le **démarrage du vrai Nios II 1.12**, la co-simulation FPGA/ADC/HDMI,
le banc Windows graphique et les validations matérielles bloquantes.
**Portage VIDEOREF suspendu** pendant le développement du banc.

## Checkpoint de recherche REA VIDEOREF — lot 010

Le [checkpoint lot 010](research/videoref/checkpoint-lot010/DEPOT.md) conserve les
sources, tests, rapports et résultats de rapprochement LUT A5/A7 : 11 couples
structurels un-à-un et deux groupes ambigus. Le [plan du lot](research/videoref/checkpoint-lot010/PLAN.md)
précise les travaux restants ; l'archive complète est référencée avec son empreinte.
Cet import de recherche ne modifie pas le firmware NeoOSSC ni la priorité du banc.

## Stage 6 / VIDEOREF A06 — import et banc OSSC virtuel

Le [stage 6 VIDEOREF A06](docs/STAGE6_VIDEOREF_A06_IMPORT.md) reprend les preuves
A03–A06 (modèles et tests Python/C), le patch cumulatif pour la source
**officielle 1.12**, et les journaux de validation. Ce patch **ne doit pas être
appliqué** directement à la racine 1.22 du dépôt. Le firmware n'est pas
qualifié pour le flashage. L'archive exacte du stage est conservée dans
[`research/fw112/stage6`](research/fw112/stage6/).

Un [banc graphique OSSC virtuel](docs/OSSC_VIRTUAL_BENCH.md) est également
préparé, avec un [prototype Python autonome](tools/neoossc_virtual_bench.pyw)
(façade 16×2, scénario RGBS, rendu RGB/CRT et diagnostics). C'est un **modèle
fonctionnel hôte**, pas une exécution du firmware officiel 1.12 (Nios II)
ni du RTL FPGA réel.

Le **[banc Nios II v8.1](docs/OSSC_NIOSII_RTL_V8.md)** est intégré dans [tools/neoossc_nios2_bench.pyw](tools/neoossc_nios2_bench.pyw), avec débogueur, comparaison A/B, LCD/OSD et périphériques Avalon/I²C modélisés. Les programmes invités restent synthétiques : **le firmware officiel 1.12 ne démarre pas encore**. Le [frontend RTL officiel](docs/RTL_FRONTEND_V81.md) est exécuté sous Verilator sur trois scénarios Neo Geo, avec 645 120 échantillons RGB comparés. Le scanconverter, les mémoires de ligne, l'oracle de synchronisation et le HDMI complet restent à intégrer/qualifier. Voir [l'état de publication et les tests](docs/BANC_V81_PUBLICATION.md).

## État actuel — lot 006 de validation, sources ng03

Accueil organisé par fonction, cadrage 320/304, trois masques CRT légers,
courbes gamma interpolées, niveaux numériques et adoucissement horizontal.
Les sept étapes C/RTL passent localement ; des aperçus de blocs et des tables
de menus sont disponibles. La synchro AES composite non standard, le boot CPU,
les timings Quartus et la récupération sans JTAG ne sont pas encore qualifiés.
**Aucun binaire flashable de cette variante n'est publié.**

Voir [le nouvel accueil et les traitements couleur](docs/NEOGEO_COLOR_UI.md).
Le [lot 006](docs/NEOGEO_INTEGRATED_FIR.md) étend le banc intégré aux 64
réglages couleur/FIR, avec 131 072 pixels, frontières de lignes et cadrage.
Deux défauts de câblage introduits dans des copies temporaires sont détectés.

## Préréglages initiaux — lot 002 (base firmware 0.1.0)

Le menu **Neo Geo CRT** propose trois rendus :

| Action | Traitement |
|---|---|
| Clean pixels | Scanlines et masque désactivés |
| Arcade lines | Scanlines horizontales hybrides |
| RGB grille | Scanlines hybrides et masque RGB A-Grille |

Les effets utilisent le moteur OSSC existant. Les réglages d'entrée, les
timings, le cadrage, le multiplicateur de lignes, l'audio et le mode HDMI sont
préservés. Les valeurs se sauvegardent avec les profils OSSC ordinaires.

**Sources et tests C disponibles. Aucun firmware de cette variante n'a encore
été compilé ou validé sur matériel.** Aucun effet récupéré du Videoref 4K
n'est intégré. Ces préréglages ne sont pas une émulation CRT calibrée et ne
détectent pas automatiquement la Neo Geo.

Le [lot 002](PORTAGE_VIDEOREF.md) ajoute un banc de simulation du véritable
scanconverter (4 352 plateaux et 9 938 pixels actifs vérifiés), corrige une
déclaration RTL et transcrit deux tables LUT Videoref en C/SystemVerilog de
recherche. Leur rôle vidéo reste inconnu : elles ne sont pas intégrées au FPGA.

L’[analyse préalable A01](research/videoref/analysis/ANALYSE_AVANT_PORTAGE.md)
recoupe maintenant les modes, sélecteurs et voisins des fragments : retour
de registre côté CE, mode additionneur côté Pro. Leur fonction vidéo et leur
équivalence en sortie restent à établir avant intégration.

Le [périmètre vidéo Neo Geo](docs/NEOGEO_VIDEO_SCOPE.md) fixe les cinq axes
retenus : scanlines, masques CRT, cadrage 320/304, LUT couleur/gamma et faisceau
léger. L’analyse a aussi corrigé les lectures hors limites des colonnes
personnalisées ; le banc couvre désormais toute la plage hybride 0–28.

Le périmètre est limité à **Neo Geo RGBS → effets légers → HDMI OSSC**.
L’[audit mémoire A02](docs/VIDEOREF_MEMORY_AUDIT_A02.md) recoupe 994 blocs M10K
et isole 42 candidats par géométrie, sans leur attribuer de rôle vidéo. Les
fonctions exclusivement 4K et les autres chemins d’entrée sont hors périmètre.

## Récupération

Le [lot 005 — couleur et nouvel accueil](docs/NEOGEO_COLOR_UI.md) raccorde
au FPGA les petites tables gamma, trois dosages d'adoucissement horizontal et
les niveaux numériques. L'accueil est organisé par rendu ; l'ancienne
arborescence reste sous Advanced. Le suffixe de développement devient `ng03`.
Les sept étapes de bugs et les aperçus de blocs ne remplacent pas le lien CPU,
le placement/timing Quartus et les essais de récupération sur OSSC 1.8.

La [série officielle demandée](http://www.infocult.com/m/ossc/fw/v1-series/)
est confirmée pour PCB 1.8. Son image 1.12 est une référence de conteneur ;
notre base source épinglée reste le développement 1.22 de la branche v1-series.

Le [lot 004 — cadrage et masques](docs/NEOGEO_FRAMING_MASKS.md) rétablit le
cadrage 320/304 dans un menu dédié et ajoute trois masques CRT légers. Deux
bancs sont disponibles : recherche de bugs (six étapes C/RTL) et aperçu des
couleurs des masques par le RTL réel. Le suffixe de développement devient
`ng02`, toujours sans binaire flashable qualifié.

Le [lot 003 de qualification OSSC 1.8](docs/OSSC18_VALIDATION.md) ajoute un
banc automatique C/RTL, l'acquisition numérique AES NTSC/PAL et un contrôle
en lecture seule des images de mise à jour. Il documente les obstacles au
retour sans JTAG : aucun binaire flashable n'est encore qualifié.

```sh
VERILATOR='python3 -m verilator' python3 tools/run_bug_bench.py
```

Les tests UBSan sont désormais bloquants. Un décalage signé indéfini lors du
remplissage de la huitième colonne est corrigé par une conversion non signée.
Les détails de la reprise des modifications locales perdues et les fonctions
à réimplémenter sont consignés dans le document du lot 003.

Les dépendances FPGA sont des sous-modules figés. Pour les récupérer aussi
en HTTPS lorsque leurs références amont utilisent SSH :

```sh
git -c url.https://github.com/.insteadOf=git@github.com: clone --recurse-submodules https://github.com/nic034/neoossc.git
cd neoossc
```

## Tests C sur ordinateur

Python 3 et GCC avec AddressSanitizer/UndefinedBehaviorSanitizer suffisent :

```sh
python3 tests/neogeo_crt/run_tests.py
```

Les tests compilent le code C réel des préréglages et les callbacks du menu,
contrôlent la préservation des autres réglages, les transitions, l'idempotence
et le rejet des paramètres invalides. Ce ne sont pas des tests du FPGA ni du HDMI.

## Compilation et suite

La construction complète nécessite Quartus avec Cyclone IV et une chaîne
RISC-V RV32EMC/Picolibc. Elle reste à exécuter pour cette variante, avec
contrôle de l'occupation mémoire et des timings. Ne pas charger les sources
ou les données d'initialisation comme s'il s'agissait d'un firmware compilé.

Voir [NEOGEO_CRT.md](NEOGEO_CRT.md) pour le fonctionnement, les limites et
le plan de reprise, [SOURCE_MANIFEST.json](SOURCE_MANIFEST.json) pour la
provenance, et [validation/host_tests.log](validation/host_tests.log) pour les tests.

La simulation du post-traitement RGB externe est disponible ; la capture, le
tampon de lignes et le HDMI restent hors de ce banc. Voir [PORTAGE_VIDEOREF.md](PORTAGE_VIDEOREF.md)
pour la reprise, les preuves et les étapes vers un bloc vidéo VIDEOREF qualifié.

## Licence et attribution

Projet dérivé d'OSSC, créé par Markus Hiienkari et ses contributeurs.
Les copyrights et licences amont sont conservés. Les ajouts NeoOSSC sont
sous GPL-3.0-or-later ; voir [LICENSE](LICENSE). Les sous-modules conservent
leurs licences respectives.




