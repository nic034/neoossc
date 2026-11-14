# Source 1.12 — menu et contrôleur couleur/FIR

Le lot 2 ajoute à la racine du menu 1.12 une page « Neo Geo (RAM) » : gamma,
niveaux numériques, adoucissement horizontal et remise à zéro des trois
réglages. Les étiquettes et valeurs tiennent sur seize colonnes. Les trois
sélecteurs restent dans l'intervalle 0–3 du bloc RTL du premier lot.

Les valeurs sont des réglages de session : elles sont initialisées à zéro au
démarrage, restent actives lors du changement de profil et ne sont pas
sauvegardées. Le menu permet de les effacer. Les fichiers `avconfig.h`,
`userdata.c` et `firmware.c` restent identiques à la source officielle 1.12 ;
le test vérifie leurs SHA256. Cela préserve leur format, sans prouver le
comportement d'une sauvegarde matérielle ni la migration d'une autre version.

`neogeo112.h` fournit l'encodage des six bits, le rejet des sélecteurs invalides
et la composition du registre. Les bits 0–25 (dont Lumacode) sont préservés.
Le contrôleur alloue 26–31 aux nouveaux réglages, uniquement si l'entrée est
AV1_RGBs ou AV3_RGBs, progressive, synchronisée, avec Lumacode désactivé.
Les autres entrées et modes reçoivent zéro pour les six bits. Un changement
provoque SC_CONFIG_CHANGE, sans écraser un événement plus prioritaire. Après
application, la demande est acquittée pour éviter des reprogrammations en
boucle. Ce chemin utilise les événements et l'écriture de registre 1.12.

Les tests compilent les véritables tables de menu ajoutées et les instructions
ajoutées au poll/apply du contrôleur, avec des types matériels simulés. Ils
vérifient 20480 combinaisons de sélection et d'état dans chacun des builds
GCC debug ASan/UBSan et optimisé, le raccordement des pointeurs, le reset,
les sélecteurs invalides et la conservation des bits historiques. LeakSanitizer
est désactivé car incompatible avec le traçage de cet environnement ; les
contrôles AddressSanitizer et UndefinedBehaviorSanitizer restent actifs.

```sh
python3 tests/fw112_port/run_host_tests.py --candidate /chemin/fw112-work
VERILATOR='python3 -m verilator' python3 tests/fw112_port/run_tests.py \
 --baseline /chemin/ossc-officiel-1.12 --candidate /chemin/fw112-work
```

Le banc RTL du premier lot est rejoué : 126848 cycles bypass comparés à la
référence et 131072 pixels actifs couleur/FIR, dont 3584 débuts de ligne ou
zone cadrée. Le tampon de lignes est factice et les multiplicateurs LPM sont
modélisés ; aucune acquisition ADC ni sortie HDMI physique n'est simulée.

La navigation complète du menu, le binaire cible et le démarrage ne sont pas
exécutés par le test hôte. La sauvegarde des nouveaux réglages, les nouveaux
masques, le cadrage 320/304 dans le contrôleur 1.12, la qualification des
ressources et timings Quartus, l'acquisition AES et la récupération sans JTAG
restent à faire. Aucun firmware flashable n'est fourni. Nicolas réalise
lui-même les commits ; aucun commit ni push dans ce lot.
