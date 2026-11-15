# Banc v8.2 — contrôles du chargement CPU

Le chargeur ELF Nios II exige maintenant une instruction complète de quatre
octets au point d'entrée, dans les données du fichier d'un segment exécutable.
Un point d'entrée en BSS ou dans une instruction tronquée est refusé avant
toute modification de mémoire.

Les segments dont les adresses de chargement et d'exécution diffèrent sont
explicitement refusés : leur prise en charge nécessite un modèle de copie au
démarrage. L'adresse physique nulle conserve le chargement à l'adresse virtuelle.
La version/taille de l'en-tête et l'alignement des segments sont contrôlés.

`tests/nios2_virtual/test_elf_loader.py` couvre deux chargements valides,
l'initialisation BSS et neuf rejets, avec vérification de préservation de RAM,
du masque de provenance et de la flash. Cette suite rejoint les cinq suites
existantes dans `run_all.py`.

Ce lot fiabilise le chargement d'une future image CPU ; il ne fournit pas
l'image authentifiée du firmware 1.12 et ne démontre pas son démarrage.
P1 reste ouvert, ainsi que le modèle de copie LMA/VMA si l'ELF réel le nécessite.
Le frontend RTL n'est pas modifié par ce lot. Aucune qualification de flashage.
