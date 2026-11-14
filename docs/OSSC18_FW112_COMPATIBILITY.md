# Exigence prioritaire : OSSC 1.8 livré en firmware 1.12

Nicolas a commandé un OSSC classique PCB 1.8 avec le firmware 1.12. La compatibilité de mise à niveau depuis cet état est une exigence de livraison, pas seulement un contrôle de format. Cette règle est fixée à la racine dans `AGENTS.md`.

## Références épinglées

- Distribution officielle : http://www.infocult.com/m/ossc/fw/v1-series/ossc_1.12-aud.bin
- Sources 1.12 : https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536 (tag v1.12).
- Base actuelle NeoOSSC : développement 1.22, `8dc29d36bab4878a721fb505837e81309a40a1d1`.
- Documentation de mise à jour : https://junkerhq.net/xrgb/index.php/OSSC#Firmware_update

Les sources 1.12 ont été récupérées et vérifiées par leur commit. `software/sys_controller/ossc/firmware.h` annonce 1.12 et un format de profil 1.12. `ossc/firmware.c` accepte seulement `OSSC`, contrôle les CRC puis copie les données depuis le bloc SD 1 vers l'adresse flash zéro. `memory/flash.h` place les données utilisateur à 0x100000. Ces éléments décrivent le code amont ; ils ne confirment pas les composants exacts de l'exemplaire commandé.

La procédure <=1.12 est une image brute sur microSD ; la procédure >=1.20 avec fichier dans `fw` ne s'applique pas au firmware installé de Nicolas. Le firmware 1.12 ne peut pas sélectionner une image secondaire `OSS2` via son updater. Un emplacement secondaire dans une variante récente ne constitue pas une preuve de secours accessible depuis 1.12.

## Contrôles et état de livraison

Le vérificateur en lecture seule accepte désormais :

```sh
python3 tools/check_update_image.py image.bin --source-firmware 1.12
```

Il rejette `OSS2` pour ce point de départ, rapporte la version du conteneur et le mode de média attendu, et laisse toujours les indicateurs de démarrage, migration des profils, rollback et autorisation de livraison à faux. Il ne lit pas le matériel : la version installée est une déclaration de l'appelant. Il conserve aussi une limite conservatrice du slot primaire, sans prétendre reproduire tous les contrôles de l'updater 1.12.

Huit tests couvrent empaquetage réel, CRC, tailles, suffixes, fins non alignées, frontières flash et contraintes depuis 1.12. Le binaire officiel est réinspecté séparément avec empreinte dans `research/upstream/ossc_1.12_source_baseline.json`.

Avant toute livraison flashable : qualifier la mise à niveau et les adresses réellement écrites depuis l'updater 1.12, vérifier démarrage FPGA/CPU et ressources/timings, définir et vérifier la sauvegarde ou migration des profils, puis tester une procédure de récupération adaptée à l'OSSC 1.8 sans compter sur un JTAG détenu par Nicolas. Une perte d'alimentation pendant l'écriture et un échec de démarrage doivent être étudiés ; aucun rollback automatique n'est établi actuellement.

Il reste à décider, sur preuves, entre reporter les ajouts sur la source officielle 1.12 ou qualifier une migration complète vers une base récente. Les ajouts actuels 1.22 restent expérimentaux jusqu'à cette décision et à la validation. Cette note remplace la portée limitée attribuée à 1.12 dans le lot 005. Aucun firmware expérimental n'est aujourd'hui autorisé à être flashé sur le matériel de Nicolas.
