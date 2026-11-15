# NeoOSSC v0.26 — audit « source d'abord » et moteur CPU externe

**Cible :** OSSC Classic Bitfunx PCB 1.8, firmware stock 1.12-aud, CPU PULPino zero-riscy RV32EMC, Cyclone IV EP4CE15.  **État : NOT_QUALIFIED**.

## Règle de développement

Avant toute nouvelle routine de simulation, rechercher dans l'ordre :

1. Code exact de la révision OSSC 1.12 (préférence absolue, pin SHA Git).
2. RTL source des IP originales / fournisseurs et périphériques utilisés.
3. Émulateur existant avec licence compatible et API vérifiée.
4. Adaptation minimale / encapsulation avec tests d'oracles indépendants.
5. Nouveau code seulement si aucune source adaptée n'existe, en inscrivant les recherches négatives et la raison de l'écart.

Ne jamais remplacer arbitrairement des données initiales M9K manquantes par des zéros, des instructions reconstruites sans preuve ou un faux écran « menu firmware ».

## Sources réutilisables vérifiées

| Fonction | Source | Licence / disponibilité | Résultat | Choix |
|---|---|---|---|---|
| Firmware OSSC 1.12, menu, coprocesseur, OSD/scanconverter, HAL | [marqs85/ossc@429b0f7](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536) | GPL-3.0-or-later / fichiers sous-licence | Contient code C et RTL source v1.12 | **Réutiliser** ; surtout pas confondre avec sources v1.22 du projet |
| PULPino zero-riscy | [pulp-platform/pulpino](https://github.com/pulp-platform/pulpino) | Licence par sous-module ; contrôle requis | IP RV32E/M/C RTL + benches ModelSim/Verilator ; simulateur de SoC non remplaçable par un simple CPU | **Référence matérielle** |
| Moteur Python + Rust programmable | [vladimirmitnovitskiy/MRVE32](https://github.com/vladimirmitnovitskiy/MRVE32) | Apache-2.0, PyPI `mrve32==0.1.1` (3 nov. 2026) | VM RV32IMAC, `Emulator()`, `map_device`, `step`, `instret`, Windows x64 | **Moteur différentiel optionnel** v0.26 |
| Décodage RISC-V | [s-holst/tinyrv](https://github.com/s-holst/tinyrv) | MIT | RISC-V C/M + décodeur depuis Python et test de conformité | Prochain oracle pour décodage, pas de duplication |
| Contrôleur I²C | [trondd/oc-i2c](https://github.com/trondd/oc-i2c) | À vérifier par fichier IP individuel | Modèle Verilog/VHDL OpenCores I²C et état interne | Réutiliser dans banc RTL de périphériques |
| Mémoire FPGA EP4CE15 | Décodeur existant [`research/ep4ce15_m9k`](../research/ep4ce15_m9k) + [Cyclone_CRAM_Mapper](https://github.com/14sea/Cyclone_CRAM_Mapper) | Vérifier licences de chaque source | Calibration 56 banques dans la v0.19, 24 Kio reconnus, 16 Kio inconnus | Continuer la preuve de provenance, ne jamais extrapoler EP4CE6/10 à EP4CE15 sans mesures |

## Intégration concrète — v0.26

Le seul code nouveau de ce lot est **l'adaptateur OSSC ↔ API publique MRVE32** : il n'inclut ni décodeur RISC-V ni boucle de traitement vidéo. L'API publique et la version officielle sont épinglées, et le moteur n'est téléchargé qu'avec l'autorisation explicite dans la GUI.

- CPU : `mrve32.Emulator` est un **deuxième moteur** indépendant et ne remplace pas le moteur logiciel expérimental actuel.
- Machine : le petit RAM natif de MRVE32 est placé à `0xF0000000` afin de ne pas recouvrir les vraies fenêtres OSSC. RAM invitée `0x10000..0x1A3FF`, MMIO `0x20000..0x2FFFF`, XIP `0x800000..0x9FFFFF` sont pilotés par l'objet `Ossc112Bus` existant.
- Provenance : avant chaque instruction, l'adaptateur vérifie la présence des 2/4 octets dans `bus.loaded` en passant par `bus.read(...,fetch=True)`. Les portions `0x12000..0x15FFF` restent inaccessibles.
- ISA : filtre pré-exécution **RV32E ≤ x15** ; rejet de l'extension A et de F/D. Un trap du modèle RV32IMAC est signalé comme non comparable, pas maquillé en succès.
- Périphériques : tous les accès mémoire invités passent par les mêmes interfaces de lecture et d'écriture Avalon. Les CSR EPCQ2 restent seulement les modèles préalablement établis et le flash reste en lecture seule.
- Régression : exécuté indépendamment sur un checkpoint M9K frais, le résultat est comparé au moteur interne à nombre d'instructions égal, et doit atteindre **1958 instructions / PC `0x14966`** avant de se bloquer, faute d'instruction authentifiée. L'arrivée à cette adresse n'est **pas** un boot complet.

### Windows (aucun CLI obligatoire)

Conserver le fichier unique `tools/neoossc_riscv_bench.pyw` ; double-cliquer, charger **M9K 1.12** (F6), puis cliquer **MRVE32 SOURCE**. L'extension externe optionnelle est installée via `pip` **uniquement après confirmation** si absente. Elle ne modifie pas le micrologiciel OSSC ni le modèle de mémoire.

### Linux / test différentiel automatique

```sh
python -m pip install mrve32==0.1.1
python tools/neoossc_riscv_bench.pyw --mrve32-crosscheck
python -m unittest discover -s tests/mrve32_bridge -v
```

Un code sortie 0 exige le même PC et nombre d'instructions que le moteur déjà présent, y compris exactement le point d'arrêt du checkpoint. Tout écart est une **régression ou une divergence à analyser**, pas une permission de flashage.

## Vérification réellement effectuée

- **13 tests locaux** de l'adaptateur, sur substitut d'API MRVE32 sans roue native téléchargée : refus ISA RV32I/RV32A, contrôles RAM/flash, appareil mappé, comparaison indépendante abstraite, faux succès rejeté, budgets.
- **La vraie roue Rust MRVE32 n'est pas installée dans l'environnement de développement de ce lot.** Les tests locaux ne prouvent donc ni sa compatibilité binaire Windows ni le replay de 1958 instructions avec ce moteur externe.
- **La GUI réelle Windows n'a pas été testée par double clic** et le workflow Actions du dépôt était bloqué en amont du code au dernier état observé.
- Aucun redémarrage complet de v1.12, simulation FPGA/ADC/HDMI complète ou qualification matérielle ne peut être revendiqué.

## Étapes suivantes

1. Exécuter le vrai moteur `mrve32==0.1.1` sur la plateforme Windows et obtenir un compte rendu signé par SHA256 du script et des trois blocs connus.
2. Si les traces divergent : analyser la première différence CPU/CSR/exception, puis comparer au RTL **zero-riscy** original et au décodeur **tinyRV**.
3. Reprendre la reconstruction authentifiée du programme à `0x14966` sans substituer un binaire recompilé au vrai programme.
4. Seulement ensuite relier les RTL OSD/scanconverter et périphériques analogiques aux entrées émulées ; le front-end HDMI n'est pas « complet » pour autant.

**`FW112_BOOTED=false` · `FPGA_ADC_HDMI_COMPLETE=false` · `NOT_QUALIFIED` · `flash_permission=false`.**
