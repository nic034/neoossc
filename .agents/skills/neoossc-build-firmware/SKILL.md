---
name: neoossc-build-firmware
description: "Compiler, empaqueter et qualifier un firmware NeoOSSC pour OSSC Classic PCB 1.8.x. À utiliser pour une demande de BIN de production ou de mise à jour SD, un build Quartus Cyclone IV, un contrôle de migration depuis 1.12-aud ou une qualification de publication."
---

# Compiler le firmware NeoOSSC

1. Lire `AGENTS.md` et [le guide du banc](../../../firmware/neoossc-v1.22/BUILD.md). Identifier la révision et la version installée. La cible du projet est l’OSSC Classic PCB 1.8.x. Le matériel de référence est un Bitfunx 1.8 déclaré en 1.12-aud.
2. Identifier les sources custom exactes, leur base officielle et les révisions des sous-modules récursifs. Garder le diff custom dans le périmètre demandé par Nicolas. Vérifier la disponibilité de Quartus 24.1 avec Cyclone IV et du GCC RISC-V avec Picolibc. Utiliser l’installateur Altera fourni et ses empreintes officielles si les outils manquent.
3. Exécuter `python3 tools/build_custom_firmware.py --sources /chemin/ossc-1.22-custom --quartus-root /chemin/24.1std --verify-boot`. Si le diff privé est séparé, utiliser `--patch` avec le checkout amont. Le banc reconstruit le CPU avec l’archiveur GCC compatible LTO, régénère Qsys et le RBF, contrôle TimeQuest et assemble le BIN primaire à l’offset CPU `0x50000`.
4. Examiner `build.json` et le journal de l’étape en échec. Vérifier l’empreinte et le conteneur, le démarrage et le menu simulés. Pour modifier la chaîne de compilation, utiliser `python3 tests/update_image/test_image.py`, puis lancer une compilation réelle lorsque Quartus est disponible.
5. Garder le BIN comme candidat de banc jusqu’à la qualification de l’installation depuis 1.12-aud, du démarrage à froid, des fonctions Neo Geo, des profils et de la récupération sur matériel identifié. Publier une version de production uniquement après ces contrôles et sur demande de Nicolas. Donner le point bloquant exact si la qualification reste incomplète.
