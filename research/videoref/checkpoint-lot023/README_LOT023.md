# Videoref 4K 1.9.6 — lot 023

Extraire ce delta à la racine de `REA_VIDEOREF` après le lot 022.
Il raccorde les adresses des cinq M10K aux sorties de registres
repérées dans les bitstreams CE et Pro. Le banc utilise ces adresses
pour les opérations mémoire du lot 022 et poursuit le calcul
jusqu'aux DSP.

| Variante | Registres d'adresse | D issu du routage ou d'une LUT5 | D à fournir | Sélecteur d'horloge `OFF` |
| --- | ---: | ---: | ---: | ---: |
| CE | 18 | 8 | 6 | 4 |
| Pro | 18 | 9 | 2 | 7 |

Les deux bus logiques sont communs aux blocs d'une même variante.
Les bits de poids faible commencent sur `ADDRA.2` et `ADDRB.4`,
selon la convention d'adressage nextpnr pour les largeurs employées.
Le rapport conserve les 90 liaisons d'adresse et les deux
`CLKIN` par bloc. Il relève en plus les liaisons d'entrée et
d'horloge des registres. L'audit a comparé 131 liaisons distinctes
aux exports exécutés sur les RBF d'origine.

Le modèle suit les sélecteurs d'horloge des deux moitiés d'ALM,
les validateurs locaux audités et la remise à zéro asynchrone
à la frontière `ACLR.0`. Les 25 registres avec horloge active
comprennent 17 déclenchements sur front montant et 8 sur front
descendant. Un registre sélectionné à `OFF` conserve son état
dans le modèle jusqu'à une remise à zéro. Les huit entrées D
restantes correspondent à des configurations de LUT avec
rétroaction interne dont la fonction reste à relever.

Les accès mémoire prennent l'adresse d'avant le front lorsque
l'accès et la mise à jour des registres d'adresse coïncident.
Une adresse d'écriture indéterminée fait rejeter la commande.
Une lecture à adresse indéterminée produit une sortie
indéterminée. Le rapport de rejeu expose les bits connus des
adresses avant et après chaque événement.

Les démonstrations génèrent une transition du bus d'écriture
de 0 à 2 via un registre réellement routé, écrivent à l'adresse 2
et capturent la ligne 0. Les traces vérifient le changement
du produit DSP immédiatement sur CE puis au front DSP suivant
sur Pro. Les tests ciblés couvrent aussi la lecture à une
adresse qui passe de 0 à 1 pendant un front descendant, le
maintien si le validateur est désactivé et le rejet d'une
écriture à adresse indéterminée.

Le scénario fournit encore les fronts effectifs des accès
mémoire et les données de 10 bits à écrire. `CLKIN.1`
partage la source d'horloge des DSP suivis sur CE et Pro.
Les sélecteurs internes qui relient les broches `CLKIN.0/1`
aux opérations M10K restent partiellement documentés.
La cadence réelle des accès, le démarrage du firmware et le
rendu vidéo restent à valider.

## Reproduction

Depuis le checkpoint assemblé, utiliser la sonde Mistral
compilée aux lots précédents.

```sh
python3 src/audit_m10k_addresses_lot023.py "$mistral_build/mistral-cv" \
  "$mistral_build/frontier-probe" /tmp/m10k_addresses_lot023.json
cmp /tmp/m10k_addresses_lot023.json results/m10k_addresses_lot023.json
python3 src/run_m10k_addresses_lot023.py results ce --demo
python3 src/run_m10k_addresses_lot023.py results pro --demo
python3 -m unittest discover -s tests -v
```

L'option `--stimuli` prend la liste des objets `inputs` d'une
trace JSON. `address_source_levels` donne les niveaux au départ
des routes, `address_aclr` décrit le niveau logique de reset,
et `address_d_at_register` renseigne les huit entrées D exposées.
`address_clock_edges` associe une source physique à `rising` ou
`falling`. Sur les domaines communs, le champ `rising` du banc
DSP signale également un front montant. Dans `m10k_access`,
chaque bloc accepte `{"read":true}` et/ou `{"write_data":127}`.
Les adresses proviennent du modèle des registres.

- [Mistral, interconnexions et commandes des LAB Cyclone V](https://prjmistral.readthedocs.io/en/latest/cyclonev_details.html#lab)
- [nextpnr, association des bits d'adresse M10K](https://github.com/YosysHQ/nextpnr/blob/15b77f5f42e86b915820261533817de1e902095d/mistral/pack.cc#L418-L433)
- [Altera, ports mémoire M10K à largeurs mixtes](https://docs.altera.com/r/docs/683375/current/cyclone-v-device-handbook-volume-1-device-interfaces-and-integration/m10k-blocks-mixed-width-configurations)
