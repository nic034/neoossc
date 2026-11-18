# NeoOSSC — règle de publication GitHub et preuve d'avancement

Date de mise en place : 18 novembre 2026.
Dépôt de référence : `nic034/neoossc`, branche `main`.

## Obligation de chaque lot de développement

Chaque modification effective du banc doit être publiée sur GitHub **pendant
le même échange utilisateur**, et non annoncée comme un travail futur.

1. **Repartir du HEAD `main` effectivement relu.** Identifier les sources
   déjà disponibles dans le dépôt et dans la révision officielle épinglée
   `marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536`.
2. **Conserver les preuves.** Nouveau code + tests de non-régression +
   référence/version exacte des sources. Ne pas substituer un test
   synthétique à l'exécution du HDL/firmware cible.
3. **Commit de chaque lot utile sur `main`.** Vérifier l'identifiant du commit
   retourné par GitHub, puis vérifier le HEAD actuel et relire les fichiers
   modifiés si nécessaire. Tout refus d'écriture doit être signalé.
4. **Mettre à jour `README.md` et `docs/ROADMAP_BANC_OSSC_18_FW112.md`
   au minimum à chaque changement d'état fonctionnel.** Noter précisément
   les tâches réalisées, les tests réellement exécutés et les blocages.
5. **Vérifier les jobs Actions.** Un job en `failure` avant attribution de
   runner (`runner_id=0`, `steps=[]`) n'est **ni un PASS ni un FAIL du
   programme testé**. Tout test CI non exécuté reste à réaliser.
6. **Respecter les frontières de version.** Les modules
   `reference112/rtl/` sont les octets du stock 1.12, contrôlés par
   Git blob SHA. Les fichiers `rtl/` plus récents, avec fonctions NeoOSSC,
   n'ont pas le droit de servir de preuve de compatibilité stock 1.12.
7. **Aucun flashage** ni autorisation de flash sans preuves indépendantes :
   CPU stock exécuté, 16 Kio M9K manquants reconnus, FPGA/TVP7002/IT6613
   validés, non-régression, puis qualification matérielle.

## État de reprise mesurable

- CPU stock v1.12 : trois blocs candidats M9K de 8 Kio disponibles ;
  bloc `0x12000..0x13fff` et bloc `0x14000..0x15fff` non authentifiés,
  `PC=0x14966` point de blocage connu.
- Convertisseur HEX stock : formats de mot/adressage vérifiés sur cas
  synthétiques ; aucun ELF ou HEX stock **indépendant** certifiant les octets
  manquants.
- FPGA : pont RTL stock 1.12 TVP7002 → scanconverter → broches parallèles
  IT6613 écrit ; **aucun PASS de simulation intégrée Verilator confirmé**.
- Correction de provenance : le banc Icarus indépendant
  `validation/rtl_frontend/tvp_frontend_rtl_smoke.sv` et son job GitHub
  sont eux aussi alignés sur `reference112/rtl/tvp7002_frontend.v`.
- Acquisition ADC analogique RGBS/CSYNC Neo Geo AES, mémoire vidéo fidèle,
  HDMI IT6613 et TMDS physique : **non qualifiés**.
- État global : `FW112_BOOTED=false`, `NOT_QUALIFIED`,
  `flash_permission=false`.

## Prochaine séquence contrôlée

P0. Identifier un ELF/HEX CPU officiel 1.12 indépendant ; vérifier les deux
ancres M9K physiques, rétablir les 16 Kio authentiques et franchir
`PC=0x14966`.

P1. Exécuter Verilator et Icarus sur les modules **pinnés stock 1.12** ;
enregistrer logs + latences RGB/HS/VS/DE. Poursuivre avec le linebuffer
Cyclone IV réellement simulé (au lieu du stub).

P2. Ajouter le TVP7002 analogique/séparateur CSYNC et des acquisitions AES
mesurées ; valider ensuite le pilotage IT6613, l'EDID et les timings TMDS.

À chaque reprise : **contrôler HEAD → coder/tester → commiter → documenter
sur GitHub → recontrôler HEAD**, sans inventer un statut de validation.

## Cadence de réponse et mise à jour GitHub

À **chaque réponse d'avancement du projet**, vérifier et mettre à jour
le dépôt **avant l'envoi de la réponse** : code/test si modifié, état
`README.md`, feuille de route, dernier SHA, résultat réel des tests.
Ne pas fabriquer de commit vide ; si aucun fichier n'a changé, relire
le HEAD et indiquer explicitement qu'aucun nouveau commit n'est requis.
Le dépôt GitHub constitue le checkpoint officiel entre conversations.
