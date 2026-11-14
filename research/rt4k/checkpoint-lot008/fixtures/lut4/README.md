# Fixture LUT4 : protocole expérimental

`lut_fixture.v` décrit quatre fonctions combinatoires synthétiques. Pour chaque sortie, x[0] est le bit de poids faible de l'index de la table. Ce fichier n'impose ni placement ni implémentation LUT physique : la synthèse peut optimiser, partager ou réorganiser les fonctions. La présence d'une fonction à un seul bit rend cette possibilité particulièrement probable.

Pour obtenir une preuve exploitable : utiliser un outil Quartus adapté au composant Cyclone V, relever version, cible, contraintes, sources et empreintes ; identifier dans le netlist après placement les cellules, broches et masques réellement associés ; vérifier indépendamment la conservation de chaque fonction et de sa correspondance. Un placement ou une cellule différente peut avoir une convention différente. Ne pas combiner les mesures à moins d'avoir vérifié indépendamment une convention commune. La simulation seule ne démontre pas l'encodage physique.

L'analyseur `src/lut_observations.py observations.json` accepte le format suivant, à remplacer par des mesures traçables :

```json
{"common_mapping_confirmed": true, "observations": [
  {"fixture": 0, "raw_mask": "6996", "provenance": "exemple synthétique, non mesuré"}
]}
```

Le résultat est conditionnel : unique parmi les 768 hypothèses modélisées, ambigu ou incohérent. Une solution unique ne démontre ni l'exhaustivité du modèle ni la validité des mesures. En cas d'incohérence, le processus retourne le code 2. Ne jamais déclarer les exemples synthétiques comme des observations matérielles.

Dans cet environnement, Quartus et les simulateurs Verilog usuels n'étaient pas disponibles : aucune compilation du circuit, aucun placement ni test sur carte n'a été effectué.
