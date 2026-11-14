# VIDEOREF A05 — intégration du codec de masques MLAB au banc REA

Le calcul de `nextpnr_lab.cc::compute_lut_mask()` inverse les 64 bits du masque,
puis permute les bits dans les MLAB. Cette étape porte son inverse en Python
et en C, avec un chemin aller permettant de vérifier le roundtrip exact.
Les routines sont dérivées du logiciel nextpnr figé, pas de code applicatif
C original du Videoref. Elles restent exclues du projet Quartus OSSC.

Le masque MLAB brut du registre étudié est `0000000000000504`. Son inverse
algébrique dans la représentation du writer est `ffffffffffeeffef` ; le chemin
aller retrouve exactement le masque brut. Ce résultat n'est pas à lui seul
une table de vérité aux ports physiques ni un algorithme vidéo.

## Pourquoi la fonction n'est pas encore raccordable au firmware

La cellule réelle utilise TMODE=D_E et BMODE=C_E. Le chemin LUT5 simple émis
par le writer nextpnr est E_0/E_1. Notre garde refuse donc d'évaluer la cellule
réelle à partir de cette seule hypothèse. Le writer contient aussi des TODOs
sur l'inversion des entrées et de la sortie : le roundtrip algébrique ne lève
pas ces inconnues matérielles.

La reconstruction doit composer les LUT internes et les sélecteurs propres à
D_E/C_E, résoudre les polarités par une référence indépendante et traiter le
reset du registre. Ensuite seulement son comportement peut être confronté à
une fonction vidéo identifiée. `integration_allowed` reste faux.

## Contrôles effectués

Quatre tests passent :

- les 64 bits de base constituent une permutation bijective et correspondent
  au C++ de référence compilé directement depuis l'archive nextpnr ;
- 4096 masques pseudo-aléatoires, plus les extrêmes et le masque réel,
  concordent entre Python, C et C++ et reviennent exactement à leur valeur ;
- le masque réel est normalisé et le mode non pris en charge reste rejeté ;
- les entrées Python invalides sont rejetées.

Le C portable est compilé en C11 strict. Le C++ oracle reprend la table et la
fonction originales, sans réécriture de leur algorithme. Cela teste le portage
du codec logiciel ; le rôle vidéo et l'équivalence matérielle restent inconnus.

```sh
python3 research/videoref/a05/analyze_a05.py /chemin/REA_VIDEOREF \
 research/videoref/a04/write_control.json research/videoref/a05/result.json
python3 research/videoref/a05/test_a05.py /chemin/REA_VIDEOREF \
 research/videoref/a04/write_control.json
```

Le code firmware reste celui du lot 3. Les résultats de ses tests précédents
sont conservés dans le checkpoint ; ils ne sont pas présentés comme une
nouvelle exécution dans ce lot d'analyse. Aucun commit ni push. Aucun binaire
flashable, aucun nouvel effet VIDEOREF intégré au FPGA OSSC.
