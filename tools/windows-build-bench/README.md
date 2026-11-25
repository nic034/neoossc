# NeoOSSC Build Bench — Windows 11 x64

**Version 1.1.3 — 25 novembre 2026.** Cible matérielle OSSC Classic PCB 1.8, Cyclone IV E EP4CE15E22C8. Référence de départ Bitfunx 1.12-aud. Aucun flash automatique.

## Mise à jour depuis v1.1.0 / v1.1.1

Fermer le banc puis remplacer `NeoOSSC_Bench.pyw` dans son dossier d’origine. Ne pas déplacer ni réinstaller `wsl/` ; conserver `neoossc/`, `downloads/`, `reports/`, `logs/` et les autres données. Relancer « Compiler automatiquement ».

Correction de l’erreur Git 128 `detected dubious ownership` : Git Windows crée un bundle temporaire dans `downloads/`, puis Git sous WSL initialise son propre dépôt et importe le bundle. Aucun `safe.directory` global, aucun changement de propriétaire, aucun checkout Windows ni changement de branche. Si nécessaire le commit exact est récupéré via FETCH_HEAD. Le bundle temporaire est supprimé après le transfert. Les révisions et empreintes sont toujours vérifiées avant compilation. Tests réels de transfert entre deux propriétaires Linux distincts et de commit hors branche courante réussis. Le fonctionnement sur Windows reste à confirmer.

Correction v1.1.2 : les sous-modules imbriqués publics `marqs85/ibex` et `marqs85/riscv-dbg` utilisent des URL SSH dans `.gitmodules`. Le banc les résout en HTTPS via des options Git `-c` limitées à `marqs85`, transmises aux sous-processus récursifs. Les fichiers suivis et les révisions ne changent pas. Les demandes de mot de passe terminal sont désactivées pour cette étape et un délai de faible débit HTTP est activé. Arrêter le build bloqué puis relancer avec ce script ; les outils et la distribution WSL sont conservés.

Correction v1.1.3 : à chaque lancement, la cible GitHub 1.22ng03 est sélectionnée, même si les anciens paramètres mémorisent n3. Les champs privés sont conservés mais le patch n3 est ignoré en mode GitHub. Le choix manuel n3 reste possible et exige un projet ou un patch local existant avant le précontrôle ou le build. Aucun basculement silencieux après sélection explicite de n3.

## Sources GitHub : distinction importante

Le dépôt privé [nic034/neoossc](https://github.com/nic034/neoossc) est verrouillé sur le commit `4497d5d57caebcef0f679607a3f7fd16b26b4040` de `main`, inventorié le 24 novembre 2026. Il contient un projet Quartus, les sources CPU/RTL et l'outil de compilation. Son fichier `software/sys_controller/inc/firmware.h` annonce **1.22ng03** (anglais) et `ng03j` (japonais), et non 1.22n3. Le patch `firmware/neoossc-v1.22/neoossc-crt-v1.22.patch` concerne **n1** ; la fixture `tests/fixtures/neoossc_122n3_cpu_lab.bin` est une image CPU de simulation et non un projet n3 complet ni un firmware flashable.

L'interface propose deux cibles explicites :

- **GitHub main — 1.22ng03** (par défaut) : import automatique du commit vérifié et de ses sous-modules récursifs. Aucun patch à sélectionner. Le BIN, si les validations réussissent, s'appelle `NeoOSSC_1.22ng03_PCB18_candidat.bin`.
- **Sources privées — 1.22n3** : les outils de compilation proviennent du même commit GitHub, mais le firmware doit être fourni via un checkout custom complet ou un patch n3 exact applicable à la base amont `e800f095dee6954a38f652b0bd08e6915eab100a`. Le banc contrôle le suffixe réel sans modifier `firmware.h`. Il ne substitue jamais le patch n1 ou la fixture CPU à n3.

Le manifeste `github-source-manifest.json` répertorie les identifiants Git des fichiers critiques et les révisions des sous-modules. Le code embarque ces mêmes valeurs. La copie Linux est détachée sur le commit exact, les octets des fichiers essentiels sont comparés à leurs identifiants de blobs et l'état Git / des sous-modules est contrôlé. Un cache modifié provoque un blocage explicite, sans réinitialisation destructive. Le dépôt privé n'est pas inclus dans cette archive : le téléchargement complet se fait depuis le PC autorisé. Les objets Git sont conservés dans `neoossc/` quand Git Windows est utilisé ; le checkout Linux complet est conservé dans le VHDX local `wsl/`. Les builds utilisent une copie isolée.

## Utilisation

1. Extraire le ZIP dans un dossier local NTFS disposant idéalement de 50 Gio libres. Python 3.11+ x64 avec Tkinter est nécessaire. Double-cliquer sur `NeoOSSC_Bench.pyw` ou lancer `py -3 NeoOSSC_Bench.pyw`. Aucun paquet pip côté Windows.
2. **Importer GitHub** installe/prépare WSL2 et les dépendances Debian puis importe le dépôt et les sous-modules sans installer Quartus. Git Windows est détecté ou installé via WinGet s'il manque et que WinGet est disponible. Git Credential Manager peut demander une connexion au compte GitHub autorisé. Le banc ne stocke aucun jeton. Si Git Windows n'est pas disponible, le clonage WSL exige des identifiants déjà configurés. Le bouton ne compile rien.
3. Pour une première installation WSL, utiliser le bouton administrateur si le banc le demande ; le redémarrage de Windows peut être nécessaire. La distribution dédiée `NeoOSSC-Bench` est installée dans `wsl/`. WSL2 récent avec `--name` et `--location`, Debian 13 x86-64 et virtualisation matérielle sont requis. Les autres distributions ne sont ni réinitialisées ni mises à niveau.
4. Lire les conditions Altera via le bouton de téléchargement et cocher l'acceptation si vous les acceptez. Déposer éventuellement `qinst-lite-linux-24.1std-1077.run` à côté du script ou dans `downloads/`. Le banc recherche aussi dans Downloads, vérifie son SHA-1 publié et le copie. S'il manque, le portail officiel est proposé et le banc attend le fichier (30 minutes maximum, annulation possible). L'installateur officiel télécharge Quartus et Cyclone IV dans `downloads/`. Les deux médias hors ligne `QuartusLiteSetup-24.1std.0.1077-linux.run` et `cyclone-24.1std.0.1077.qdz` sont également acceptés après contrôle SHA-1.
5. Choisir le firmware voulu et cliquer sur **Compiler automatiquement**. Le banc enchaîne environnement, import des sources, installation Quartus, précontrôle, Qsys, CPU RISC-V, FPGA, TimeQuest, assemblage, démarrage en émulation et export. **Installer / préparer** s'arrête après l'installation des outils et **Précontrôler** s'arrête avant le build. **Arrêter** termine la distribution dédiée en cours de commande ; les résultats non exportés restent dans le VHDX.

## Dossiers créés à côté du script

- `downloads/` : médias Quartus conservés ; cache WSL géré par Microsoft et paquets Linux dans le VHDX.
- `wsl/` : disque virtuel persistant, checkout GitHub vérifié, outils Linux et builds isolés. Ne pas déplacer le VHDX manuellement.
- `neoossc/` : cache Git du dépôt privé si cloné avec Git Windows (clonage sans checkout ; checkout compilable côté Linux).
- `sources-n3/` : sources privées n3 à restaurer uniquement si cette cible est sélectionnée.
- `tools/` : précontrôle Python extrait du script.
- `logs/` : journaux Windows par exécution.
- `reports/` : host.json (commit, blobs, sous-modules et firmware choisi), précontrôle, build.json, logs FPGA et rapports TimeQuest/placement-routage, y compris en cas d'échec lorsque WSL reste accessible.
- `candidates/` : export uniquement si build.json indique le firmware réellement sélectionné, bon FPGA, démarrage émulé réussi, marges non négatives et SHA-256 du BIN concordant.
- `bench-settings.json` : chemins locaux, dernier choix de cible (informatif) et nombre de jobs, sans identifiants ni acceptation de licence persistée.

## Qualification et limites

Tests locaux : 16 tests réussis, dont un vrai clonage Git de dépôts de test avec sous-modules imbriqués utilisant des URL SSH réécrites vers des dépôts locaux, et le contrôle de la réécriture HTTPS réelle par Git, réutilisation du cache, détection d'une modification du cache, et rejet d'un changement de suffixe. La connexion au dépôt GitHub privé a permis d'inventorier le contenu et les identifiants via l'API ; elle n'a pas fourni un clone de travail dans la session locale (DNS/réseau direct indisponible). Le test de clonage local n'est donc pas un test du compte GitHub sur le PC Windows.

Ni l'installation complète sous Windows ni la compilation FPGA réelle n'ont été exécutées dans l'environnement de développement de ce kit. Le candidat BIN n'est jamais présenté comme un firmware de production. Le contrôle des chemins non contraints et des exceptions SDC, la migration physique depuis 1.12-aud, les profils, le démarrage après coupure et la récupération restent à qualifier. Aucun upload, push ou flash automatique.

## Tests

`py -3 NeoOSSC_Bench.pyw --self-test` (multiplateforme). `python -m unittest -v test_bench` sous Linux avec Git et Bash ; les tests WSL utilisent des simulations de commandes, et le test de clonage local utilise de vrais dépôts de test. Voir `test-results.txt`.

## Références

- https://github.com/nic034/neoossc/tree/4497d5d57caebcef0f679607a3f7fd16b26b4040
- https://github.com/nic034/neoossc/blob/4497d5d57caebcef0f679607a3f7fd16b26b4040/software/sys_controller/inc/firmware.h
- https://github.com/nic034/neoossc/blob/main/firmware/neoossc-v1.22/BUILD.md
- https://learn.microsoft.com/en-us/windows/wsl/basic-commands
- https://www.altera.com/downloads/fpga-development-tools/quartus-prime-lite-edition-design-software-version-24-1-linux
