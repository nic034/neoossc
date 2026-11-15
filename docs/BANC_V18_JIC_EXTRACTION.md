# Banc v0.18 — analyse JIC et région de configuration vérifiée

15 novembre 2026. Modifications locales, sans commit/push. Le fichier fourni
reste inchangé. Aucun programmateur, JTAG ou périphérique physique utilisé.

## Résultats mesurés

| Élément | Résultat |
|---|---|
| JIC fourni | 2097376 octets ; signature JIC et 8 enregistrements TLV |
| SHA256 JIC | `a27fc59ab1ee188176d38814b7b696d99722201c898049020917f721bef078bd` |
| Cible déclarée | EP4CE15, EPCS16 |
| Outil déclaré | Quartus Prime Programmer 23.1std.1 Build 993 |
| CRC du conteneur | `e22b`, conforme ; CRC-16/IBM-SDLC |
| Zone flash | Offset fichier **0x9e**, longueur **0x200000** (2 Mio) |
| SHA256 zone flash | `24bc5404a8f86503d9beb36188e887f56debd8af2852dd1e101c6a12c32d3421` |
| Référence officielle | 322817 octets ; CRC en-tête et charge conformes |
| SHA256 référence | `c469d3f519b76eea2c6ca994087891a0e5bff22e99be5f1e20642f88bdf8f481` |
| Comparaison charge FPGA | **322302/322305 octets identiques** |
| Région décodée contrôlée | **501330 octets**, soit **1966 trames de 255 octets** |
| SHA256 région | `94270639adb8715d4a89f2df362947020ac6943b7cd0725c0a6bd592b7522d25` |
| Image CPU / boot complet | **NON obtenus** |

Le CRC du JIC est un contrôle d'intégrité, pas une preuve d'origine du fichier
ni de compatibilité avec la carte physique de Nicolas.

## Comparaison avec la release 1.12-aud

La référence a été acquise sur
<http://www.infocult.com/m/ossc/fw/v1-series/ossc_1.12-aud.bin> et comparée à
l'empreinte épinglée existante. Les erreurs HTTP initiales ont été suivies
d'une acquisition HTTP réussie ; les octets acquis passent les deux CRC.

La charge commence à l'offset 0x200 du fichier updater. Les seules différences
dans sa comparaison avec le début de zone flash JIC sont :

| Offset dans la charge | Offset fichier JIC | JIC | Référence |
|---|---|---|---|
| 0x29 | 0xc7 | f2 | fa |
| 0x49 | 0xe7 | 4d | 49 |
| 0x4a | 0xe8 | f9 | 99 |

Après 0x80, les octets sont identiques jusqu'à la fin de la charge comparée.
Le reste de la zone flash est entièrement à ff. La signification des trois
octets différents n'est pas attribuée sans preuve ; ils ne sont pas modifiés.
La longueur du préfixe exporté est empruntée à la référence, pas déduite du JIC.

## Décompression : ce qui est prouvé

Le `ossc.cof` officiel épinglé active `compress_bitstream=1`. Une réimplémentation
du schéma sparse-nibble décrit par le code de Mistral a été expérimentée sur
les charges JIC et updater. Deux points de départ, **32 et 287**, sont testés
sur chacune des deux charges. Ces points de départ sont des hypothèses
d'exploration, pas une spécification du début de flux Cyclone IV.

Un balayage à CRC glissant cherche les trames consécutives de taille 255.
Chaque trame retenue est ensuite revérifiée directement : CRC réfléchi
polynôme 0xa001, état initial 0xfe54, résidu 0 après les 255 octets.

| Entrée | Départ décodeur | Début région dans sortie candidate | Trames valides |
|---|---|---|---|
| Updater officiel | 32 | 20358 | 1966 |
| Updater officiel | 287 | 20144 | 1966 |
| JIC fourni | 32 | 20358 | 1966 |
| JIC fourni | 287 | 20144 | 1966 |

Les **quatre régions sont identiques octet par octet**, avec l'empreinte indiquée
plus haut. Les préfixes et queues des sorties candidates ne sont pas validés.
Il ne s'agit donc **pas** d'une conversion complète en RBF non compressé.
Les CRC valident les données de ces trames ; ils ne prouvent pas leur association
aux cellules RAM, leur ordre logique ou l'exécution du firmware.

## Programme RISC-V : blocage restant

Les contenus M9K ne sont pas encore reconstruits dans l'ordre logique
`0x10000..0x1a3ff`. Le projet Cyclone_CRAM_Mapper fournit des formules calibrées
pour EP4CE6/10 et certains modes/sites. Il indique explicitement des divergences
sur d'autres sites. Ses offsets ne sont donc pas transposés à EP4CE15.

Un essai exploratoire du motif connu des vecteurs (31 NOP 32 bits puis sauts)
avec un arrangement M9K 4x2048 inspiré de ce codec n'a donné aucun candidat.
Cet échec réfute uniquement cet arrangement simple, pas la présence du programme.
Il ne fournit aucun octet de RAM exploitable par le CPU.

Prochaine étape : établir la géométrie et l'affectation des M9K EP4CE15 à partir
de probes Quartus reproductibles, d'artefacts de placement officiels ou d'une
autre référence indépendante. Le couple `.sof`/netlist/rapport de placement
d'une construction correspondante serait plus informatif qu'un second JIC.
La voie de reconstruction ELF compacte v0.17 reste disponible ; les deux voies
doivent conserver des niveaux de provenance distincts.

## Utilisation

Le monofichier accepte le JIC via le sélecteur local : **inspection seulement**.
Allumer le banc avec un JIC ne lance pas le CPU. L'analyse détaillée est séparée :

```bash
python tools/analyze_ossc_jic.py /chemin/ossc_1.12-aud.jic --reference-bin /chemin/ossc_1.12-aud.bin --output /chemin/analyse
python tools/neoossc_riscv_bench.pyw --self-test
python tests/riscv_startup/run_tests.py
```

Les sorties `flash_record.bin`, `config_prefix_reference_length.rbf` et
`partial_configuration_crc_region.bin` sont des **données de recherche**,
pas des images CPU, ni des mises à jour qualifiées pour flashage.

## Sources consultées

- [OSSC v1.12 / ossc.cof](https://github.com/marqs85/ossc/blob/429b0f720178f98e96b7ab63ff79934ed6026536/ossc.cof) : EPCS16, EP4CE15, compression activée.
- [debit / bitstream_header.c](https://github.com/djn3m0/debit/blob/0f7c25a062a1b08bbab8876d67c3250207641c2c/altera/bitstream_header.c) : TLV little-endian et contrôle CRC du conteneur SOF, recoupés ici avec le JIC fourni.
- [Mistral / cv-files.cc](https://github.com/Ravenslofty/mistral/blob/de01f8ed2fc654c8035c9c36c4672fe071ed0045/libmistral/cv-files.cc) : algorithme sparse-nibble Cyclone V, utilisé comme hypothèse puis contrôlé par CRC sur une région de ce Cyclone IV.
- [Cyclone_CRAM_Mapper / bitstream.py](https://github.com/14sea/Cyclone_CRAM_Mapper/blob/221f790286eda0bb47e03080c6f7ab0e72377bb6/fuzz/bitstream.py) : CRC des trames EP4CE6 ; taille de trame EP4CE15 déterminée séparément par balayage, sans reprendre les offsets EP4CE6.
- [Cyclone_CRAM_Mapper / m9k_init_basis.py](https://github.com/14sea/Cyclone_CRAM_Mapper/blob/221f790286eda0bb47e03080c6f7ab0e72377bb6/fuzz/m9k_init_basis.py) : modes M9K et limites de calibration par site.
- [Manuel Cyclone IV Intel](https://cdrdv2-public.intel.com/653974/cyclone4-handbook.pdf) : configuration, décompression et mémoires M9K.
- [Tutoriel Delta Island fourni](https://www.delta-island.com/forum/viewtopic.php?t=5242) : procédure de mise à jour/récupération JIC avec Quartus et USB Blaster. Les téléchargements sont cachés hors connexion ; aucune procédure d'extraction RAM dans la partie accessible. Aucune connexion ni action matérielle effectuée.

## Validation et limites

**64/64 autotests locaux**, plus non-régression de la sonde compilée v0.17
(154 instructions, deux relectures identiques) et analyse du JIC réel.
Tests négatifs : corruption CRC, taille/troncature, doublons TLV, FPGA incompatible,
limite de décompression, mutation d'une trame et recherche de région sans preuve.
Compilation Python vérifiée. GUI et Windows non exécutés dans ce lot ; CI distante
non vérifiée. Aucun nouveau boot complet, oracle ISA, pipeline vidéo ou test matériel.

Statut : `CONFIG_REGION_CRC_VERIFIED_CPU_EXTRACTION_BLOCKED`, `NOT_QUALIFIED`,
`flash_permission=false`.
