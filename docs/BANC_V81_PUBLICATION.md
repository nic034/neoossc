# Banc OSSC v8.1 — publication du 15 novembre 2026

Intégration demandée par Nicolas dans `nic034/neoossc`, sur la base de
`NeoOSSC_v81_RTL_execute_20261115.zip`. Les 55 empreintes du manifeste de
livraison ont été vérifiées avant intégration. Les autres travaux du dépôt,
dont le lot REA VIDEOREF 010 et le banc hôte distinct, sont conservés.

## Tests réexécutés avant publication

- `python tests/nios2_virtual/run_all.py` : cinq suites PASS (CPU/MMIO,
  multifirmware A/B, qualification, pipeline vidéo modélisé et génération RTL).
- `python tests/nios2_virtual/test_rtl_execution.py` avec Verilator 5.48.0 :
  trois scénarios AES NTSC/PAL et MVS NTSC, 645120 échantillons RGB comparés,
  zéro écart et trois corruptions de pixels rejetées.
- Rapports sous `validation/nios2_virtual/` et `validation/rtl_frontend/`.

## Utilisation

Lancer `tools/neoossc_nios2_bench.pyw` pour l'interface graphique. Les exemples
sous `examples/` sont des programmes Nios II synthétiques. Une image de mise
à jour `.bin` OSSC contient la configuration FPGA ; son chargement ne signifie
pas que le firmware CPU s'exécute. Le vrai boot 1.12 reste à réaliser.

Pour le test RTL, installer `verilator==5.48.0` et disposer de C++/make.
Le workflow GitHub teste les modèles sur Windows/Linux et le RTL sous Linux.
La réussite distante, le double-clic et l'interface Windows restent à vérifier.

## Limites et prochaine étape

Verdict : `RTL_EXECUTED_UNQUALIFIED`, `flash_permission=false`.
Le firmware stock 1.12 ne démarre pas ; FPGA complet, scanconverter, mémoires
de ligne, ADC analogique et HDMI/TMDS ne sont pas émulés par ce lot.
Le comptage vtotal 263/311 pour 264/312 lignes injectées et l'initialisation
à zéro deux états nécessitent un oracle de synchronisation indépendant.
La priorité P1 reste une image CPU Nios II authentifiée et son démarrage.

Les VCD/CSV volumineux et aperçus du checkpoint original restent dans
[l'archive complète](https://chatgpt.com/library?file_id=libfile_b39fe064a6a881918f6c0689003bf325&account_id=personal).
Les tests RTL les régénèrent ; les rapports légers sont suivis dans Git.
