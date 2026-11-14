# Lot 009 — préparation de fixtures LUT4

Un modèle synthétique énumère 768 hypothèses : 24 permutations d'entrées, 16 inversions d'entrées et deux polarités de sortie. Il évalue les tables logiques sur les 16 valeurs d'entrée et conserve toutes les hypothèses compatibles avec des observations fournies.

Les tables 6996, 8e2d, 4b17 et aaaa donnent 768 signatures distinctes dans ce modèle. Les trois premières seules laissent une ambiguïté pour le cas synthétique testé. Cinq tests vérifient l'identité des 65536 tables, les 768 hypothèses, la correspondance bit à bit et les erreurs d'entrée.

Ce résultat prépare un banc, mais ne prouve pas que ces tables seront préservées comme LUT4 uniques par Quartus, ni que les masques extraits correspondront à ce modèle. Il faut une fixture effectivement compilée et placée, relire les masques avec provenance et vérifier les signaux et sorties sur un oracle indépendant. D'autres modes, chemins et polarités peuvent exister. Aucun algorithme vidéo RetroTINK n'est identifié ou porté par ce lot.

Exécution : `python3 -m unittest discover -s tests -p test_lut_fixture_design.py -v`.
