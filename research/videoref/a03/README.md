# VIDEOREF A03 — commandes et frontières des mémoires candidates

L'analyse poursuit le checkpoint REA lot 008 et les 13 groupes géométriques
retenus par A02. Elle recoupe les connexions directes de 42 blocs M10K, leurs
configurations explicites et la source des commandes d'écriture. Les fichiers
d'entrée sont contrôlés contre SHA256SUMS et ouverts en lecture seule.

| Observation dans le modèle Mistral | CE | Pro |
|---|---:|---:|
| Blocs candidats relus | 18 | 24 |
| B_DATA_WIDTH explicite = 40 | 18 | 24 |
| B_OUTPUT_SEL explicite = REG | 18 | 24 |
| Blocs avec deux CLKIN routés | 18 | 24 |
| Blocs avec WREN routé parmi ces candidats | 0 | 6 |

Les ports de données de sortie utilisés comptent généralement 20 broches
sur chaque port, et 10 pour un bloc de chaque variante. Cela ne convertit
pas la largeur physique configurée en format applicatif ni en canal couleur.

Dans Pro, six banques partageant les huit sources ADDRB ont aussi une même
source WREN.0 et ENABLE : **MLAB.047.042.8:FFT0**. La relecture de la CSV donne
TDFF0=0 (REG dans le modèle), TPKREG0=1, TEF_SEL=0 (E) et TCLK_SEL=1 (CLK0).
Le nom FFT0 désigne ici un chemin de registre sélectionné ; il ne permet pas
à lui seul d'appliquer le masque brut 0x504 comme commande combinatoire.
La sémantique complète de l'entrée du registre reste à reconstruire.

Les sélections de clock sont des noms locaux et les routes CLKIN des noms de
nets. Ni fréquence, ni équivalence de domaines, ni activité temporelle de
WREN n'est déduite. L'absence de WREN routé en CE n'est pas une preuve
qu'aucune écriture ne se produit : contrôles implicites et chemins internes
restent à étudier.

## Qualification avant intégration

Aucun de ces blocs n'est encore identifié comme gamma, masque CRT, scanlines,
cadrage ou filtre. Leur contenu initial reste celui inventorié en A02 ; aucun
contenu de RAM d'exécution n'est disponible. L'audit conserve donc
`integration_allowed=false` et les fonctions vidéo identifiées à une liste
vide. Aucun de ces blocs n'est ajouté au firmware OSSC.

Cette étape évite notamment d'assimiler les groupes de trois banques partageant
un adressage à trois tables gamma RGB indépendantes sans preuve.

## Validation et reprise

Quatre tests passent : 5240 enregistrements de connexions/configuration sont
recoupés aux lignes brutes des BT/frontiers, les champs du contrôle d'écriture
sont recoupés à la CSV, une fausse source d'adresse est rejetée et le statut
non qualifié est vérifié. Ces contrôles valident la transcription du modèle
logiciel figé, pas l'équivalence électrique du Cyclone V.

Depuis la racine NeoOSSC, avec l'archive complète du checkpoint disponible :

```sh
python3 research/videoref/a03/audit_memory_topology.py /chemin/REA_VIDEOREF \
 research/videoref/memory/shared_address_groups.json research/videoref/a03/topology.json
python3 -W error::ResourceWarning research/videoref/a03/test_a03.py \
 /chemin/REA_VIDEOREF research/videoref/a03/topology.json
```

Prochaine frontière utile : reconstruire la sélection d'entrée, l'enable,
le reset et l'horloge du registre MLAB.047.042.8:FFT0, puis les écritures des
six banques qu'il commande ; remonter et descendre les données jusqu'à une
interface vidéo identifiée. Toute inconnue doit rester explicite. Une fois
le comportement complet et le lien RGBS/CRT établis, produire un oracle et
comparer l'adaptation OSSC avant raccordement au firmware.
