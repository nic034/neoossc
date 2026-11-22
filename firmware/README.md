# Firmwares OSSC Classic PCB 1.8

## OSSC Classic 1.22-aud officiel

Les liens pointent vers les fichiers originaux de la [dernière release officielle](https://github.com/marqs85/ossc/releases/tag/v1.22).

| Fichier | Utilisation | SHA-256 |
| --- | --- | --- |
| [ossc_1.22-aud.bin](https://github.com/marqs85/ossc/releases/download/v1.22/ossc_1.22-aud.bin) | Émulateur et mise à jour officielle selon la version installée | `69bf03c86ba873c90a5ebcdbef104bd7707253351f03d42ffd925463fb9d5d76` |
| [ossc_1.22-aud.jic](https://github.com/marqs85/ossc/releases/download/v1.22/ossc_1.22-aud.jic) | Émulateur et programmation par JTAG | `ca500e4fe1f99543ddeb5cb929fdb87154495bc2653560c8ba203c0491fd11e0` |

Le [lanceur Python](../NeoOSSC_Windows11.pyw) télécharge le BIN officiel automatiquement et vérifie son SHA-256. Les deux fichiers sont acceptés par le sélecteur de ROM.

Pour une carte livrée en 1.12, consultez les [instructions de mise à jour OSSC](https://junkerhq.net/xrgb/index.php/OSSC#Firmware_update) et le [dossier Bitfunx 1.8 / firmware 1.12](../docs/BITFUNX_18_FW112_VALIDATION.md). La méthode FAT32/exFAT avec un dossier `fw` s’applique lorsque le firmware installé est déjà en 1.20 ou plus récent. La [référence officielle 1.12-aud](http://www.infocult.com/m/ossc/fw/v1-series/ossc_1.12-aud.bin) reste disponible auprès de l’amont.

## NeoOSSC 1.22n3 expérimental

Téléchargez [NeoOSSC_1.22n3_simulation.bin](neoossc-v1.22/NeoOSSC_1.22n3_simulation.bin), puis chargez-le dans le lanceur avec **Choisir la ROM**. Cette image RISC-V est réservée à la simulation en mode rapide.

Le [port Neo Geo et son mini banc](neoossc-v1.22/README.md) reposent sur les [sources OSSC v1.22](https://github.com/marqs85/ossc/tree/v1.22). La qualification sur Bitfunx PCB 1.8 reste ouverte, y compris le passage depuis 1.12 et la récupération.
