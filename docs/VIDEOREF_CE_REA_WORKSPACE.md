# Atelier de rétroanalyse VIDEOREF CE

## Environnement remis en service

L'archive CE 1.9.6 fournie par Nicolas est analysée hors ligne. Le banc
[`videoref_ce_workspace.py`](../tools/videoref_ce_workspace.py) vérifie son SHA-256,
extrait la netlist textuelle et le RTL partiel, compile `ce_trace` en C++17,
reconstruit la netlist depuis le C++ et recompile son RBF avec Mistral. Les
fichiers volumineux restent dans un dossier de travail choisi par l'appelant.
Le script n'exécute pas le firmware VIDEOREF.

Dans cet environnement, Mistral Cyclone V est déjà construit depuis le commit
`de01f8ed2fc654c8035c9c36c4672fe071ed0045`. Python 3 et `g++` sont
disponibles. L'espace libre du système de fichiers `/workspace` est très
réduit ; `/dev/shm` accueille les extractions. Le serveur MCP de REA n'est
pas connecté à cette session. Ce contrôle statique ne dépend pas de REA,
de Ghidra, de Binwalk ni d'un appareil Videoref.

Rejeu réalisé ici :

```sh
python3 tools/videoref_ce_workspace.py \
  --archive /workspace/attachments/52c0ae06-0bb9-4b94-b13a-203a5cb9c0f4/videoref_ce_cpp_source.zip \
  --mistral /workspace/scratch/ossc-lab-compat/videoref-mistral-build/mistral-cv \
  --workdir /dev/shm/neo-line2x/videoref-ce-rea/repro \
  --newer-rbf /workspace/scratch/ossc-lab-compat/videoref-wide-compare/videorefce_199300.rbf \
  --bench-archive /workspace/VIDEOREF-CE-196-phase-synchro-banc.zip
```

Le [rapport JSON](../research/videoref/analysis/ce_workspace_audit_196_199300.json)
conserve les empreintes et les comptes de la passe. Les entrées exactes sont
identifiées par leur SHA-256 ; une autre archive doit faire l'objet d'un audit
séparé.

## Résultats contrôlés

Le CE 1.9.6 expose 849 579 enregistrements C++, dont 438 922 routes,
410 359 réglages et 296 inversions. `ce_trace` réémet `ce.bt` exactement.
La compilation Mistral produit le RBF de SHA-256
`6cbfc2814343f9b8fbc7ba3b0a308dff37b366313f54f081c4af076c52b8925a`,
égal à la référence déjà utilisée dans les lots de recherche. C'est une
validation du **décodage de configuration**, pas une validation du RTL partiel
ni de la fonction vidéo sur matériel.

Le RBF CE 1.99.30 s'ouvre avec le même modèle Mistral `5CEFA5F23C8`,
mais son aller-retour change l'empreinte et la taille : 2 951 640 octets en
entrée, 2 951 624 octets en sortie. La commande directe `cycle` de Mistral
change elle aussi son empreinte. Il ne faut donc pas traiter cette
décompilation comme une représentation exhaustive du RBF plus récent.

La tranche phase/synchro définie par le [banc CE précédent](VIDEOREF_CE_PHASE_SYNC_REVIEW.md)
touche 58 sites physiques dans l'export 1.9.6. Dans ces mêmes coordonnées,
seulement 10 des 208 couples de routes de la tranche se retrouvent dans
l'export 1.99.30. Les réglages aux mêmes coordonnées se recoupent davantage,
mais ces correspondances ne démontrent pas que les cellules remplissent la
même fonction après placement. Il faut retrouver la tranche par **signature
logique** avant de comparer les algorithmes entre versions.

La voie CE isolée précédemment mesure une position horizontale, accumule un
score de transitions et choisit une référence de capture. Le décodage de sa
mémoire, de ses DSP et des valeurs réellement commandées par le contrôleur
reste incomplet. Le [lot 023](../research/videoref/checkpoint-lot023/README_LOT023.md)
laisse six entrées D CE ouvertes, regroupées dans trois cellules :
`LAB.051.023.4`, `LAB.051.023.5` et `LAB.061.018.7`. Les six registres
partagent le front descendant de `CMUXHG.000.008.0:CLKOUT`. Les deux sorties
de la dernière cellule ont en plus un validateur provenant de
`MLAB.055.020.8:FFB1`. Ces liens sont enregistrés dans le rapport du lot ;
la fonction combinatoire qui alimente D demande encore un modèle des retours
locaux des LUT `F_0/F_1`.

Aucun nouveau comportement « Wide Tolerance », « Slow Lock »
ou auto-phase utilisable par NeoOSSC n'est établi par cette passe. La prochaine
étape ciblée est de suivre la sortie du sélecteur de capture et les six
entrées D CE encore ouvertes dans le lot 023, puis de trouver les registres de
commande correspondants. Une modification NeoOSSC attendra ce lien et un
banc de comportement différentiel.

Les exports FPGA et le RTL partiel sont des données d'analyse. Leur traduction
ne fournit ni le C d'origine du contrôleur ni la correspondance garantie des
broches du boîtier CE.
