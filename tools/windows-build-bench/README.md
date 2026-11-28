# NeoOSSC Build Bench — Windows 11 x64

**Version 1.1.10 — 28 novembre 2026.** Cible matérielle OSSC Classic PCB 1.8, Cyclone IV E EP4CE15E22C8. Référence de départ Bitfunx 1.12-aud. Aucun flash automatique.

## Mise à jour depuis v1.1.0 à v1.1.9

Fermer le banc puis remplacer `NeoOSSC_Bench.pyw` dans son dossier d’origine. Ne pas déplacer ni réinstaller `wsl/` ; conserver `neoossc/`, `downloads/`, `reports/`, `logs/` et les autres données. Relancer « Compiler automatiquement ». La commande `py -3 NeoOSSC_Bench.pyw --version` affiche la version du script.

Correction de l’erreur Git 128 `detected dubious ownership` : Git Windows crée un bundle temporaire dans `downloads/`, puis Git sous WSL initialise son propre dépôt et importe le bundle. Aucun `safe.directory` global, aucun changement de propriétaire, aucun checkout Windows ni changement de branche. Si nécessaire le commit exact est récupéré via FETCH_HEAD. Le bundle temporaire est supprimé après le transfert. Les révisions et empreintes sont toujours vérifiées avant compilation. Tests réels de transfert entre deux propriétaires Linux distincts et de commit hors branche courante réussis. Le fonctionnement sur Windows reste à confirmer.

Correction v1.1.2 : les sous-modules imbriqués publics `marqs85/ibex` et `marqs85/riscv-dbg` utilisent des URL SSH dans `.gitmodules`. Le banc les résout en HTTPS via des options Git `-c` limitées à `marqs85`, transmises aux sous-processus récursifs. Les fichiers suivis et les révisions ne changent pas. Les demandes de mot de passe terminal sont désactivées pour cette étape et un délai de faible débit HTTP est activé. Arrêter le build bloqué puis relancer avec ce script ; les outils et la distribution WSL sont conservés.

Depuis v1.1.6, deux choix uniquement : le dernier firmware custom de main et ng03 historique. Les anciens champs privés n3 sont ignorés, sans suppression de fichiers locaux.

Correction v1.1.8 : le journal WSL réel montre que `cp -R --no-preserve` peut encore échouer sur les permissions DrvFS. Export par lecture/écriture des octets uniquement (y compris les sous-dossiers et les BIN), sans `cp`, `chmod`, `chown` ni conservation des dates. Toute erreur de copie reste bloquante. Test local avec commandes de métadonnées interdites ; validation Windows/WSL réelle à refaire. Le correctif firmware `HDMI_TX.h` a été intégré séparément aux sources GitHub.

## Sources GitHub : mise à jour automatique et référence fixe

- **GitHub main — dernier firmware custom** (par défaut) : à chaque import, précontrôle ou compilation, Git interroge le dépôt privé via `git ls-remote`, résout `refs/heads/main`, télécharge le commit exact et détecte le suffixe anglais dans `firmware.h`. À la date de publication, c'est 1.22n3r. Le suffixe peut évoluer dans la famille custom 1.22 sans mise à jour du banc (sauf changement de structure/API du projet). Le code refuse n1, n3 historique, ng03 sur la cible dynamique, suffixes ambigus et autres versions majeures/mineures. Il n'utilise jamais une ancienne copie si la vérification distante échoue.
- **GitHub référence — 1.22ng03** : commit fixe `4497d5d57caebcef0f679607a3f7fd16b26b4040`.

Le cache WSL reste distinct par commit ; un nouveau commit ne modifie pas un ancien checkout. Pour main, le manifeste liste 32 chemins critiques, dont le scaler et le parseur Quartus. Trois fichiers de la ROM gamma s’ajoutent pour n3r. Le banc compare les octets locaux aux identifiants du commit récupéré. Les révisions récursives des sous-modules sont vérifiées contre les gitlinks et enregistrées ; les trois chemins nécessaires doivent exister. Pour ng03, les empreintes et révisions restent fixes. Les fichiers modifiés ou les sous-modules incohérents bloquent le build. Le firmware et le commit détectés sont affichés. `host.json` enregistre ces informations et la version du banc. Le dépôt privé reste téléchargé par le PC autorisé ; aucun identifiant n'est stocké par le banc. La compilation n'autorise aucun flash automatique.

## Utilisation

1. Télécharger `NeoOSSC_Bench.pyw` depuis GitHub ou extraire le kit dans un dossier NTFS disposant idéalement de 50 Gio libres. Python 3.11+ x64 avec Tkinter est nécessaire. Double-cliquer sur `NeoOSSC_Bench.pyw` ou lancer `py -3 NeoOSSC_Bench.pyw`. Aucun paquet pip côté Windows.
2. **Importer GitHub** installe/prépare WSL2 et les dépendances Debian puis importe le dépôt et les sous-modules sans installer Quartus. Git Windows est détecté ou installé via WinGet s'il manque et que WinGet est disponible. Git Credential Manager peut demander une connexion au compte GitHub autorisé. Le banc ne stocke aucun jeton. Si Git Windows n'est pas disponible, le clonage WSL exige des identifiants déjà configurés. Le bouton ne compile rien.
3. Pour une première installation WSL, utiliser le bouton administrateur si le banc le demande ; le redémarrage de Windows peut être nécessaire. La distribution dédiée `NeoOSSC-Bench` est installée dans `wsl/`. WSL2 récent avec `--name` et `--location`, Debian 13 x86-64 et virtualisation matérielle sont requis. Les autres distributions ne sont ni réinitialisées ni mises à niveau.
4. Lire les conditions Altera via le bouton de téléchargement et cocher l'acceptation si vous les acceptez. Déposer éventuellement `qinst-lite-linux-24.1std-1077.run` à côté du script ou dans `downloads/`. Le banc recherche aussi dans Downloads, vérifie son SHA-1 publié et le copie. S'il manque, le portail officiel est proposé et le banc attend le fichier (30 minutes maximum, annulation possible). L'installateur officiel télécharge Quartus et Cyclone IV dans `downloads/`. Les deux médias hors ligne `QuartusLiteSetup-24.1std.0.1077-linux.run` et `cyclone-24.1std.0.1077.qdz` sont également acceptés après contrôle SHA-1.
5. Choisir le firmware voulu et cliquer sur **Compiler automatiquement**. Le banc enchaîne environnement, import des sources, installation Quartus, précontrôle, Qsys, CPU RISC-V, FPGA, TimeQuest, assemblage, démarrage en émulation et export. **Installer / préparer** s'arrête après l'installation des outils et **Précontrôler** s'arrête avant le build. **Arrêter** termine la distribution dédiée en cours de commande ; les résultats non exportés restent dans le VHDX.

## Dossiers créés à côté du script

- `downloads/` : médias Quartus conservés ; cache WSL géré par Microsoft et paquets Linux dans le VHDX.
- `wsl/` : disque virtuel persistant, checkout GitHub vérifié, outils Linux et builds isolés. Ne pas déplacer le VHDX manuellement.
- `neoossc/` : cache Git du dépôt privé si cloné avec Git Windows (clonage sans checkout ; checkout compilable côté Linux).
- `tools/` : précontrôle Python extrait du script.
- `logs/` : journaux Windows par exécution.
- `reports/` : host.json (commit, blobs, sous-modules et firmware choisi), précontrôle, build.json, logs FPGA et rapports TimeQuest/placement-routage, y compris en cas d'échec lorsque WSL reste accessible.
- `candidates/` : export uniquement si build.json indique le firmware réellement sélectionné, bon FPGA, démarrage émulé réussi, marges non négatives et SHA-256 du BIN concordant.
- `bench-settings.json` : chemins locaux, dernier choix de cible (informatif) et nombre de jobs, sans identifiants ni acceptation de licence persistée.

## Comparaison FPGA P2 — n3r uniquement

1. Sélectionner « GitHub main — dernier firmware custom » et lancer **Compiler automatiquement**. Conserver les rapports, même si le placement échoue.
2. Lancer **Étude gamma P2** avec la même cible. Le banc télécharge et vérifie le commit, construit une copie isolée avec la ROM gamma et s’arrête après placement-routage et TimeQuest. Le mode refuse ng03 et tout suffixe autre que n3r. Il ne génère ni n’exporte de BIN ; aucun démarrage en émulation n’est tenté. Une étude terminée porte le statut `study_complete` et ne constitue pas un candidat flashable.
3. Comparer les dossiers complets des deux exécutions avec le [comparateur FirstFit](../firstfit/README.md#comparaison-des-rapports-p2). Utiliser le même banc et la même révision GitHub pour les deux mesures. Les rapports bruts dans `reports/` permettent au comparateur de vérifier les ressources et les marges TimeQuest.

La variante gamma de production reste inchangée. Le mode étude est indépendant de la compilation normale et ne modifie pas le checkout. Aucun besoin de réinstaller WSL ou Quartus. Pour la cible main, le rapport `build.json` enregistre le total des LAB du panneau Fitter lorsqu’il est confirmé. La référence ng03 utilise les outils présents dans son commit fixe.

## Qualification et limites

Suite locale Linux de 30 tests, avec 29 réussites et le test inter-propriétaires ignoré faute de privilèges root. Le banc couvre un vrai clonage Git de dépôts de test avec sous-modules imbriqués utilisant des URL SSH réécrites vers des dépôts locaux, et le contrôle de la réécriture HTTPS réelle par Git, réutilisation du cache, détection d'une modification du cache, et rejet d'un changement de suffixe. La connexion au dépôt GitHub privé a permis d'inventorier le contenu et les identifiants via l'API ; elle n'a pas fourni un clone de travail dans la session locale (DNS/réseau direct indisponible). Le test de clonage local n'est donc pas un test du compte GitHub sur le PC Windows.

Ni l'installation complète sous Windows ni la compilation FPGA réelle n'ont été exécutées dans l'environnement de développement de ce kit. Le candidat BIN n'est jamais présenté comme un firmware de production. Le contrôle des chemins non contraints et des exceptions SDC, la migration physique depuis 1.12-aud, les profils, le démarrage après coupure et la récupération restent à qualifier. Aucun upload, push ou flash automatique.

## Tests

`py -3 NeoOSSC_Bench.pyw --self-test` (multiplateforme). `python -m unittest -v test_bench` sous Linux avec Git et Bash ; les tests WSL utilisent des simulations de commandes, et le test de clonage local utilise de vrais dépôts de test. Voir `test-results.txt`.

## Références

- https://github.com/nic034/neoossc/tree/cdbc8a51a11d393c5cb8384639bc121ec5119a6b
- https://github.com/nic034/neoossc/blob/main/firmware/neoossc-v1.22/RECONSTRUCTION_N3.md

- https://github.com/nic034/neoossc/tree/4497d5d57caebcef0f679607a3f7fd16b26b4040
- https://github.com/nic034/neoossc/blob/4497d5d57caebcef0f679607a3f7fd16b26b4040/software/sys_controller/inc/firmware.h
- https://github.com/nic034/neoossc/blob/main/firmware/neoossc-v1.22/BUILD.md
- https://learn.microsoft.com/en-us/windows/wsl/basic-commands
- https://www.altera.com/downloads/fpga-development-tools/quartus-prime-lite-edition-design-software-version-24-1-linux

- https://github.com/nic034/neoossc/blob/main/firmware/neoossc-v1.22/OPTIMIZATION_ROADMAP.md
