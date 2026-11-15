# NeoOSSC v0.21 — recherche contrôlée des blocs M9K CPU manquants

**15 novembre 2026.** Référence : OSSC Classic Bitfunx PCB 1.8, firmware
stock **1.12-aud**, CPU zero-riscy **RV32EMC** intégré dans EP4CE15E22C8.

## Déclencheur

Le dernier replay indépendant des **trois blocs de RAM v0.19** avec le registre
EPCQ2 RDID déverrouillé a retiré **1 958 instructions**, puis s'est arrêté à
`PC=0x14966` (lecture d'une instruction non chargée). Avant correctif EPCQ,
le même jeu de données reproduit **1 903 instructions**, arrêt à `0x103EE`.
Ce résultat n'est **pas** une qualification de l'intégration du monofichier
et ne doit pas être assimilé à un démarrage officiel réussi.

Le nouveau point d'arrêt se trouve dans la seconde plage de code manquante :
`0x14000–0x15FFF`, soit l'index de mot **601** et le demi-mot haut à `+2`.

## Inventaire des banques connu *sans nouvelle extraction*

À partir des trois cartes JSON v0.19 du dépôt :

| Bloc CPU | M9K physiques déjà attribués |
|---|---|
| `0x10000..0x11fff` | `20,21,26,27,32,44,46,51` |
| `0x16000..0x17fff` | `2,16,22,38,42,45,48,54` |
| `0x18000..0x19fff` | `6,24,25,28,30,35,40,49` |

**32 M9K restent non attribués** :
`0,1,3,4,5,7,8,9,10,11,12,13,14,15,17,18,19,23,29,31,33,34,36,37,39,41,43,47,50,52,53,55`.
Ils ne sont **pas tous nécessairement** des banques CPU correspondant aux
16 Kio manquants : une attribution par déduction de leurs numéros serait fausse.

## Implémentation du nouveau lot

`research/ep4ce15_m9k/solve_missing.py` utilise **uniquement la bibliothèque
standard Python 3**. Il opère en lecture seule à partir des fichiers déjà
conservés dans GitHub :

- `validation/m9k_v19/calibration/physical_bits.u32le.xz`
- `validation/m9k_v19/calibration/zero_polarity.bits.xz`
- `validation/m9k_v19/calibration/report.json`
- `validation/jic_v18/extracted/partial_configuration_crc_region.bin.xz`
- `validation/m9k_v19/candidate_results.json` et les deux autres `*_map.json`
- les trois `*.bin` du checkpoint v0.19.

L'outil vérifie **l'identité EP4CE15**, la géométrie SP4×2048, les 16 sondes
indépendantes, les 458752 positions M9K, l'intégrité SHA256 des fichiers,
ainsi que la reproduction **octet pour octet** de chaque bloc v0.19. Une
carte incomplète, une polarité corrompue ou un bloc divergent sont des erreurs.

L'outil produit un inventaire JSON des 32 banques non attribuées : empreinte,
entropie et 9 nibbles physiques autour du mot 601. Ce rapport seul ne produit
**aucune image CPU**, aucun binaire flashable et aucune écriture matérielle.

### Commandes

Dans un clone du dépôt comportant les données v0.19 :

```sh
python research/ep4ce15_m9k/solve_missing.py --repo . --output validation/m9k_v21/inventory.json
python -m unittest discover -s tests/m9k_missing -p 'test_*.py' -v
```

Si une référence indépendante est obtenue (assemblage source officiel 1.12,
trace d'instruction recoupée, etc.), préparer **deux fichiers de 8192 octets** :
`oracle.bin` et `oracle.mask.bin`. Dans le second fichier, chaque **bit à 1**
désigne un bit effectivement connu à cette position, chaque **bit à 0** une
information inconnue. Ne pas générer `oracle` en recopiant le candidat M9K
qu'on cherche ensuite à vérifier : cela constituerait une preuve circulaire.

```sh
python research/ep4ce15_m9k/solve_missing.py \
  --repo . --output validation/m9k_v21/with_oracle.json \
  --oracle /chemin/oracle.bin --oracle-mask /chemin/oracle.mask.bin
```

Le code compare chaque plan de bits à toutes les banques non attribuées.
La génération d'un nouveau bloc n'est autorisée que si **les 32 plans sont
identifiés sans ambiguïté**, chaque plan a **au moins 64 mots authentifiés**
et les 32 origines physiques sont distinctes. Le fichier émis porte dans son
nom les 16 premiers caractères de son SHA256. Sa provenance est explicitement
celle de l'oracle fourni, **pas une preuve d'authenticité officielle**.

## Tests exécutés localement

**6/6 PASS** en utilisant des données synthétiques : carte physique mélangée
et polarités, doublons, contrôles de forme, métadonnées, décompression XZ
bornée, reconstruction contrôlée d'un groupe de 8 banques, refus en l'absence
d'oracle, contrôle anticorruption du conteneur, et test d'intégration synthétique
56 banques/458752 positions. Le test intégral sur les fichiers réels v0.19
**n'a pas été effectué** dans cette session : les fichiers binaires privés
compressés sont lisibles via GitHub mais ne sont pas montés dans l'environnement
d'exécution local, et le JIC de la bibliothèque n'est pas matérialisable.

## Références consultées

- [OSSC officiel 1.12, source épinglée](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536)
- [Cyclone_CRAM_Mapper](https://github.com/14sea/Cyclone_CRAM_Mapper) :
  méthodes de sondes M9K et de reconstruction ; cartes EP4CE6/10 **non
  transférables directement** aux sites de l'EP4CE15.
- [v0.19, preuve de calibration du PCB cible](BANC_V19_M9K_CHECKPOINT.md).

**Statut strict :** `RAM_14000_UNRESOLVED`, `FW112_BOOTED=false`,
`FULL_FPGA_HDMI=false`, `flash_permission=false`, `NOT_QUALIFIED`.