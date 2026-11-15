# Publication du checkpoint REA VIDEOREF — lot 010

Import du 15 novembre 2026, demandé par Nicolas, depuis l'archive exacte
`REA_VIDEOREF_checkpoint_20261115_lot010.zip` (173013709 octets).

SHA-256 : `e58ada24ad1e1c9bdca99cb39ec62b06c389822a6d58fddd9af7b60dbc2b6512`.

[Archive complète](https://chatgpt.com/library?file_id=libfile_5bc64884f7708191950bf7e97ae4ba49&account_id=personal) — accès au compte propriétaire requis.

## Contenu publié

Les 69 fichiers du checkpoint conservés ici comprennent toutes les
sources `src/`, tous les tests `tests/`, le README et le plan originaux,
les rapports des lots 009/010, les catalogues d'hypothèses LUT4,
les correspondances A5/A7 et leurs provenances, les journaux et manifestes.
`IMPORT_MANIFEST.json` inventorie les fichiers inclus et omis, avec taille et SHA-256.
Les copies sont identiques aux fichiers de l'archive ; les anciens lots du dépôt sont préservés.

Les firmwares, bases IR SQLite, références amont et données volumineuses restent
dans l'archive complète. `SHA256SUMS` décrit cette archive complète, **pas** ce
sous-ensemble Git. Pour exécuter l'ensemble des tests, extraire l'archive et installer
ses dépendances (`requirements.txt`, GCC/G++). Les chemins relatifs des tests
ne fonctionnent pas avec ce seul sous-ensemble.

## Vérification de publication

- Archive ZIP contrôlée et manifeste original : 286 entrées SHA-256 valides.
- Suite complète réexécutée : voir `publication_checks/tests.log`.
- Validation lot 010 réexécutée : voir `publication_checks/validate_lot010.json`.
- Les fichiers de publication sont comparés à l'archive octet par octet.
- `GIT_SHA256SUMS` couvre uniquement les fichiers de ce répertoire dans Git,
  à l'exception de lui-même.

## Portée

11 couples structurels un-à-un et 2 groupes ambigus ; 768 conventions LUT
restent modélisées sans sélectionner arbitrairement une convention matérielle.
Ces candidats ne prouvent aucune équivalence de netlist ou fonction vidéo.
Aucun firmware NeoOSSC ni binaire flashable n'est modifié par cet import.
Le portage applicatif reste suspendu conformément à la feuille de route du banc.

Le README et le PLAN du checkpoint sont des documents historiques conservés
sans retouche : leur phrase indiquant l'absence de publication décrit l'état
antérieur à cet import GitHub. Ce fichier consigne la publication actuelle.
