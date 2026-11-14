# Plan de reprise — lot 008, 2026-11-14

## Dernier état vérifié

Les 403557 chemins de frontière sont maintenant déterminés dans le modèle
Mistral configuré :

- 402627 chemins composés uniquement de drivers à polarité fixe ;
- 930 chemins contenant chacun un inverseur programmable dont le bit CRAM vaut
  zéro dans les deux RBF ;
- aucun chemin de frontière ne reste indéterminé dans ce modèle.

La sémantique active/inactive des sélecteurs est étayée par l'API Mistral, son
implémentation, nextpnr et deux fixtures différentielles. Elle n'est pas encore
validée électriquement. Les RBF originaux et mutés conservent un roundtrip
byte-exact.

## Prochain lot utile

1. Vérifier `SHA256SUMS`, lire `README.md` et conserver la distinction entre
   `fixed_known_within_model` et `configured_known_within_mistral`.
2. Construire une fixture LUT4 asymétrique indépendante avec fonction logique,
   placement, ports et bitstream connus. Utiliser si possible Quartus pour un
   Cyclone V correspondant ; sinon documenter l'absence d'oracle propriétaire
   et préparer les vecteurs sans choisir une hypothèse.
3. Résoudre séparément :
   - permutation des quatre entrées physiques ;
   - inversion éventuelle de chaque entrée ;
   - polarité du masque LUT ;
   - choix comb_out/NLUT et chemin de sortie.
4. Exiger une vérification bidirectionnelle : fonction source → masque extrait,
   puis masque extrait → table de vérité. Tester exhaustivement les 16 vecteurs
   de chaque LUT et inclure au moins deux fonctions non symétriques.
5. Après validation LUT, construire les premiers cônes combinatoires complets
   en C : port → routage configuré → LUT → routage configuré → port. Conserver
   pour chaque étage la provenance des bits et des nœuds.
6. Ajouter ensuite registres, reset, enable et domaines d'horloge. Ne pas
   mélanger parité combinatoire et comportement séquentiel.
7. En parallèle, poursuivre l'analyse du payload `videorefup.bin` par signatures
   d'architecture, tests de compression connus et comparaison avec d'autres
   versions si elles deviennent disponibles. L'entropie élevée seule ne permet
   aucune conclusion.

## Contraintes permanentes

- Bitstream extrait, netlist/routage dérivé, reconstruction fonctionnelle et
  récupération du source original restent quatre niveaux distincts.
- « Couverture complète dans Mistral » ne signifie ni équivalence matérielle ni
  fonction applicative identifiée.
- Toute inconnue non démontrée doit se propager dans les cônes fonctionnels.
- Aucun C/Verilog applicatif original, aucune fonction vidéo et aucune cible
  compatible ne sont encore validés.
- Préférence SOL / raisonnement très élevé : ne la déclarer active que si
  l'environnement l'atteste.
- Aucun flash et aucune publication externe sans instruction explicite.

Prochain checkpoint : `REA_VIDEOREF_checkpoint_YYYYMMDD_lot009.zip`.
