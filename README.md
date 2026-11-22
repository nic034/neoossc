# NeoOSSC

NeoOSSC développe un firmware expérimental pour **OSSC Classic PCB 1.8**,
avec une cible **Neo Geo AES/MVS RGBS**, réglages CRT, masques et cadrage.
Le banc vise le **firmware officiel OSSC Classic 1.22-aud** sur PCB 1.8.
Le statut du firmware 1.12 livré avec le Bitfunx figure dans la feuille de route historique.

> **Statut de sécurité : `NOT_QUALIFIED` — `flash_permission=false`.**
> Ne pas flasher une image NeoOSSC sur l'OSSC Bitfunx 1.8. Le banc ne garantit
> l'équivalence matérielle ni la compatibilité des mises à jour sur la carte.

## OSSC 1.22-aud

Le [banc monofichier](tools/neoossc_riscv_bench.pyw) exécute le programme RV32E
extrait des deux images officielles. Ouvrir le fichier `.pyw`, charger le
`.bin` ou le `.jic` 1.22-aud, puis cliquer sur **Power On**.
**M** ouvre le menu invité. Les flèches, **Entrée** et **Échap** pilotent
ce menu. L'interface affiche le LCD et l'OSD écrits par le firmware.

Sous Verilator 5.032, l'Ibex officiel a atteint le premier accès au
contrôleur flash. Les 10 248 octets de RAM initialisés concordent avec
le modèle logiciel. Le banc vidéo du RTL 1.22 passe les sept
déphasages de la suite vidéo jusqu'au bus parallèle avant IT6613.

Le banc commun fait maintenant piloter le RTL vidéo par l'Ibex stock
sous Verilator. Le firmware démarre, sélectionne AV1 et configure le
scanconverter depuis les registres Avalon. Le banc génère une mire
RGBS à huit couleurs et enregistre la réaction à deux phases de VS
et au retrait du signal. Le mode `--live` raccorde le LCD, l'OSD et
la télécommande du firmware. Le [lanceur Windows](tools/neoossc_windows.pyw)
ajoute la sélection du firmware, la commande ON/OFF et l'aperçu vidéo.
Le banc de recette vérifie le parcours firmware et mesure la cadence.
La cadence à 1× et la comparaison sur carte restent à valider.
[Co-simulation, lanceur et banc de recette](docs/OSSC122_COSIM_BOARD.md).

## 21 novembre 2026 — diagnostic des premiers écarts RTL (suite v0.50)

**Tentative d'exécution Verilator effectuée, mais non démarrée.**
L'hôte ne dispose ni de `verilator`, ni d'`iverilog`,
ni du module Python Verilator ; les téléchargements externes
sont bloqués par l'échec DNS. La relance réelle du
[workflow GitHub 44878740634](https://github.com/nic034/neoossc/actions/runs/44878740634)
a échoué avant attribution de runner (`steps=[]`).

**Premiers écarts authentiques RGB/HS/VS/RAM : NON MESURÉS.**
Il serait trompeur de dire qu'ils sont nuls ou de
reprendre des écarts injectés synthétiquement.

Pour le prochain passage Verilator, le banc stock 1.12 contient
désormais un **collecteur borné des premiers événements et écarts
candidats** : `CAP_SAMPLE`, `OUT_ACTIVE`,
`RAM_WRITE_CAP`, transitions HS/VS, sauts x/y et
anomalies de motif RGB. Les sept phases
(`1,50,100,199,200,300,399`) écrivent chacune leur
journal, conservé même en cas d'échec. La porte numérique
refuse un succès si une trace demandée manque ou n'est
pas signée par les messages de sortie du vrai pilote.

**Test natif réellement compilé et exécuté (g++ C++17, -Werror) :
PASS sur des défauts injectés synthétiquement.** Les trois
fichiers compilés correspondent aux blobs Git exacts
du dépôt. Aucun modèle fournisseur Intel, TVP7002
analogique ou IT6613 TMDS n'a été qualifié.

[Rapport et limites](docs/VIDEO_FIRST_RTL_DIFFERENCES_V50.md) ·
[Journal d'exécution authentique de la tentative](validation/video_spatial_v50/ACTUAL_ATTEMPT_AND_NATIVE_TRACE_RUN.txt).

**`NOT_QUALIFIED` ; `FW112_BOOTED=false` ;
`flash_permission=false`.**

## v0.50 — garde du premier front CAP (correctif non encore exécuté)

Revue de code : le stimulus v0.49 acceptait par erreur un premier front
montant CAP retardé après `prime(0)`. Le contrôleur exige maintenant
`capture_rise(0,0)` ; une régression négative vérifie le refus de
`capture_rise(0,1)`. Deux commits de code et une note de feuille de route
sont publiés. **Aucun test natif v0.50 ni simulation RTL Verilator n'a été
exécuté dans ce lot** ; les PASS v0.49 ne valident pas ce correctif.

[Note et feuille de route v0.50](docs/CAPTURE_COLD_START_V50.md).
**NOT_QUALIFIED — FW112_BOOTED=false — flash_permission=false.**

## v0.49 — temps d'établissement des pixels et synchros sur PCLK_CAP

Le test vidéo à deux horloges v0.48 modifiait RGB et les niveaux HS/VS
**au front montant PCLK_CAP**, donc sans setup mesurable.
Le générateur `capture_input_setup.h` initialise le premier pixel
avant le démarrage, puis place **tous les pixels suivants au front
descendant CAP**, soit exactement **200 unités** avant
leur prochain échantillonnage montant. Le premier front
reste explicitement non qualifié ; il est inclus dans
la période d'établissement.

**Exécution native réellement obtenue avec g++ : PASS.**
Sept phases (1, 50, 100, 199, 200, 300, 399),
**6 993 échantillonnages qualifiés** et autant de
préparations aux fronts descendants. Des cas de setup
insuffisant, de pixel hors ordre et de modification à
l'instant du front montant sont rejetés. Les sources
utilisées pour l'exécutable correspondent aux SHA Git
de `main` ; le banc v0.48 a aussi repassé son test.

La porte en huit étapes exige toujours une **véritable
simulation Verilator** pour indiquer
`tvp_cap_input_setup_verified_rtl`. Cette simulation
demeure bloquée par l'absence d'un simulateur sur
l'hôte et de runners attribués sur GitHub.
Les 16 Kio CPU M9K inconnus restent intacts.

[Rapport v0.49](docs/VIDEO_CAPTURE_SETUP_V49.md) ·
[Journal C++ natif](validation/video_spatial_v49/NATIVE_CAPTURE_SETUP_RUN.txt).

**NOT_QUALIFIED — flash_permission=false.**

## v0.48 — vraie largeur d'impulsion pour les deux horloges du banc

Le banc à deux PCLK produisait auparavant une montée suivie d'une
descente **au même instant simulé** (impulsion haute nulle).
Il utilise désormais `dual_clock_waveform.h` : montées et descentes
à des instants séparés ; période CAP 400, durée haute CAP 200,
sortie de phase paramétrable. Le pilote échantillonne toujours les
signaux de capture sur CAP et les signaux vidéo sur OUT, sans toucher
au RTL officiel OSSC 1.12.

**Test natif exécuté sous g++ : PASS** sur sept déphasages ;
1 000 montées et 1 000 descentes dans chacun des domaines par
phase, modes à période OUT 401 et 200, six entrées invalides
refusées. Les deux fichiers testés correspondent exactement
aux Git blobs publiés sur `main`.

Le simulateur Verilator n'a toujours **pas** pu exécuter ce RTL :
installation inaccessible sur cet hôte, CI GitHub sans runner
([issue P0 #2](https://github.com/nic034/neoossc/issues/2)).
Les deux blocs CPU M9K de 8 Kio restent non authentifiés.
**`NOT_QUALIFIED`, `flash_permission=false`.**

[Rapport v0.48](docs/VIDEO_TWO_CLOCK_WAVEFORM_V48.md) ·
[Journal d'essai C++ réel](validation/video_spatial_v48/NATIVE_FINITE_DUTY_WAVEFORM_RUN.txt).

## v0.47 — correction des événements de capture et du timeout des 7 phases

Le pilote à deux horloges relevait précédemment les signaux
`frontend_DE` et `linebuf_write` **au front PCLK_OUT**, alors
qu'ils sont produits sur **PCLK_CAP**. Ce mauvais domaine de mesure
faussait les témoins dès que les deux fréquences différaient.
Le code utilise désormais `capture_domain_witness.h` pour
mesurer **DE TVP et écritures RAM sur CAP uniquement**, et
`it_de` sur OUT uniquement.

**Test C++ réellement exécuté (g++ 14.2.0, données synthétiques) : PASS.**
Sur 1 000 fronts CAP, le frontend génère 200 événements et la
RAM 114 écritures, résultats identiques lorsque la sortie compte
respectivement 1 000, 998 et 2 000 fronts. Un test natif
spécifique est intégré à la CI, avec provenance des fichiers.

Le validateur prévoit désormais **1200 s pour compiler le RTL
et tester les sept déphasages**, séparément des 300 s des autres
étapes. Deux tests de refus contrôlent que ce budget est
respecté et que son expiration ne devient jamais un faux PASS.

**Limites :** le banc RTL OSSC 1.12 n'a **pas pu être
exécuté avec Verilator** ; les runners GitHub restent non
attribués ([issue P0 #2](https://github.com/nic034/neoossc/issues/2)).
Les 16 Kio M9K CPU authentiques manquent toujours.
`NOT_QUALIFIED` ; `flash_permission=false`.

[Rapport v0.47](docs/VIDEO_CLOCK_DOMAIN_WITNESS_V47.md) ·
[preuve C++ native](validation/video_spatial_v47/NATIVE_CAPTURE_DOMAIN_WITNESS_RUN.txt).

## v0.46 — balayage de sept phases et correction bloquante du lanceur

Une erreur préexistante rendait **tous les lancements Verilator
impossibles** dès le contrôle de provenance : deux assertions attendaient
encore le message de CLI v0.44, différent de celui de v0.45.
Ces assertions sont maintenant corrigées.

Le mode stock 1.12 `--linebuf --dual-clock --phase-sweep`
compile le RTL **une seule fois**, puis doit exécuter sept
phases de sortie (1, 50, 100, 199, 200, 300, 399 sur une période
400). Chaque code de retour est obligatoire ; une phase en
échec bloque la huitième étape du contrôle global.

**Test réellement exécuté :** le planificateur C++ commun à
l'exécutable Verilator et au test natif passe sous g++ avec
**7 phases distinctes et 5 configurations dangereuses rejetées**.
Les fichiers compilés ont les mêmes empreintes Git que `main`.
Le test mesure les fronts numériques du *planificateur seul*,
**pas** ceux du véritable RTL OSSC.

Les outils HDL sont absents de l'hôte, le téléchargement de
Verilator n'aboutit pas et les jobs GitHub Actions échouent
avant toute étape. Les 16 Kio M9K CPU restent également
sans oracle indépendant : **NOT_QUALIFIED / flash_permission=false**.

[Rapport v0.46](docs/VIDEO_DUAL_PCLK_STOCK112_V46.md) ·
[preuve C++ réelle](validation/video_spatial_v46/NATIVE_PHASE_SWEEP_RUN.txt).

## v0.45 — vrai banc RTL à deux PCLK séparées (simulation encore bloquée)

Le banc vidéo stock 1.12 possède désormais deux entrées d'horloge
distinctes : **capture TVP/écriture ligne** et **scanconverter/lecture
ligne/sortie vidéo**. Le mode
`tests/video_integrated_rtl/run_tests.py --linebuf --dual-clock`
doit compiler les modules Verilog officiels avec
`SEPARATE_CLOCKS=1` et simuler des fronts de capture/sortie
séparés par **100 unités sur une période de 400**. Les tests
précédents restent inchangés par défaut. Le diagnostic optionnel
`--clock-slip` teste une période de sortie de 401 unités.

**Essai natif réel : PASS** (g++ 14.2.0, mêmes fichiers Git SHA que
le dépôt). Le planificateur génère 1 000 fronts CAP et 1 000 fronts
OUT distincts, puis détecte un glissement de fréquence
(998 fronts OUT et deux coïncidences dans l'essai quantifié).
**Ce PASS est strictement synthétique : aucun Verilator OSSC n'a
été exécuté.** La porte de validation compte désormais
**8 étapes numériques**, dont le mode double horloge obligatoire.

Le job GitHub Actions a été relancé (tentative 2) mais échoue
encore **avant attribution d'un runner** ; ni Verilator ni Icarus
ne sont présents sur l'hôte, et l'installation a échoué.
Le tag officiel OSSC v1.12 a aussi été réaudité :
344 objets Git, aucun `sys_controller.elf` ni
`sys_onchip_memory2_0.hex` compilé — les **16 Kio CPU
0x12000..0x15fff restent sans oracle indépendant**.

[Rapport technique v0.45](docs/VIDEO_DUAL_PCLK_STOCK112_V45.md) ·
[Résultat C++ exécuté](validation/video_spatial_v45/NATIVE_DUAL_PCLK_SCHEDULER_RUN.txt) ·
[Recherche CPU](validation/m9k_v45/official_112_cpu_oracle_source_audit.json).

## v0.44 — trames vidéo définies par la **sortie**, test natif vérifié

Le mode stock 1.12 `--linebuf --spatial` utilisait jusqu'ici
`n/FRAME`, un compteur **d'entrée**, pour nommer des trames
observées **à la sortie** du FPGA. Cela pouvait fabriquer
de fausses erreurs en présence d'un décalage du pipeline.

Le nouvel observateur `output_frame_capture.h` détecte chaque
début de trame complète depuis **`it_de=1, it_x=0, it_y=0`**,
vérifie le parcours des **320×224 coordonnées en ordre strict**,
compte les fronts VSYNC, et exige trois images complètes,
sans pixel actif parasite entre trames. Il réutilise l'oracle
RGB strict sans déduire les trames du compteur d'entrée.

**Test réellement exécuté en C++ natif avec g++ 14.2.0 : PASS
synthétique**, trois trames de sortie, **215 040 pixels**, 130 pixels
initiaux incomplets correctement ignorés. Cinq scénarios négatifs
rejetés, dont pixel perdu et trame manquante. Les sources testées
ont des **SHA de blob Git identiques** aux fichiers de `main`.
Le job Actions autonome `spatial-native` inclut le nouveau test.

**Pas encore de PASS Verilator** : le RTL stock, les horloges
indépendantes, le modèle Intel `altera_mf`, l'ADC, le TMDS et
le démarrage CPU firmware 1.12 ne sont pas qualifiés.
[Rapport v0.44](docs/VIDEO_OUTPUT_FRAME_V44.md) et
[preuve native](validation/video_spatial_v44/NATIVE_OUTPUT_FRAME_CAPTURE_RUN.txt).

## v0.43 — correction de l'oracle spatial, doublons et dérive inter-trames

La vérification v0.42 imposait **un décalage horizontal artificiel**
`32≤dx≤80` issu d'un banc synthétique et acceptait jusqu'à **0,5 %
d'erreurs** sur les pixels intérieurs. Ces critères ne prouvaient
rien sur la phase du vrai RTL stock 1.12. Ils sont corrigés :
décalage `(dx,dy)` calculé à partir des sorties, **zéro erreur**
autorisée parmi les pixels intérieurs, unicité des coordonnées source
et sortie pour chaque trame, comptage des pixels par trame et refus
d'une dérive de phase entre trames.

**Validation réellement exécutée :** test C++ natif recompilé avec
`g++ 14.2.0` et `-Werror` : **PASS sur données synthétiques**,
101 376 coordonnées réversibles, 71 680 pixels par trame,
huit tests négatifs rejetés. Le mode RTL
`--linebuf --spatial` reçoit désormais un tag sur chacune des
trois trames observées. Les GitHub Actions disposent d'un job
`spatial-native` autonome sans dépendance Verilator/PyPI.

**Toujours non prouvé :** passage réel du RTL stock sous Verilator,
modèle de RAM Intel, synchronisation analogique RGBS, TMDS,
démarrage firmware 1.12 et compatibilité du Bitfunx 1.8.
[Rapport v0.43](docs/VIDEO_SPATIAL_ORACLE_V43.md) ·
[preuve native v0.43](validation/video_spatial_v43/NATIVE_STRICT_ORACLE_RUN.txt).

## v0.42 — contrôle spatial RGB, test natif réellement exécuté

Le banc vidéo stock 1.12 prend maintenant en charge
`tests/video_integrated_rtl/run_tests.py --linebuf --spatial`.
Chaque RGB24 d'entrée encode **une coordonnée source unique
(x,y)** sur le raster de 384×264 ; `it_x/it_y` sont capturés au même
cycle que le RGB/DE numérique à la sortie de l'authentique
`scanconverter`. L'oracle de phase exige 99,5 % de
correspondances spatiales sur les pixels intérieurs et refuse
lignes décalées, colonnes répétées, pixels invalides et trame figée.
Le contrôleur global dispose de **7 étapes** et échoue si le nouveau
témoin échoue même lorsque les six précédents réussissent.

**Résultat réellement mesuré :** le vérificateur C++ autonome a été
compilé/exécuté avec `g++ 14.2.0` et tous ses essais
synthétiques ont réussi : 101 376 coordonnées source réversibles,
71 680 positions distinctes sur une trame, décalage
`dx=56, dy=24` retrouvé ; cinq essais négatifs rejetés.
[Journal d'exécution](validation/video_spatial_v42/NATIVE_SYNTHETIC_CHECKER_RUN.txt).

**Limitation essentielle :** ce succès porte sur **l'oracle C++
avec données synthétiques**, et **pas** sur la chaîne OSSC RTL
stock (Verilator/Icarus indisponibles, jobs Actions sans runner).
Aucune qualification Intel `altera_mf`, FPGA/ADC/HDMI ou boot
CPU 1.12 n'est attestée.
[Rapport technique v0.42](docs/VIDEO_RTL_LINEBUF_STOCK112_V42.md).

## v0.41 — témoin RGB variable dans le vrai chemin de mémoire vidéo

Après v0.40, le RTL stock 1.12 dispose d'un **deuxième témoin
linebuffer** : `tests/video_integrated_rtl/test_linebuf_gradient.cpp`.
Il injecte un motif RGB dépendant de `(x,y)`, impose au minimum
**1 024 couleurs distinctes** en sortie et rejette toute couleur
n'appartenant pas aux données injectées. L'objectif est de détecter
les répétitions de pixels, la couleur figée et les erreurs RGB qu'un
essai monochrome constant pouvait laisser passer.

Le mode `--linebuf --gradient` impose le passage dans le
`linebuf_top.v` et le `linebuf.v` officiels ; aucun bypass RGB
n'est accepté. Le contrôleur global requiert désormais **6 contrôles
numériques** et GitHub Actions doit conserver le rapport
`video_chain_v41_ci.json`.

**Limites :** le test ne démontre ni l'alignement spatial pixel par
pixel ni les latences exactes. Aucun résultat de simulation Verilator
n'est disponible : hôte sans outils HDL et jobs GitHub Actions
toujours non exécutés. Aucun firmware CPU supplémentaire authentifié.
[Rapport détaillé du lot v0.41](docs/VIDEO_RTL_LINEBUF_STOCK112_V41.md).

## Lot v0.40 — RTL stock 1.12, vraie jonction de la RAM vidéo

Le banc vidéo contient maintenant un mode expérimental
[`--linebuf`](tests/video_integrated_rtl/run_tests.py) : **le véritable
RTL officiel** `tvp7002_frontend → scanconverter → linebuf_top → linebuf`
est raccordé à un **modèle de mémoire Intel uniquement comportemental
(TEST-ONLY)** ; la sortie est le bus parallèle RGB/HS/VS/DE
avant la puce IT6613. Contrairement au mode v0.38, les données ne
passent plus par `ext_sync_mode` : le bypass est désactivé et le
RGB de secours forcé à zéro.

Le nouveau pilote C++ exige les pixels RGB sortants et **les écritures
réelles du module linebuf_top** après quatre trames de démarrage.
Le contrôle global comporte **5 étapes numériques** et échoue si
le mode RAM échoue, même quand l'ancien mode direct réussit.

**Résultat non confirmé à l'exécution** : pas de Verilator exécutable
dans cette session ; les jobs GitHub Actions échouent encore avant
l'allocation des runners. Aucun succès RTL ou validation matérielle
n'est revendiqué. [Rapport détaillé v0.40](docs/VIDEO_RTL_LINEBUF_STOCK112_V40.md).

## v0.39 — mémoire ligne OSSC 1.12 (banc Icarus non qualifié)

La **source Verilog stock** `reference112/rtl/linebuf.v` est maintenant
figée, SHA de blob Git conforme à `marqs85/ossc@429b0f7` ;
le contrôle de provenance porte sur **8 modules originaux**.
Un banc Icarus utilise le vrai wrapper Intel `linebuf.v` avec un
**modèle RAM comportemental borné de laboratoire** (4096 × 24 bits,
horloges indépendantes, lecture enregistrée) et teste écriture,
latence, `clocken` et `wren`.

Ce banc est inscrit dans GitHub Actions, **sans exécution réussie
confirmée**. La simulation TVP→scanconverter→IT6613 existante
continue de contourner la RAM avec `USE_LINEBUF=0` ; son raccordement
avec `USE_LINEBUF=1` reste non qualifié.
[Rapport v0.39](docs/LINEBUF_STOCK112_V39.md).

## Règle GitHub — publication systématique

Toute évolution du banc doit suivre le cycle **vérification du `main` →
modification avec tests → commit effectif → mise à jour README/feuille de
route → contrôle du HEAD et des jobs**. La règle détaillée et les limites
de validation figurent dans
[`docs/GITHUB_CHECKPOINT_POLICY.md`](docs/GITHUB_CHECKPOINT_POLICY.md).

**Correctif de contrôle v0.38** : le test Icarus `tvp_frontend_rtl_smoke.sv`
compile désormais **`reference112/rtl/tvp7002_frontend.v`** et non
le frontend `rtl/` plus récent ; une régression vérifie ce chemin et ses
ports. Le code est publié, mais **aucun PASS Icarus du vrai RTL n'est
confirmé** tant que les jobs Actions n'ont pas réellement démarré.

## P0 v0.37 — recherche de l'image CPU officielle OSSC 1.12

**Référence indépendante toujours manquante.** Le générateur original
[`tools/bin2hex.c`](tools/bin2hex.c) (Git blob identique à la source OSSC
v1.12) produit un **Intel HEX adressé par mots, dont les octets sont inversés**
par ligne. Le solveur `research/ep4ce15_m9k/independent_elf_oracle.py`
comprend maintenant `--hex` et vérifie au minimum **deux ancrages M9K
physiques** avant d'accepter un candidat. Le C officiel a été compilé
et confronté à un jeu synthétique de **40960 octets / 10240 lignes** :
conversion aller-retour vérifiée, **aucun octet du firmware 1.12 récupéré**.

Le fichier `sys_controller.elf` / `sys_onchip_memory2_0.hex` exact du stock
1.12 n'a pas été trouvé parmi les artefacts GitHub consultés ; `0x12000`
et `0x14000` restent inconnus, et l'exécution authentique reste bloquée à
`PC=0x14966`. [Rapport précis P0 v0.37](docs/P0_M9K_CPU_REFERENCE_V37.md).
**`NOT_QUALIFIED` / `flash_permission=false`.**

## Lot v0.38 — véritable liaison RTL officiel OSSC 1.12

Le nouveau [banc intégré](tests/video_integrated_rtl/run_tests.py)
instancie dans la **même simulation Verilator** le vrai
`tvp7002_frontend` OSSC 1.12, son `scanconverter` et les registres
parallèles de sortie avant IT6613. La chaîne teste l'image numérique
RGB et les signaux HS/VS/DE. Elle réutilise le stub de linebuffer
et `ext_sync_mode=1` : **ce n'est pas l'émulation de l'ADC analogique,
du tampon M9K vidéo, du PLL ou de l'émission HDMI TMDS**.

Les **7 fichiers Verilog stock** dans `reference112/rtl/` ont été
comparés au [commit OSSC officiel `429b0f7`](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536)
avec correspondance **7/7 Git blob SHA**. Les interfaces ne doivent
jamais être confondues avec les modules `rtl/` plus récents de NeoOSSC.

Contrôle des ports : 35/35 TVP7002 et 55/55 scanconverter,
sans entrée absente ni doublon. GitHub Actions n'a **pas encore exécuté**
la simulation (jobs bloqués avant allocation de runner) et aucun
PASS Verilator n'est revendiqué.

Documentation : [VIDEO_RTL_STOCK112_V38.md](docs/VIDEO_RTL_STOCK112_V38.md).

## Lot v0.34–v0.36 — contrôle CPU indépendant et pont vidéo numérique

- **M9K CPU :** recherche source officielle 1.12, outil
  [`independent_elf_oracle.py`](research/ep4ce15_m9k/independent_elf_oracle.py) :
  un ELF32 RISC-V compilé séparément doit correspondre à **deux plages
  physiques M9K connues**, puis passer le contrôle des 64 plans avec
  [`dual_oracle.py`](research/ep4ce15_m9k/dual_oracle.py).
  **Aucun ELF stock 1.12 indépendant exact trouvé** : 16 Kio encore inconnus,
  arrêt guest toujours à `PC=0x14966`.
- **FPGA :** le monofichier contient désormais un témoin numérique des
  registres/timings `scanconverter.v` et du bus Avalon ; les scanlines,
  linebuffers, PLL et masques complexes exigent encore le RTL exécuté.
- **TVP7002 :** entrée parallèle 8-bit RGB/HS/VS/DE raccordée au modèle,
  stimuli de test Neo Geo AES 384×264 (24 MHz et 24,167829 MHz) ;
  **ni tension RGBS analogique ni séparation CSYNC acquise**.
- **IT6613 :** sortie parallèle RGB/HS/VS/DE modélisée et calcul théorique
  des fréquences H/V pour une horloge fournie ; **pas de TMDS/EDID/HDCP
  réellement exécuté ou mesuré**.
- **Tests :** banc combiné [`tools/validate_video_chain_v36.py`](tools/validate_video_chain_v36.py)
  qui exécute le **vrai RTL** `tvp7002_frontend` et `scanconverter` via les
  bancs Verilator déjà présents (buffer de lignes stubé), puis les tests
  du pont parallèle IT6613 ; rapport JSON, aucun PASS matériel implicite.
  Nouveaux essais Python synthétiques et banc Icarus sur le
  `tvp7002_frontend.v` officiel, **non exécutés** : les workflows GitHub
  échouent avant allocation du runner (`runner_id=0`, zéro étape exécutée).

Voir le [rapport complet du lot v0.36](docs/FW112_CPU_ORACLE_FPGA_TVP_IT6613_V36.md)
et le [plan d'action](docs/ROADMAP_BANC_OSSC_18_FW112.md).
**Aucune qualification de firmware, de HDMI physique ou de flashage.**

## État réel du banc

- **CPU** : monofichier Python/Tkinter [`tools/neoossc_riscv_bench.pyw`](tools/neoossc_riscv_bench.pyw),
  émulateur expérimental du **PULPino zero-riscy RV32E/M/C** utilisé en 1.12 ;
  exécuté sur ELF/HEX de laboratoire et sur extraits RAM partiels. Les cycles
  du CPU et les périphériques ne sont pas modélisés de façon exhaustive.
- **Image 1.12 officielle** : conteneur de mise à jour inspecté ; pas de
  démarrage complet de ce `.bin` dans le banc. Le `.bin` intègre une configuration
  FPGA, pas un ELF CPU directement exécutable.
- **Recherche EP4CE15/M9K** : 56 blocs M9K calibrés ; **24 Kio** de RAM candidats
  reconstruits sur trois plages. **16 Kio** (`0x12000..0x15FFF`) et le dernier
  segment `0x1A000..0x1A3FF` restent non certifiés.
- **Périphériques** : OSD, contrôles, I²C/LCD, timer, PIO et registres vidéo
  partiellement simulés. Le lot **v0.20** ajoute le **contrôleur EPCQ2**
  du firmware 1.12 (`RDID = 0x15` à `0x20108`, XIP JIC *en lecture seule*).
  L'identité de la puce physique n'est pas mesurée.
- **Chaîne vidéo** : frontend RTL vérifié séparément sur trois scénarios
  Neo Geo, sans constituer une émulation complète ADC → FPGA → HDMI.
- **Interface** : aperçu hôte et OSD écrit par des invités synthétiques ;
  ne pas confondre cet aperçu avec les menus réellement démarrés de 1.12.

Les éléments ci-dessus décrivent les modèles et les preuves accessibles,
**pas une émulation matérielle fidèle à 100 %**. La vérification sur le
Bitfunx PCB 1.8 reste indispensable avant toute mise à jour.

## Banc monofichier v0.23 — CPU stock 1.12 partiel

[`tools/neoossc_riscv_bench.pyw`](tools/neoossc_riscv_bench.pyw)
embarque les **24 Kio M9K candidats v0.19** vérifiés par SHA256.
Sous Windows, double-cliquer sur le fichier, puis **F6** ou
**M9K 1.12 • 24 Kio** et **POWER ON**. Le guest RV32E tourne
jusqu'au blocage attendu à `PC=0x14966` (1 958 instructions),
sans inventer les 16 Kio de code manquant.

Les boutons **Pause/Reprise, Pas CPU, Reset CPU, Export trace**
facilitent le diagnostic. Un JIC monté est remonté après redémarrage
**uniquement après contrôle de son empreinte intégrale et de son CRC**,
en lecture seule. Si les fichiers externes sont absents, la copie
embarquée est utilisée ; fichiers externes corrompus ou incomplets
sont refusés.

Tests headless sur la révision publiée :

```sh
python tools/neoossc_riscv_bench.pyw --replay-m9k
python tests/riscv_m9k_runtime/run_tests.py
```

Ce mode ne constitue pas un démarrage complet du firmware 1.12,
et ne reproduit pas la chaîne FPGA/ADC/HDMI.

[Rapport du banc v0.23](docs/BANC_V23_GUI_M9K_DEBUG.md).

## Utilisation du banc (Windows / Linux)

Python 3 avec Tkinter installé suffit pour la GUI ; aucun flashage ou JTAG n'est
effectué. Sur Windows, double-cliquer sur
[`tools/neoossc_riscv_bench.pyw`](tools/neoossc_riscv_bench.pyw) ;
le double-clic natif reste à qualifier sur le matériel Windows cible.

```sh
python tools/neoossc_riscv_bench.pyw --self-test
python tests/riscv_epcq/test_partial_boot.py
python tests/riscv_startup/run_tests.py
```

La GUI peut inspecter un `.bin`/JIC et charger un ELF/HEX RISC-V de laboratoire.
Avec un CPU ELF/HEX chargé, **« JIC FLASH (LECTURE) »** monte une image JIC
contrôlée dans le modèle XIP ; cette fonction ne reconstruit pas la RAM CPU.
Les fichiers d'entrée restent inchangés, toute écriture flash est bloquée.

## Développement et documents

- [Plan d'action priorisé et critères de validation](docs/ROADMAP_BANC_OSSC_18_FW112.md).
- [Banc v0.20 : EPCQ2, replay et limites](docs/BANC_V20_EPCQ2.md).
- [Recherche M9K v0.19 et fenêtres RAM connues](docs/BANC_V19_M9K_CHECKPOINT.md).
- [Solveur M9K v0.21](docs/BANC_V21_M9K_SOLVER.md) et [classement RV32EMC v0.22](docs/BANC_V22_M9K_PATTERN.md) : hypothèses seulement ; aucune extraction complète du code 1.12.
- [Architecture CPU 1.12 — correction RISC-V / Nios II](docs/OSSC112_CPU_ARCHITECTURE_CORRECTION.md).
- [Contraintes Bitfunx PCB 1.8 / mise à jour depuis 1.12](docs/OSSC18_FW112_COMPATIBILITY.md).
- [Source et notes amont OSSC](README_OSSC_UPSTREAM.md),
  [recherche Neo Geo / CRT](NEOGEO_CRT.md),
  [portage VIDEOREF, actuellement secondaire](PORTAGE_VIDEOREF.md).

### Provenance

La branche firmware de développement de ce dépôt dérive d'OSSC **v1.22**
(`8dc29d36bab4878a721fb505837e81309a40a1d1`). Le banc 1.12, lui, est
étudié contre les sources officielles épinglées à
[`429b0f7`](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536).
**Ne jamais assimiler la branche 1.22 à la mise à jour stock 1.12.**

NeoOSSC est dérivé de [OSSC par Markus Hiienkari et les contributeurs](https://github.com/marqs85/ossc).
Licence [GPL-3.0-or-later](LICENSE) et licences propres aux sous-modules.

## Banc v0.24–v0.26 : traçage, entrée main() et moteur externe

- **v0.24** : trace CPU complète (tampon de 16 384 entrées), point d'arrêt
  `BREAK PC` avant instruction, export JSON `--trace-m9k <fichier>`.
- **v0.25** : [recherche M9K alignée sur l'entrée de `main()`](docs/BANC_V25_MAIN_ENTRY_ORACLE.md),
  à `0x14966` (demi-mot supérieur, pas une frontière de mot).
  `research/ep4ce15_m9k/main_entry_oracle.py` classe des candidats
  **sans certifier leur authenticité**.
- **v0.26** : comparaison expérimentale via le moteur Rust existant
  [MRVE32](https://github.com/vladimirmitnovitskiy/MRVE32), raccordé en
  option au bus Avalon du monofichier. Installation du paquet
  `mrve32==0.1.1` **sur confirmation** depuis l'interface.

```sh
python tools/neoossc_riscv_bench.pyw --trace-m9k m9k_trace.json
python tools/neoossc_riscv_bench.pyw --mrve32-crosscheck
python tests/riscv_debugger_v24/run_tests.py
python -m unittest discover -s tests/m9k_main_entry -v
python -m unittest discover -s tests/mrve32_bridge -v
```

Le contrôle MRVE32 nécessite un paquet externe installé séparément ; les
tests CI embarqués vérifient le **contrat Python simulé**, pas l'exécution
Rust réelle. Moteur de référence = modèle RV32EMC intégré ; MRVE32 est un
oracle RV32IMAC non encore qualifié pour RV32E.

[Audit des sources et limitations](docs/SOURCE_FIRST_MRVE32_V26.md).

**Toujours : `NOT_QUALIFIED`, `FW112_BOOTED=false`,
`FULL_FPGA_HDMI=false`, `flash_permission=false`.**

## Banc v0.27 : audit des écritures du moteur CPU externe

La comparaison RV32E/MRVE32 couvre désormais le **PC, les registres
x1..x15 et toutes les écritures RAM/MMIO acceptées**, dans leur ordre
réel et avec leur largeur et valeur. Une divergence interdit de déclarer
une exécution équivalente.

```sh
python -m unittest discover -s tests/mrve32_bus_audit -v
```

La bibliothèque Rust `mrve32==0.1.1` reste optionnelle et son
exécution native doit encore être validée. La couverture des lectures
MMIO et des effets périphériques est incomplète ; le firmware 1.12
ne démarre toujours pas en entier.

[Rapport technique v0.27](docs/MRVE32_BUS_AUDIT_V27.md).

## Banc v0.31–v0.32 : audit chronologique Avalon et blocage sur erreur native

Le monofichier audite les lectures **MMIO/XIP de données** et les écritures
**RAM/MMIO** (ordre, adresse, largeur, valeur) à chaque instruction comparée.
Les lectures de fetch ne sont pas assimilées à des lectures périphériques.

La v0.32 sécurise les exceptions imprévues de `mrve32.Emulator.step()` :
l'exécution s'arrête en `BLOCKED` avec un motif explicite. Les tests
`tests/mrve32_ordered_audit` sont ajoutés aux jobs CI Linux/Windows,
avec trois régressions de panne supplémentaires.

```sh
python -m unittest discover -s tests/mrve32_ordered_audit -v
```

**Limitation :** tests synthétiques du contrat d'adaptation, pas une validation
du moteur Rust natif ni du démarrage du firmware 1.12. Les jobs GitHub Actions
du commit v0.31 ont échoué avant l'attribution d'un runner.
La qualification matérielle et l'autorisation de flashage restent bloquées.

[Rapport v0.31](docs/MRVE32_ORDERED_AVALON_AUDIT_V31.md) ·
[Rapport v0.32](docs/MRVE32_NATIVE_FAILURE_CI_V32.md).
