# Plan de reprise — lot 009, 2026-11-14

## Dernier état vérifié

- Les 403557 chemins de frontière sont déterminés dans le modèle Mistral figé :
  402627 à polarité fixe et 930 via un sélecteur configuré à zéro.
- Un moteur C LUT4 bidirectionnel couvre les 768 combinaisons de permutation,
  inversion d'entrée et polarité de sortie sans en choisir une arbitrairement.
- Les tables basses des `LUT_MASK` sont indexées en 66 classes CE et 78 classes
  Pro ; 60 classes sont communes.
- L'absence de Quartus dans l'environnement et les `TODO` explicites de nextpnr
  empêchent toujours de qualifier une convention de vérité matérielle.

## Prochain lot utile

1. Obtenir ou produire une fixture Quartus Cyclone V indépendante contenant au
   moins deux LUT4 asymétriques, avec fonction source, placement et ports connus.
   Ne jamais utiliser un RBF de fixture sur le matériel sans instruction.
2. Comparer son masque extrait aux 768 hypothèses et exiger une solution unique
   ou documenter exactement l'ensemble résiduel. Valider source → masque et
   masque → 16 vecteurs.
3. Résoudre ensuite séparément le chemin de sortie `comb_out/NLUT`, puis les
   modes E_0, D_E et D_F. Ne pas extrapoler aux MLAB/LUTRAM.
4. Utiliser les formes canoniques du lot 009 pour chercher des LUT homologues
   entre A5 et A7, puis rattacher uniquement celles dont les ports et le routage
   configuré ont une provenance complète.
5. Composer un premier cône combinatoire en C : entrée de frontière → routage →
   LUT → sélection de sortie → frontière. Propager toute hypothèse non résolue.
6. Ajouter registres, resets, enables et domaines d'horloge seulement après la
   parité combinatoire. Maintenir des tests séparés combinatoires/séquentiels.
7. En parallèle, poursuivre `videorefup.bin` par comparaison inter-versions si une
   autre version authentique devient disponible. L'entropie élevée ne démontre
   ni chiffrement ni architecture.

## Contraintes permanentes

- Distinguer extraction, netlist dérivée, reconstruction fonctionnelle et
  récupération du source original.
- « Couvert dans Mistral » ne signifie pas « vérifié sur Cyclone V ».
- Une classe canonique LUT est un index sous hypothèses, pas une fonction vidéo.
- Aucun C/Verilog applicatif original ni matériel cible compatible n'est validé.
- Ne déclarer SOL / raisonnement très élevé actif que si l'environnement
  l'atteste explicitement.
- Aucun flash et aucune publication externe sans instruction explicite.

Prochain checkpoint : `REA_VIDEOREF_checkpoint_YYYYMMDD_lot010.zip`.
