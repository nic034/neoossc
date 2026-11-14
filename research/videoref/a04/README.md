# VIDEOREF A04 — décodage du registre de commande d'écriture

Cette étape poursuit A03 sur `MLAB.047.042.8:FFT0`, source commune de WREN
pour les six mémoires Pro retenues en A03, puis une septième identifiée ici. Elle ajoute un décodeur à la chaîne d'analyse et au
banc REA, sans modifier le firmware OSSC tant que le rôle vidéo est inconnu.

## Résultat et piège de numérotation

Les sources nextpnr figées décrivent les sorties FFT0, FFT1, FFB0, FFB1 dans
cet ordre, mais leurs bits PKREG correspondent à **TPKREG1, TPKREG0, BPKREG1,
BPKREG0**. Le code indique explicitement ce miroir. Il est donc incorrect
d'utiliser TPKREG0 pour déduire l'entrée normale du registre à FFT0.

Pour notre cellule :

| Sélection | Valeur relue | Conséquence limitée au modèle |
|---|---|---|
| TDFF0 | REG | FFT0 sélectionne une sortie de registre |
| TPKREG1 | 0 | Entrée normale issue de la sortie combinatoire ALM |
| TPKREG0 | 1 | Concerne FFT1, pas FFT0 |
| TCLK_SEL | CLK0 | Sélection locale d'horloge 0 |
| CLKA_SEL / CLK0_SEL | CLKI0 / CLKA | CLK0 provient de CLKIN.0 |
| CLK0_INV | 0 | Pas d'inversion dans cette sélection locale |
| EN0_EN | 0 | Contrôle d'enable désactivé dans le modèle |
| TSCLR_DIS | 1 | Clear synchrone désactivé pour cette paire |
| TSLOAD_EN | 0 | Load synchrone désactivé pour cette paire |
| TCLR_SEL / ACLR0_SEL | 0 / ACLR0 | Chemin de clear asynchrone sélectionné |

Le clear asynchrone n'a pas de route entrante identifiée à cette frontière.
Cela **ne prouve pas** qu'il est inactif ou qu'il vaut une constante connue.
L'état initial et la logique combinatoire ALM d'entrée restent inconnus.
Le masque brut 0x504 ne constitue pas à lui seul cette logique complète.

Les booléens `b+`/`b-` du format Mistral indiquent des valeurs par défaut,
pas une règle d'inversion des bits. `bmux_b_read()` retourne la valeur brute
et un indicateur séparé d'égalité au défaut. La référence primaire est
archivée sous `reference/`, avec sa licence.

## Connexions recoupées

Le registre reçoit CLKIN.0 depuis `CMUXVG.042.081.0:CLKOUT`. Les deux CLKIN de
chacune des sept mémoires concernées reçoivent le même net nommé : quatorze routes
ont été relues. Cette identité de net n'est ni une mesure de fréquence, ni
une preuve d'identité des sélections/inversions internes aux mémoires.
Les sept routes WREN sont également conservées avec leurs lignes d'origine.

La septième banque, `M10K.076.042`, partage les huit mêmes sources ADDRB.
Elle a 16 broches DATAAOUT utilisées, desservant 32 routes, et aucune
DATABOUT utilisée, ce qui
l'excluait de la présélection A02 orientée vers les sorties du port B.
Son rôle applicatif reste inconnu ; elle ne doit pas être exclue de la
reconstruction de ce groupe sur ce seul critère géométrique.

## Validation

- 61 champs cellule/globaux relus dans 139 bits de trames CRAM ;
- les 27 champs de cellule concordent avec la CSV du checkpoint ;
- 12 champs explicites concordent avec les lignes BT ;
- miroir des quatre PKREG recoupé au code nextpnr ;
- contrôle des routes brutes registre/mémoires et de la reproduction ;
- six tests réussis, ResourceWarning traité comme erreur.

Les fichiers du checkpoint sont vérifiés par SHA256. Les valeurs omises dans
le BT sont relues dans les bits ; elles ne sont pas supposées égales au défaut.
Ces preuves sont internes aux sources Mistral/nextpnr figées, sans mesure
indépendante du matériel.

```sh
python3 research/videoref/a04/decode_write_control.py /chemin/REA_VIDEOREF \
 research/videoref/a04/write_control.json
python3 -W error::ResourceWarning research/videoref/a04/test_a04.py \
 /chemin/REA_VIDEOREF research/videoref/a04/write_control.json
```

## Décision d'intégration

Le nouveau décodeur et ses contrôles sont intégrés au **banc REA**. Aucun effet
vidéo Videoref n'est ajouté au FPGA : `controls_complete=false`,
`video_role=unknown`, `integration_allowed=false`.

Il faut maintenant reconstruire la fonction ALM complète d'entrée et ses
polarités, qualifier le clear asynchrone et l'état initial, puis relier les
écritures des sept mémoires à un chemin RGB/CRT identifié. Un oracle fonctionnel
indépendant et sa comparaison à l'adaptation précéderont tout raccordement
au firmware. Le code firmware reste celui du lot 3 ; ses résultats et limites
de validation ne changent pas. Aucun commit ni push n'est effectué.
