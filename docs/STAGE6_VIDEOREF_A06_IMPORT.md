# Import du stage 6 — VIDEOREF A06, firmware 1.12 (14 novembre 2026)

## Source et branche

Archive reçue : `NeoOSSC_fw112_stage6_VIDEOREF_A06(1).zip`.
Manifeste source : `research/fw112/stage6/manifest.json`.
Dépot antérieur : `nic034/neoossc`, branche `main`, commit
`ebf034bc958d18b7acd3d34a0e6493151b934fc5`.
Le travail porte sur la **source officielle 1.12**
`429b0f720178f98e96b7ab63ff79934ed6026536`.
La racine NeoOSSC actuelle est cependant basée sur une source **1.22 de
développement** : ne pas y appliquer le patch 1.12 directement.

## Contenu importé

- `research/videoref/a03` : topologie mémoire et liens d'adressage,
  `topology.json`, scripts et tests ;
- `research/videoref/a04` : décodage des commandes d'écriture et relevés
  des registres ;
- `research/videoref/a05` : codec de masques MLAB Python/C et oracle de
  comparaison `nextpnr` ;
- `research/videoref/a06` : composition combinatoire des LUT A/B/C/D/E/F
  Python/C, états inconnus et hypothèses de multiplexage ;
- `tools/run_videoref_rea_bench.py` : orchestration A03–A06 et sorties de tests ;
- `tests/fw112_port`, `docs/FW112_*`, `validation/*` : bancs et résultats
  fournis dans le stage ;
- `research/fw112/stage6/fw112-backport-cumulative.patch` : patch cumulatif
  cible **uniquement** marqs85/ossc v1.12, pas la racine 1.22 ;
- `docs/OSSC_VIRTUAL_BENCH.md`, `tools/neoossc_virtual_bench.pyw` :
  préparation parallèle du banc graphique de simulation hôte.

Le texte complet reçu est conservé dans `docs/STAGE6_VIDEOREF_A06.md`.
Le fichier `SHA256SUMS` original utilise les chemins internes de l'archive ;
sa vérification s'effectue sur l'archive extraite telle que reçue, sans
renommer les entrées. Les 64 empreintes du stage ont été revérifiées à l'import.

## Résultats et limites

Le stage **déclare** 8 étapes réussies, 20 tests (A03–A06) ; leurs logs
sont conservés. Le sous-ensemble A06 doit être recoupé avec les sources du
checkpoint VIDEOREF lot008 pour rejouer l'oracle C++ original.
`TPKREG0`/`TPKREG1` présente une contradiction encore ouverte entre les
schémas Mistral et l'écriture nextpnr. Les polarités électriques et la fonction
vidéo ne sont pas identifiées. Le modèle ne justifie aucun traitement
Videoref réutilisable dans l'OSSC pour l'instant.

La validation du firmware 1.12 modifié ne comprend **ni** boot CPU/FPGA,
**ni** timing Quartus, **ni** AES analogique, **ni** procédure de récupération
sans JTAG. Ne pas publier de binaire flashable. Conserver `AGENTS.md` et
`docs/OSSC18_FW112_COMPATIBILITY.md` comme règles bloquantes.
