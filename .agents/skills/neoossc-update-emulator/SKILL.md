---
name: neoossc-update-emulator
description: "Mettre à jour, tester et préparer la livraison de l’émulateur NeoOSSC. À utiliser pour le lanceur Windows monofichier, la performance des moteurs, le chargement des BIN, le contrôle SD, le LCD ou l’OSD, les entrées simulées et les outils de régression."
---

# Mettre à jour l’émulateur NeoOSSC

1. Lire `AGENTS.md`, le README et le banc concerné. Relever le commit de départ et conserver les changements de travail existants.
2. Vérifier si le changement concerne le lanceur `NeoOSSC_Windows11.pyw` ou ses sources embarquées. Extraire le bundle dans une copie de travail avec `python NeoOSSC_Windows11.pyw --extract-sources dossier` pour modifier les modules embarqués. Régénérer le ZIP intégré, son Base85 et `PAYLOAD_SHA256` si ces modules changent. Actualiser `RTL_SOURCE_ID` si la source que cet identifiant suit change. Réextraire le lanceur final et vérifier les fichiers et licences embarqués.
3. Conserver le contrat du lanceur. Le BIN SD complet FPGA et CPU est l’entrée normale. Un custom 1.22 utilise le moteur rapide. Une fixture CPU NEOSIM1 exige le mode explicite `--banc-cpu`. Le moteur précis traite le chemin RTL pris en charge par le banc. L’interface injecte un signal RGBS bleu ou vert pour les scénarios Neo Geo. La mire d’acquisition fait partie du firmware.
4. Selon les changements, vérifier le démarrage, les menus, les contrôles de zoom et les indicateurs au banc. Utiliser `python tools/neoossc_qa.py bugs --output validation-local/bugs` et `python tools/neoossc_qa.py performance --output validation-local/performance`. Pour comparer une optimisation, conserver le même BIN, le même signal, le même scénario, la même machine et le même moteur. Mesurer la cadence observée et indiquer si le rythme est plafonné ou libre. Signaler séparément les essais Windows natifs et les mesures matérielles effectivement réalisés.
5. Tester `--verifier-rom` sur un BIN de référence et sur des cas invalides. Vérifier `--verifier-installation fichier.bin --pcb classic-1.8 --firmware-installe 1.12` lorsque le chargement, les diagnostics ou la documentation SD sont touchés. Le verdict de simulation et celui du fichier SD sont deux résultats indépendants. Ne les utiliser pour qualifier le flashage physique qu’avec la procédure de compilation et de validation du projet.
6. Mettre à jour les parties du README et les commandes qui ont changé. Préserver `PORTAGE_RT4K.md`, les sources de recherche et les tests associés lors d’un nettoyage. Vérifier les livrables finaux et publier les changements seulement lorsque Nicolas l’a demandé.
