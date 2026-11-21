# Videoref 4K 1.9.6 — lot 022

Extraire le lot à la racine de `REA_VIDEOREF` après le lot 021.
Il relie les sorties de cinq M10K aux entrées du banc DSP, en
remplaçant les niveaux injectés directement par des données lues
depuis les mémoires. Le fichier `src/run_video_dsp_lot021.py` est
mis à jour pour échantillonner les entrées mémoire avant un front.

## Configuration relue

| Variante | M10K suivies | Entrées de DSP alimentées |
| --- | --- | --- |
| CE | `M10K.062.016`, `M10K.062.017` | 16 |
| Pro | `M10K.049.018`, `M10K.049.019`, `M10K.049.020` | 16 |

Mistral relit 256 mots physiques de 40 bits par bloc. Les 1 280
mots stockés valent tous `ffffffffff`. Le format inversé et
entrelacé d'initialisation issu de nextpnr les décode à zéro.
Le banc conserve les images lues et décodées dans le rapport.
Les 222 liaisons comparées couvrent les adresses, données et
horloges des cinq blocs ainsi que les 32 liaisons vers les DSP.

Les cinq profils Mistral donnent `A_DATA_WIDTH=10`,
`B_DATA_WIDTH=40` et des sorties `REG`. Le banc travaille à la
frontière des opérations logiques. Il reçoit des écritures de
10 bits sur 1 024 adresses et des captures de lecture de 40 bits
sur 256 adresses. Une lecture assemble quatre mots consécutifs de
10 bits, le premier occupant les bits faibles. Le mappage des
40 sorties suit la référence nextpnr. Pour chaque liaison DSP,
l'inversion du conducteur mémoire et celle de la route se
compensent dans le modèle Mistral.

Les adresses et commandes effectives du firmware restent à
reconstituer à partir des ALM et des sélecteurs internes des
M10K. Les démonstrations les fournissent comme stimuli.
L'état des sorties est indéterminé jusqu'à la première capture.
En cas de lecture et d'écriture simultanées dans la même ligne,
le banc signale la collision par une sortie indéterminée puis
conserve l'écriture pour la capture suivante. Le mode électrique
du firmware reste à confirmer.

## Vérifications

- Le banc relit un zéro initial, écrit des valeurs distinctes
  dans les quatre positions d'une ligne et contrôle le mot large.
- Sur CE, une écriture puis une capture sur `M10K.062.017` changent
  immédiatement l'opérande de `DSP.066.017`. Sur Pro, une capture
  sur `M10K.049.018` et un front DSP au même instant font changer
  `DATAIN`. `DSP.054.016` garde l'ancien échantillon jusqu'au front
  d'entrée suivant.
- Les traces CE et Pro couvrent aussi la conservation de la sortie,
  une collision et une récupération à la capture suivante.

Le démarrage complet, le rendu vidéo et le raccordement des
commandes M10K aux horloges et adresses physiques restent à valider.

## Reproduction

```sh
python3 src/audit_m10k_dsp_lot022.py "$mistral_build/mistral-cv" \
  "$mistral_build/frontier-probe" /tmp/m10k_dsp_lot022.json
cmp /tmp/m10k_dsp_lot022.json results/m10k_dsp_lot022.json
python3 src/run_m10k_dsp_lot022.py results ce --demo
python3 src/run_m10k_dsp_lot022.py results pro --demo
python3 -m unittest discover -s tests -v
```

Pour un rejeu personnalisé, passer une liste d'objets `inputs` à
`--stimuli`. Le champ `m10k_transactions` associe le nom d'un
bloc à une écriture `{"write":{"address":2,"data":127}}`, à
une capture `{"read_capture":0}` ou aux deux. Les trente-deux
signaux M10K utilisés par les DSP proviennent du modèle dans le
rejeu du lot 022.

- [Altera, configurations M10K à largeurs mixtes](https://docs.altera.com/r/docs/683375/current/cyclone-v-device-handbook-volume-1-device-interfaces-and-integration/m10k-blocks-mixed-width-configurations)
- [Mistral, sélecteurs et ports M10K](https://prjmistral.readthedocs.io/en/latest/cyclonev_details.html#m10k)
- [nextpnr, initialisation M10K](https://github.com/YosysHQ/nextpnr/blob/15b77f5f42e86b915820261533817de1e902095d/mistral/bitstream.cc#L159-L176)
- [nextpnr, mappage du port de lecture à 40 bits](https://github.com/YosysHQ/nextpnr/blob/15b77f5f42e86b915820261533817de1e902095d/mistral/pack.cc#L484-L490)
