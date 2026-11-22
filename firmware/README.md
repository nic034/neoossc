# Firmwares OSSC Classic PCB 1.8.x

## Référence matérielle 1.12-aud

- [BIN officiel 1.12-aud](http://www.infocult.com/m/ossc/fw/v1-series/ossc_1.12-aud.bin). SHA-256 attendu `c469d3f519b76eea2c6ca994087891a0e5bff22e99be5f1e20642f88bdf8f481`.
- [JIC officiel 1.12-aud](http://www.infocult.com/m/ossc/fw/v1-series/ossc_1.12-aud.jic). Format destiné au programmateur.
- [Documentation de la série 1.xx](http://www.infocult.com/m/ossc/fw/v1-series/README.txt) et [dossier de validation du Bitfunx 1.8](../docs/BITFUNX_18_FW112_VALIDATION.md).

Si l’OSSC tourne en 1.12, l’updater lit une image brute sur microSD. À partir de 1.20, la procédure officielle utilise le dossier `fw` d’une microSD FAT32 ou exFAT. [Procédure de l’OSSC Classic](https://junkerhq.net/xrgb/index.php/OSSC#Firmware_update).

## Référence du simulateur 1.22-aud

L’émulateur vérifie le [BIN officiel 1.22-aud](https://github.com/marqs85/ossc/releases/download/v1.22/ossc_1.22-aud.bin) avant de lancer le CPU. Le même fichier officiel contient le FPGA et le logiciel. L’outil affiche séparément les résultats du banc CPU et de **Contrôle SD**.

## Firmware NeoOSSC

La cible de production est exclusivement l’OSSC Classic PCB 1.8.x. Une livraison utilisable sur carte comporte un BIN primaire complet et une qualification sur ce matériel, depuis la version installée. La branche custom 1.22n3 est documentée [ici](neoossc-v1.22/README.md). Les fixtures CPU restent dans le banc de développement.
