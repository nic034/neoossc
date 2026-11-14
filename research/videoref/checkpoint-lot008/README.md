# REA Videoref 4K — checkpoint 2026-11-14, lot 008

## Résultat

Reprise de `REA_VIDEOREF_checkpoint_20261114_lot007.zip`, SHA256
`1780bbbe3fd5415f3568400751ac22f36fa8a5fe8578240d0afcffcd99a4dd74`.
Le manifeste parent est valide. Les trois fichiers extraits de
`videoref_196.zip` correspondent exactement à ceux du checkpoint.

Le lot 008 résout les 930 chemins précédemment indéterminés **dans le modèle
logiciel Mistral figé**. Il établit la sémantique des bits de sélecteur à partir
du contrat de l'API, de l'implémentation `inv_get/inv_set`, de l'utilisation
nextpnr et de deux mutations différentielles. Il ne transforme pas cette preuve
logicielle en mesure électrique Cyclone V.

## Sémantique démontrée dans Mistral

Le type `inv_setting_t` est documenté comme un couple « active, default ».
`inv_get()` lit le bit CRAM dans `value` et `inv_set()` écrit le même bit.
Le compilateur de `.bt` transmet directement la valeur des enregistrements
`i` à `inv_set()`. nextpnr utilise cette API pour sélectionner l'inversion
des sorties OE GPIO.

La conclusion limitée au modèle est donc :

- valeur 0 : inverseur programmable inactif ;
- valeur 1 : inverseur programmable actif.

`src/selector_model.c` fournit le port C portable correspondant :
`sortie = entrée XOR selector_active`, avec contrôle strict des valeurs.

## Inventaire des chemins configurés

Chaque variante possède exactement 465 chemins concernés. Chaque chemin
traverse un seul sélecteur et chaque sélecteur n'est utilisé que par un de ces
chemins de frontière.

| Classe | CE / A5 | Pro / A7 |
|---|---:|---:|
| GPIO | 310 | 310 |
| HMC | 153 | 153 |
| CTRL | 2 | 2 |
| GOUT | 254 | 254 |
| DCMUX | 211 | 211 |
| Bits configurés à 0 | 465 | 465 |
| Bits configurés à 1 | 0 | 0 |

Le multiensemble des signatures logiques est identique entre A5 et A7, même si
les coordonnées physiques diffèrent.

## Couverture du routage

| État | Lot 007 | Lot 008 |
|---|---:|---:|
| Parité fixe sans sélecteur | 402627 | 402627 |
| Parité configurée via sélecteur | 0 | 930 |
| Indéterminé dans Mistral | 930 | 0 |
| **Total contrôlé** | **403557** | **403557** |

Les 930 nouveaux résultats sont marqués
`configured_known_within_mistral`, jamais « matériel vérifié ». Les 13 nœuds
CE et 9 nœuds Pro dont le driver est inconnu restent répertoriés, mais aucun ne
se trouve sur les chemins de frontière analysés.

## Fixtures différentielles

Une fixture a été créée pour chaque variante sur
`DCMUX.000.002.0000 / CLOCK_CHIPID` :

1. ajout d'un enregistrement `i ... 1` au `.bt` original ;
2. compilation Mistral ;
3. décompilation et vérification de l'enregistrement actif ;
4. comparaison des CRAM décompressées ;
5. recompilation et roundtrip byte-exact.

Dans chaque variante, **un seul bit de données CRAM** change à la coordonnée
attendue. Les autres changements de la trame sont uniquement les champs
d'intégrité recalculés : 23 bits CE, 29 bits Pro. Les RBF mutés passent les
contrôles CRC/EDCRC et leur roundtrip est exact.

Ces bitstreams sont des fixtures de laboratoire logiciel. Ils n'ont pas été
chargés sur matériel et ne doivent pas être utilisés comme firmware.

## Validation

- 403557 chemins vérifiés ;
- 930 sélecteurs utilisés inventoriés ;
- deux fixtures différentielles à un bit de données ;
- modèle C testé exhaustivement pour les quatre couples entrée/sélecteur ;
- roundtrips originaux et mutés byte-exacts ;
- **50 tests réussis**, aucune régression.

Reproduction :

```sh
python3 src/route_polarity.py
python3 src/audit_selector_semantics.py
python3 src/build_selector_fixtures.py /chemin/vers/mistral-cv
python3 -m unittest discover -s tests -v
python3 src/validate_lot008.py
```

## Limites

La couverture complète des chemins dans Mistral ne constitue pas une
reconstruction complète du firmware. La polarité et la permutation des entrées
LUT ne sont toujours pas établies par une fixture indépendante. Les registres,
resets, enables, horloges et frontières temporelles ne sont pas composés.

Aucune fonction vidéo, synchronisation, scaler, masque CRT ou interface n'est
encore identifiée. Aucun C/Verilog applicatif original n'a été récupéré. Le
payload `videorefup.bin` reste opaque et son architecture CPU ou son éventuel
chiffrement ne sont pas établis.

Le modèle et le niveau de raisonnement demandés par Nicolas ne sont pas
confirmés par l'environnement. Aucun flash et aucune publication externe n'ont
été effectués.
