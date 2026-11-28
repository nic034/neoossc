# NeoOSSC FirstFit — outils d’étude FPGA et plan de passage sous 100 %

Base vérifiée sur GitHub : `b2aeaf36e0598dee01dee12e5e762170b3a32202` (1.22n3r, OSSC PCB 1.8 uniquement).
Blob RTL de départ : `2b37d236362e6102652cb92267809659dcc19509` (`rtl/scanconverter.v`).

## État de la CI de la base

[CI progressive](https://github.com/nic034/neoossc/actions/runs/45876365475) : quatre jobs réussis, y compris le banc Windows (logique sous Linux), le scaler ROM isolé, le gamma et les tests C. [CI globale](https://github.com/nic034/neoossc/actions/runs/45876365610) : échecs de référence stock 1.12 (provenance/marqueur, M9K HEX, Icarus et chaîne vidéo à horloges indépendantes). Les tests de production scaler, couleur et synchronisation avaient réussi avant l'échec du test de référence historique. Ne pas considérer la CI dédiée comme qualification matérielle.

## P4 : calculs de scanlines et masques

Le patch `P4_scanlines_masks.patch` remplace sept comparaisons/soustractions saturées par une soustraction à 9 bits et le test de l'emprunt. La référence hybride est de 9 bits : son bit 8 doit également forcer le résultat à zéro. Les trois gains RGB utilisent une concaténation exacte (bit de sélection + gain de 4 bits) à la place de l'addition de 16. Les multiplicateurs LPM, méthodes de scanline, réglages, horloges, latence, étapes de pipeline et profils restent inchangés. Aucun changement de QSF/SDC. La méthode de réutilisation de la retenue suit les [recommandations HDL d'Altera](https://docs.altera.com/r/docs/683323/18.1/quartus-prime-standard-edition-user-guide-design-recommendations/comparator-hdl-guidelines).

Les quatre blocs du patch ont été appliqués en mémoire au fichier exact récupéré depuis GitHub et leurs contextes/indices vérifiés. Les paramètres de pipeline restent identiques. Les 3 tests de modèle arithmétique couvrent tous les 131 072 couples seuil/référence, tous les 131 072 triplets pixel/réduction/activation et les 12 288 combinaisons gain RGB. Il s'agit d'une équivalence à deux états (valeurs connues), pas d'une exécution Verilog ou d'une mesure de synthèse.

### Simulation P4 isolée

Dans un environnement avec Git, Verilator et un compilateur C++, utiliser :

```sh
python tests/run_p4_hdl.py --repo /chemin/vers/neoossc
```

Le runner crée une worktree à la révision exacte, vérifie le blob du scaler, applique le patch puis lance le banc RTL avec le gamma standard et la ROM gamma. Les deux simulations ont réussi dans la [CI FirstFit](https://github.com/nic034/neoossc/actions/runs/46116417663) et localement avec le paquet Verilator 5.48.0. Chaque configuration a couvert 7 424 cas stables et 9 938 pixels en flux, avec une latence de huit cycles entre l’entrée RGB externe et la sortie du scaler. Le banc utilise un modèle LPM et une mémoire de ligne simulée à zéro. La capture, la mémoire de ligne réelle, le HDMI et la carte restent à qualifier.

## Comparaison des rapports P2

Avec le [banc Windows courant](../windows-build-bench/README.md), lancer une compilation normale et une étude gamma P2 sur le même commit. Le comparateur lit les deux dossiers complets d'exécution (host.json, build-*/build.json, timing et logs) :

```powershell
python tools/compare_p2_reports.py "C:\NeoOSSC\reports\RUN_NORMAL" "C:\NeoOSSC\reports\RUN_P2" --json comparaison.json
```

Le comparateur exige la provenance GitHub vérifiée, le même commit, les mêmes blobs/sous-modules, le même build Quartus 24.1 et la même cible, vérifie les empreintes des rapports bruts, recalcule les ressources et recoupe les marges avec le journal TimeQuest. Les valeurs d'un Fitter échoué ne sont jamais interprétées comme une occupation finale. Les deltas ne sont affichés que pour deux placements réussis et marges valides. Une comparaison incomplète peut contenir les demandes LAB du Fitter sans calculer d'économie fictive. L'absence de mesure LAB confirmée ne permet pas de juger l'objectif de 80 %. Codes de sortie 0 = comparaison LAB mesurée, 1 = mesure incomplète ou échec, 2 = comparaison refusée. Le comparateur ne prouve ni la conformité du bitstream, ni le démarrage physique, ni la récupération depuis 1.12-aud. Il accepte le format des rapports historiques et le format enrichi du compilateur courant. Les deux sont vérifiés à partir des fichiers bruts.

11 tests unitaires avec rapports synthétiques réussis : comparaison positive, commit différent, version différente, rapport altéré, métrique JSON modifiée, échec Fitter, marge négative, absence de total LAB, provenance non vérifiée et présence d'un BIN dans l'étude. Aucun rapport physique post-allègement n'a été fourni à ce stade.

## Ordre de qualification

1. Mesurer normal/P2 sur la même révision b2aeaf3 (ou révision ultérieure identique pour les deux).
2. Exécuter P4 HDL normal et ROM isolés ; mesurer P4 seul, puis P2+P4 si les résultats sont favorables. Ne pas attribuer un gain global à un seul changement.
3. Vérifier LAB, LE, M9K, multiplicateurs, TimeQuest, puis chaîne complète capture/linebuffer/HDMI et matériel. Cible indicative 75–80 % de LAB.
4. Ne promouvoir les optimisations que si l'équivalence et les marges sont démontrées. Aucun flash avant qualification et récupération depuis 1.12-aud.

Ce kit est conservé dans `tools/firstfit/` sur main, mais ses expériences restent isolées du firmware de production et épinglées à b2aeaf3. Aucun gain LAB chiffré sans Quartus.

## Suite P4/P6 — matrice de compilation isolée

Le nouveau `tools/run_optimization_matrix.py` compare quatre variantes sans changer le firmware normal ni le checkout Git :

| Variante | Gamma ROM | P4 complémentaire |
|---|---|---|
| `reference` | non | non |
| `gamma` | oui | non |
| `p4` | non | oui |
| `gamma-p4` | oui | oui |

Le runner est verrouillé au commit b2aeaf36e0598dee01dee12e5e762170b3a32202, au blob de `tools/build_custom_firmware.py` cba300cda6b263b0b7fe6889946a440907b5d43d, au blob du scaler et au SHA-256 du patch. Les sept ancres du compilateur et la frontière d'assemblage ont été vérifiées sur les sources GitHub. Les sous-modules doivent être initialisés, exacts et propres. Le runner vérifie la simulation P4 sur le scaler normal et ROM **avant** d'autoriser les quatre builds Quartus. Il dérive un driver temporaire de l'outil existant dont la fonction de build est tronquée après TimeQuest : le chemin d'assemblage et le démarrage émulateur sont absents de cette fonction. Les quatre variantes sont des études de ressources non flashables, y compris `reference`. Les sources de travail sont des snapshots isolés, pas des modifications du dépôt.

Exécution sous le compte WSL `neoossc`, après extraction du kit, avec Git, Verilator et les outils Quartus/CPU déjà installés. Vérifier le chemin du cache et celui de l'installateur, adapter si nécessaire. Le dossier de sortie doit être nouveau et situé hors du checkout, sans espace :

```sh
python3 tools/run_optimization_matrix.py \
  --repo "$HOME/bench/sources/b2aeaf36e0598dee01dee12e5e762170b3a32202" \
  --quartus-root "$HOME/bench/tools/24.1std" \
  --output "$HOME/bench/studies/p4-matrix"
```

Si Verilator n'est pas présent, utiliser un environnement compatible avec le banc existant (version CI 5.48.0), ou `VERILATOR='python -m verilator'` si le module correspondant est déjà installé. Le runner ne télécharge ni ne modifie les outils système. Si le test HDL échoue ou si Verilator manque, les builds sont bloqués. Ne pas contourner ce verrou. Les compilations peuvent continuer pour les autres variantes après un échec du Fitter documenté ; aucune économie LAB n'est calculée à partir d'une variante en échec.

Transmettre seulement `matrix.json`, `p4-hdl.log` et `reports/` (sous-dossiers des variantes, logs et rapports), pas les snapshots volumineux. Les comparaisons exigent deux Fitter réussis, setup/hold non négatifs et recoupés avec les logs, Quartus identique, empreinte du snapshot d'entrée identique et SHA-256 du programme CPU identique. Un écart CPU ou un rapport brut altéré interdit la comparaison. Les fichiers exportés par le runner sont limités aux JSON, logs et rapports, aucun BIN ou RBF. Les métriques manquantes ne sont pas inventées ; l'objectif LAB exige le total de 963 confirmé. Le runner ne constitue pas un banc physique complet ni un mécanisme de migration depuis 1.12-aud.

### Étude complémentaire des multiplicateurs

- Deux multiplications de la voie hybride pourraient théoriquement être mutualisées entre Y et R si la méthode était stable pendant tout le pipeline. Ne pas appliquer : la sélection de méthode peut changer après la sélection du premier produit. Le modèle numérique donne un contre-exemple (R=255, G=B=0, hybride=16, force=8) : rouge 142 contre 238 en multiplication, 239 contre 143 en soustraction. Ce sont des valeurs de modèle, pas des traces HDL d'une transition réelle. Les deux méthodes restent conservées sans mutualisation.
- Le second produit de chaque voie, 8x5 avec bit faible nul, est équivalent à un produit 8x4 décalé de trois bits (4096 entrées vérifiées). Cela ne justifie pas une modification du wrapper LPM : Quartus peut déjà éliminer le bit constant et la largeur reste dans une classe de multiplicateur de 9 bits. Aucun gain physique annoncé.
- Le top instancie deux lignes de mémoire, et le composant linebuf est une RAM double port 4096x24. Ne pas réduire cette mémoire sur la seule base du mode Neo Geo 320 : le 480p et les échantillonnages réglables doivent rester couverts. Le dimensionnement réel reste à vérifier avec les rapports de synthèse et une simulation de chaîne complète.

### Validation initiale de la matrice

26 tests locaux réussis (13 du kit précédent, 11 du runner de matrice avec fixtures, 2 de l'étude de multiplicateurs). La transformation du driver est testée sur un fixture à ancres exactes ; ses ancres ont été contrôlées indépendamment sur GitHub. Ces premiers tests utilisaient des rapports synthétiques. Les mesures Quartus restent à réaliser.

# Priorité immédiate : obtenir un Fitter sous 100 %

**Ce chapitre remplace l'ordre d'exécution précédent pour le premier passage sous 100 %.** La matrice intégrale reste disponible sans `--first-fit`.

- Dernier journal physique (run 20261125-225649-6416c1, sources 64fea0f) : Error (170012), 980 LAB demandés, 963 disponibles. Ce n'est pas le résultat du main actuel. Pour être strictement sous 100 %, au plus 962 LAB (18 LAB de moins que l'ancienne demande). Objectif de stabilisation : 914 LAB maximum (<95 %). Objectif futur : 770 LAB maximum (<80 %). Aucun gain physique estimé ne remplace un Fitter réussi.
- Base du kit : b2aeaf36e0598dee01dee12e5e762170b3a32202. La CI progressive à cette révision a réussi ses quatre jobs. Les tests stock 1.12 restent en échec. La synthèse est déjà réglée `AGGRESSIVE AREA`, `CYCLONEII_OPTIMIZATION_TECHNIQUE AREA`, `SEED 1`. Ne pas changer le composant, le pinout, le fichier SDC ou les horloges pour contourner un échec.
- Sous Windows, commencer par **Compiler automatiquement** dans le banc Windows ; cela importe le checkout authentifié dans WSL. Si Fitter/STA réussissent et que les LAB sont strictement sous 100 %, le premier objectif est atteint. Si le placement échoue, archiver le rapport complet, puis utiliser le mode ci-dessous. Si le CPU, Qsys ou l'outil échouent, corriger cette cause avant de poursuivre.
- Sous WSL2, utilisateur `neoossc`, dans le dossier du kit extrait :

```sh
python3 tools/run_optimization_matrix.py \
  --repo "$HOME/bench/sources/b2aeaf36e0598dee01dee12e5e762170b3a32202" \
  --quartus-root "$HOME/bench/tools/24.1std" \
  --output "$HOME/bench/studies/first-fit-01" \
  --first-fit --target-labs 962
```

Le chemin du cache et celui de Quartus correspondent au banc Windows. Le dossier de sortie doit être nouveau. Les sources doivent être exactement à la révision indiquée, avec sous-modules propres. Le mode `--first-fit` essaye : référence, gamma, P4, gamma-P4. La référence et le gamma ne nécessitent pas de lancer les tests P4. Les deux variantes P4 exigent le passage du banc HDL P4 réel avant compilation. Il s'arrête sur le premier Fitter réussi avec TimeQuest accepté et nombre de LAB vérifié <=962 ; si le premier objectif est atteint, inutile de lancer les autres variantes pour cette phase. Le fichier `matrix.json` indique `selected_variant`, `fit_targets`, `skipped_variants`, `p4_hdl_status` et les preuves. Les autres ressources mesurées ne doivent pas dépasser leur capacité. Un total LAB absent ou ambigu bloque la sélection, ainsi qu'une divergence des empreintes CPU/snapshot/version Quartus comparables. Les deltas ne sont calculés qu'entre deux variantes effectivement mesurées ; une référence échouée n'interdit pas la validation absolue d'une variante, mais interdit de chiffrer son gain. Code 0 = seuil absolu atteint en mode first-fit, 1 = non atteint, 2 = erreur bloquante. Aucun BIN dans ce mode.

## Si les quatre variantes ne passent pas

1. Examiner `ossc.map.rpt` et `ossc.fit.rpt` (si disponible), sections Resource Utilization by Entity et Resource Usage Summary, messages Fitter. Distinguer une impossibilité de placement liée aux LAB, une saturation M9K/DSP, une erreur source et un timing négatif. Ne pas additionner naïvement des LAB par entité : les blocs peuvent être partagés entre entités.
2. Si le rapport le justifie, optimiser la mesure RGB : retirer la réinitialisation de données min/max à chaque trame, initialiser les extrema avec le premier pixel valide, conserver le reset des états/validités, la CDC mailbox et le résultat. Équivalence sur trames vides, uniformes, clipping, perte/reprise de sync, changement de fréquence et phase des horloges. Pas de modification avant mesure de son coût. Autres cibles selon rapports : chaîne OSD / capture et CPU, sans modifier interface ni démarrage. Aucun retrait supplémentaire de fonction utilisateur sans accord.
3. Si le design tient mais présente un routage difficile ou un timing négatif, tester isolément un effort Fitter plus élevé puis quelques graines (1, 2, 3), à SDC inchangé, comparer tous les résultats. Ne pas employer un balayage de graines pour masquer une incompatibilité de ressources.
4. Stabiliser à <=914 LAB en conservant une marge physique, puis étudier les effets CRT et la cible <=770. La première réussite sous 100 % ne vaut pas qualification du firmware : la variante retenue doit être intégrée après validation, recompilée normalement, démarrer dans l'émulateur et passer les tests de capture/linebuffer/HDMI et migration/récupération 1.12-aud sur PCB 1.8. Aucune image flashable délivrée par ce kit.

Référence Altera : https://docs.altera.com/r/docs/683230/18.1/quartus-prime-standard-edition-user-guide-design-optimization/guideline-optimize-synthesis-for-area-not-speed .

## Validation du nouveau mode

40 tests locaux, incluant la sélection stricte 962/963, les capacités et rapports invalides, le cas référence échouée + gamma valide, la priorité référence/gamma avant P4, le blocage si P4 échoue, le contrôle d'identité CPU et le cas quatre variantes échouées. Les scénarios du contrôleur utilisent des fixtures ; aucun résultat ne provient d'une nouvelle compilation Quartus. Voir `tests/fit-gate-results.txt`. Le passage des simulations HDL P4 est documenté dans la section Simulation P4 isolée.

## Reprise depuis GitHub (28 novembre 2026)

Les outils sont versionnés ici, la base d’étude **reste** `b2aeaf36e0598dee01dee12e5e762170b3a32202` : ne pas passer le nouveau `main` comme `--repo`. Depuis un clone de main, sous WSL2, créer une worktree distincte avec ses sous-modules :

```sh
git fetch origin main
git worktree add --detach "$HOME/bench/firstfit-base" b2aeaf36e0598dee01dee12e5e762170b3a32202
git -C "$HOME/bench/firstfit-base" -c url.https://github.com/marqs85/.insteadOf=git@github.com:marqs85/ submodule update --init --recursive
python3 tools/firstfit/tools/run_optimization_matrix.py --repo "$HOME/bench/firstfit-base" --quartus-root "$HOME/bench/tools/24.1std" --output "$HOME/bench/studies/first-fit-01" --first-fit --target-labs 962
```

Exécuter depuis le clone main. Si la worktree existe déjà, vérifier sa révision et son état au lieu de la recréer. Les tests locaux se lancent par `python3 -B -m unittest discover -s tools/firstfit/tests -p 'test_*.py' -v`. La matrice compare `build.json` au format historique de la base épinglée b2aeaf3. Après contrôle des empreintes, la matrice et le comparateur relisent le total des LAB dans `ossc.fit.summary` et dans le panneau `Fitter Resource Usage Summary` de `ossc.fit.rpt`. Le libellé `Total LABs: partially or completely used` est reconnu, indépendamment du pourcentage arrondi. Des totaux contradictoires bloquent la sélection. La suite locale couvre ces deux cas, la compatibilité des formats et compte 43 tests. [Exemple de rapport Cyclone IV E](https://git.tiagorg.pt/TiagoRG/uaveiro-leci/src/commit/a6c2194b48210cb8a6364fb05244da43d8e7be81/1ano/isd/quartus-projects/DecoderDemo/output_files/DecoderDemo.fit.rpt).

### Actions restant à exécuter (ordre bloquant)

| Action | Critère de clôture | État |
|---|---|---|
| A1 — référence | Fitter et TimeQuest, ≤962 LAB | Pas de mesure récente |
| A2 — gamma ROM | Si A1 échoue pour une cause physique, mesure de la variante isolée | RTL validé, Quartus non exécuté |
| A3/A4 — P4 et P2+P4 | Tests HDL P4 normal/ROM puis Fitter et STA | HDL réussi, mesure Quartus à faire |
| A5 — RGB meter | Seulement si les rapports montrent un gain pertinent ; conserver la CDC et les diagnostics | Étude à faire |
| A6 — hiérarchie | Identifier les blocs dominants des rapports Map/Fit ; optimiser et mesurer un changement à la fois | Attend les rapports |
| A7 — placement | Si la logique tient mais le routage/timing échoue, effort et graines 1/2/3 sans toucher SDC | Conditionnel |
| A8 — validation | Intégrer la variante gagnante, reconstruire, émulateur, capture/HDMI, profils, migration et récupération 1.12-aud | Bloqué par Quartus et matériel |
| A9 — réserve CRT | Stabiliser ≤914 LAB, puis cible ≤770 LAB | Après A8 |

Ne pas réintroduire le Lumacode, le testeur de latence ou les modes entrelacés. Ne pas supprimer le 480p RGBS, les scanlines hybrides, masques, gamma, diagnostic RGB, audio HDMI ou mise à jour. Aucun flash avant qualification.
