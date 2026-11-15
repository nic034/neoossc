# Plan de reprise — lot 010, 2026-11-15

## Dernier état vérifié

- Les 403557 chemins de frontière restent déterminés dans le modèle Mistral
  figé : 402627 fixes et 930 via un sélecteur configuré.
- Le moteur C LUT4 représente les 768 permutations/polarités possibles et sait
  compter les transformations entre deux tables.
- 575 LUT CE et 988 LUT Pro satisfont le périmètre combinatoire strict du lot.
- 13 empreintes structurelles sont communes : 11 couples un-à-un, deux groupes
  ambigus, au moins 14 emplacements appariables.
- La provenance de chaque réglage et arête des 11 couples est vérifiée.
- Aucun couple n'est encore une preuve de RTL commun ou d'équivalence matérielle.

## Prochain lot utile

1. Étendre les 11 couples stricts à une profondeur supplémentaire : calculer
   une empreinte récursive des producteurs et consommateurs, avec détection de
   cycles et propagation explicite des inconnues.
2. Rejeter un couple dès qu'un port, mode, sélecteur ou domaine séquentiel sort
   du modèle ; ne jamais combler une arête manquante par hypothèse.
3. Chercher si les deux groupes ambigus deviennent univoques à profondeur 2.
   Si ce n'est pas le cas, conserver toutes les alternatives.
4. Pour un couple dont le cône reste purement combinatoire et complet, générer
   un modèle C paramétrique du cône et vérifier exhaustivement ses entrées pour
   chacune des conventions LUT résiduelles compatibles.
5. Résoudre séparément le chemin `comb_out/NLUT`, puis les modes E_0, D_E et D_F
   à l'aide d'une fixture Quartus indépendante lorsqu'elle devient disponible.
6. Ajouter registres, resets, enables et horloges uniquement dans un modèle
   séquentiel distinct, avec tests temporels dédiés.
7. Poursuivre `videorefup.bin` seulement avec des preuves nouvelles, en priorité une
   autre version authentique pour comparaison différentielle.

## Contraintes permanentes

- Extraction, IR/netlist dérivée, reconstruction fonctionnelle et récupération
  du source original ne doivent jamais être confondues.
- Une empreinte unique dans l'abstraction du lot n'est pas une identité RTL.
- « Couvert dans Mistral » ne signifie pas « vérifié sur Cyclone V ».
- Aucun C/Verilog applicatif original ni cible matérielle n'est validé.
- Ne déclarer SOL / raisonnement très élevé actif que si l'environnement
  l'atteste explicitement.
- Aucun flash et aucune publication externe sans instruction explicite.

Prochain checkpoint : `REA_VIDEOREF_checkpoint_YYYYMMDD_lot011.zip`.
