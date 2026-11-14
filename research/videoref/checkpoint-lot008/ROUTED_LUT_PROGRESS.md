# Progression : composition conditionnelle routage → LUT4

Le modèle C `src/routed_lut.c` compose les valeurs de quatre sorties de nœuds de routage avec quatre parités de chemin, puis une table LUT4 interne. Chaque entrée et parité accepte 0, 1 ou inconnu (2). Les sorties possibles sont évaluées sur toutes les adresses compatibles : une valeur connue n'est retournée que si elles donnent toutes la même sortie. Les corrélations entre inconnues ne sont pas représentées ; le résultat est donc conservateur.

`mapping_valid=0` bloque toute conclusion LUT, y compris sur une table constante. Le drapeau 1 est une hypothèse explicitement fournie par l'appelant, pas une validation matérielle. Il reste faux pour les deux fragments VIDEOREF.

L'export lie huit entrées réelles, quatre CE et quatre Pro, aux chemins du lot 008. Les huit parités valent zéro dans Mistral. Le JSON conserve les noms source/destination, lignes CSV et empreintes des preuves. Les sorties de registres à l'origine des chemins restent des entrées externes : aucun état de registre, enable, reset ou horloge n'est simulé. La frontière de sortie reste la sortie LUT4 A interne, avant le mux de sortie.

Validation : compilation C99 stricte avec GCC et quatre tests ; 13122 évaluations couvrent les deux masques réels et les 6561 combinaisons d'états entrée/parité par masque. Un oracle énumère les valeurs binaires compatibles. Les tests contrôlent aussi le blocage par mapping inconnu, les erreurs d'appel et la correspondance de l'export aux preuves originales. Les références volumineuses nécessaires au test d'export restent dans l'archive complète.

Pour reprendre : `python3 src/export_routed_lut.py` relit les preuves de l’archive complète ; `python3 -m unittest discover -s tests -p test_routed_lut.py -v` vérifie le modèle C et les huit liaisons.

Il reste à obtenir la fixture LUT placée et compilée par une chaîne indépendante, puis établir la sémantique du mux de sortie et du registre. Aucun cône applicatif complet ni effet vidéo n'est identifié à ce stade.
