> **Correction prioritaire du 15 novembre 2026 :** les sources officielles 1.12 utilisent RISC-V/PULPino. L'identification Nios II antérieure était erronée (ancien `system.h`). Le banc Nios II synthétique ne démarre pas cette version. Voir [les preuves et le plan corrigé](docs/OSSC112_CPU_ARCHITECTURE_CORRECTION.md).

# Règles du projet NeoOSSC

## Règle prioritaire : matériel de Nicolas et mise à niveau depuis 1.12

Le matériel commandé par Nicolas est un **OSSC classique PCB 1.8 livré avec le firmware 1.12**. Chaque travail de portage, compilation, empaquetage et livraison doit prendre en compte cette configuration de départ.

- Référence officielle : http://www.infocult.com/m/ossc/fw/v1-series/ ; image 1.12-aud. Sources officielles 1.12 : tag `v1.12`, commit `429b0f720178f98e96b7ab63ff79934ed6026536` de marqs85/ossc.
- Le code expérimental actuel est basé sur des sources de développement 1.22, commit `8dc29d36bab4878a721fb505837e81309a40a1d1`. Ne jamais assimiler cette base à 1.12. Toute migration ou adaptation doit documenter ses écarts et sa qualification depuis 1.12.
- Le firmware installé 1.12 utilise une image brute sur microSD et accepte la clé primaire `OSSC`. Ne pas lui appliquer la procédure par dossier `fw` des firmwares >=1.20, ni présenter une image `OSS2` comme chargeable par son updater.
- Ne pas livrer ni recommander de flasher une image NeoOSSC avant validation de la chaîne complète depuis 1.12 : conteneur/CRC, écriture et limites flash, FPGA/CPU et démarrage, profils/réglages, essais matériels et procédure de récupération documentée sans imposer de JTAG à Nicolas.
- Un CRC valide, une simulation réussie ou un test d'image ne prouve pas le démarrage, le rollback ou l'absence de risque. Les simulations doivent toujours conserver leur périmètre explicite.
- La préservation des profils 1.12 et le retour à la référence officielle doivent être étudiés et testés ; ne pas promettre leur compatibilité ni un rollback automatique sans preuve.
- Ne jamais promettre une mise à jour « sans risque ». Objectif : réduire et qualifier le risque, avec des critères bloquants et une procédure reproductible. Ne pas demander à Nicolas de flasher pour découvrir si le binaire démarre.

Cette règle prime sur les anciennes notes présentant 1.12 comme une simple référence de conteneur. Voir `docs/OSSC18_FW112_COMPATIBILITY.md`.

## Périmètre fonctionnel

Neo Geo RGBS → traitement RGB → HDMI sur OSSC 1.8 : scanlines, masques CRT, cadrage 320/304, couleur/gamma par petites tables et faisceau horizontal léger. Courbure, halo étendu, rémanence et rendu 4K60 sont hors du premier lot. Distinguer les effets originaux NeoOSSC des algorithmes effectivement reconstitués du RetroTINK.

## Gestion des commits

Nicolas effectue lui-même les commits. Préparer les modifications et les tests localement ; ne créer aucun commit ni effectuer de push sans nouvelle instruction explicite de sa part.

## Cible physique déclarée — Nicolas

OSSC **Bitfunx PCB 1.8, firmware installé 1.12**. Distinguer cette déclaration de l'identification physique des composants et du dump installé, encore inconnus. Ne pas assimiler l'image publique à celle de sa carte sans comparaison. Les sources stock 1.12 sont RISC-V ; le moteur Nios II est un banc synthétique distinct. Voir `docs/BITFUNX_18_FW112_VALIDATION.md`.
