# Banc v8.1 — exécution du frontend officiel OSSC 1.12

Le 15 novembre 2026, le module `tvp7002_frontend.v` original a réellement été compilé puis exécuté sous Verilator, avec trois scénarios numériques de trois trames. Source : marqs85/ossc, commit `429b0f720178f98e96b7ab63ff79934ed6026536`, Git blob `6e99bdb2fb0286a9f591ff9f19a3cc5d7e5a097e`. Le fichier est conservé intact sous `reference112/rtl/`, avec sa licence.

| Scénario | Cycles entrée | Échantillons RGB comparés | Écarts RGB | vtotal observé / lignes injectées |
|---|---:|---:|---:|---:|
| AES NTSC | 304128 | 215040 | 0 | 263 / 264 |
| AES PAL | 359424 | 215040 | 0 | 311 / 312 |
| MVS NTSC | 304128 | 215040 | 0 | 263 / 264 |

Les trois mots SC_CONFIG proviennent de 13 instructions Nios II synthétiques exécutées sur le modèle CPU. Ce n'est pas le firmware stock 1.12. L'oracle RGB indépendant recalcule les pixels de la mire depuis le numéro de cycle et un délai de cinq registres ; il n'utilise pas les coordonnées de sortie pour prédire RGB. Un pixel modifié volontairement provoque l'échec pour chacun des trois scénarios.

Le contrôle des trois trames a révélé la limite de capture v8 à 210000 échantillons : elle tronquait les 215040 pixels actifs attendus. Limite portée à 230000 et vérification du compte exact ajoutée.

## Limites constatées

- Icarus 11.0 refuse les initialisations de tableaux SystemVerilog du source officiel. Aucun source FPGA n'a été modifié pour contourner cela. Le moteur Icarus reste disponible, mais cette combinaison n'est pas qualifiée.
- Verilator est installé via le paquet Python `verilator==5.48.0`, sa bannière de simulation indique 5.49. La compilation nécessite également C++, make et un environnement compatible. Windows natif non testé.
- Verilator utilise ici une initialisation à zéro en logique deux états. Le module officiel déclare `reset_n` mais ne l'utilise pas ; ces essais ne prouvent donc ni les états inconnus d'une simulation quatre états, ni le démarrage matériel.
- `vtotal` ressort à 263/311 pour 264/312 lignes injectées. Au premier essai de deux trames, une mesure transitoire de 1670 a été observée. La convention de comptage et le temps d'acquisition restent à vérifier avec un oracle de synchronisation. Ne pas qualifier ces compteurs par les seuls tests RGB réussis.
- Les CSV contiennent les échantillons actifs ; le VCD conserve les signaux numériques simulés. Aucun oracle complet HS/VS/DE, CDC ou lock n'est encore validé. Verilator peut ignorer le filtrage demandé par `$dumpvars`/`$dumpoff` ; le VCD peut couvrir davantage que la dernière trame.
- Aucun scanconverter, mémoire de ligne, modèle électrique ADC, HDMI TMDS ou FPGA complet n'a été exécuté par ce lot.

## Utilisation et reproduction

L'interface monofichier ajoute un choix Verilator/Icarus dans l'onglet RTL. La sélection et le lancement GUI restent à tester visuellement et sous Windows. La détection ne constitue pas une installation automatique des outils natifs.

Pour la CI et la reproduction développeur :

```sh
python -m pip install verilator==5.48.0
python tests/nios2_virtual/run_all.py
python tests/nios2_virtual/test_rtl_execution.py
```

La deuxième commande exécute les cinq suites existantes. La troisième exige une vraie compilation/exécution RTL ; une dépendance absente est un échec, jamais un succès ignoré. Le workflow Linux dédié est préparé mais n'a pas été lancé à distance.

Les rapports, sources, stimuli, journaux complets de compilation, CSV, aperçus et VCD sont conservés dans `validation/rtl_frontend/`. Le verdict reste `RTL_EXECUTED_UNQUALIFIED`, `timing_oracle_passed=false`, `flash_permission=false`.

Suite : résoudre le comptage de lignes et le démarrage sans initialisation implicite, construire un oracle HS/VS/DE, puis intégrer le scanconverter et les mémoires. P1 (image CPU authentifiée et boot 1.12) demeure ouvert.
