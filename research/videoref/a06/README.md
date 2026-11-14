# VIDEOREF A06 — modèle combinatoire composé et banc A03–A06

Les six tables internes (A/D de 16 bits, B/C/E/F de 8 bits) et les multiplexeurs
du schéma Mistral sont composés dans un modèle Python et C. Il accepte les
quatre modes de TMODE et les quatre de BMODE en chemin LUT, dont D_E/C_E
utilisés par la cellule examinée. Les chemins arithmétiques et séquentiels
restent exclus. Les schémas et leur licence sont conservés sous `reference/`.

## Composition du modèle

TA/TS proviennent de TMODE ; BA/BS de BMODE. Les quatre entrées communes des
mux de sortie sont : LUT A, LUT D, mux B/C sélectionné par TA, mux E/F
sélectionné par BA. Le mux haut est adressé par TS + 2*F0 ; le bas par
BS + 2*F1. Ce modèle explicite les connexions lues dans les schémas.

Le masque utilisé est la représentation normalisée par A05. Le transfert de
cette représentation aux modes physiques réels reste une hypothèse de
reconstruction : il ne lève pas les TODOs de polarité du writer nextpnr.
Les broches dans le modèle ne sont donc pas assimilées sans preuve à des
niveaux électriques mesurés.

Pour le masque normalisé `ffffffffffeeffef` et D_E/C_E, le haut donne :

`A OR B OR D OR E0 OR ((NOT C) AND (NOT F0))`

Si A, B, D et E0 étaient tous zéro, cela deviendrait NOR(C,F0). Ces niveaux
ne sont pas établis pour les entrées sans route identifiée : **ce NOR n'est
pas présenté comme une fonction récupérée**. La version partielle des modèles
énumère les valeurs possibles et garde une sortie inconnue si elles diffèrent.
Les corrélations entre inconnues sont ignorées, donc le résultat est conservateur.

## Désaccord de références sur le registre

Le schéma Mistral étiquette le mux devant FFT0 comme TPKREG0. Le writer
nextpnr utilise explicitement un miroir : FFT0 → TPKREG1. Pour notre cellule,
TPKREG0=1 et TPKREG1=0 :

- branche nextpnr : entrée normale issue de la sortie combinatoire ALM ;
- branche du schéma : entrée normale issue de TEF_SEL, ici E0.

A04 décrivait le chemin suivant nextpnr. A06 rend explicite que ce choix ne
résout pas le désaccord matériel des références. Le nouveau résultat conserve
les deux hypothèses et `register_input_resolved=false`. Une fixture
indépendante doit les départager ; ni une correspondance C/Python ni un
roundtrip de masque ne suffit.

## Tests et banc intégré

Six tests A06 passent :

- E_0/E_1 : 16384 configurations (64 paires de fonctions asymétriques × 256
  vecteurs), comparées au code original get_phys_pin_val compilé en C++ ;
- 65536 évaluations binaires, couvrant les 16 couples de modes, 1024 vecteurs
  dont les retours TF/BF et quatre masques ; concordance C/Python ;
- 1024 vecteurs vérifient la forme algébrique conditionnelle ci-dessus ;
- les deux hypothèses de registre restent distinctes ;
- 512 états partiellement inconnus et des cas dirigés sont comparés ;
- les entrées invalides sont rejetées.

L'oracle nextpnr recoupe le cas simple E_0/E_1 ; les autres modes reposent sur
la transcription des schémas, pas sur un oracle matériel indépendant. Les tests
C/Python vérifient le portage de cette transcription. Ils ne certifient pas
le circuit physique ni un effet vidéo.

Le nouveau lanceur reconstruit et vérifie A03 à A06 depuis le checkpoint :

```sh
python3 tools/run_videoref_rea_bench.py /chemin/REA_VIDEOREF --output /nouveau/dossier/resultats
```

Le dossier de sortie doit être nouveau, afin de ne pas réutiliser des preuves
périmées. Les huit étapes passent (20 tests au total) ; rapport et logs sont
fournis. Le rôle RGB/CRT reste inconnu, le reset et l'état initial ne sont pas
résolus, les polarités ne sont pas qualifiées. `integration_allowed=false`.

Ce lot intègre le nouveau modèle au banc REA. Le firmware OSSC reste celui du
lot 3 : aucun effet VIDEOREF n'est encore raccordé au FPGA. Aucun commit ni push,
aucun binaire flashable. La prochaine preuve nécessaire est une fixture ALM
asymétrique à modes/ports connus, capable aussi de distinguer les deux PKREG.
