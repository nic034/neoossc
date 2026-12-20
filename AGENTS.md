# Règles du projet NeoOSSC

## Référence matérielle et qualification

Le matériel de Nicolas est un **Bitfunx OSSC Classic PCB 1.8 avec le firmware officiel `1.22-aud`**. La flash ISSI IS25LP016D (`9D6015`) a été identifiée sur sa carte. L’écriture JTAG de l’officielle et sa relecture intégrale ont été validées.

- Comparer les sources et les résultats au tag officiel [`v1.22`](https://github.com/marqs85/ossc/tree/v1.22). Documenter les écarts de l’image NeoOSSC et les limites des tests.
- Le programme de mise à jour officiel trouve les fichiers `.bin` dans le dossier `fw` d’une carte FAT32 ou exFAT. Vérifier les CRCs, le slot sélectionné et la préservation des profils.
- La livraison d’un firmware NeoOSSC exige la qualification du démarrage à froid, de l’acquisition et du HDMI sur la carte, ainsi qu’un retour documenté vers le `1.22-aud` officiel. Le banc de simulation et les essais physiques ont des périmètres distincts. Ne pas demander à Nicolas de flasher pour découvrir si le binaire démarre.
- Préserver les données de profils existantes, y compris les secteurs anciens reconnus. Le retour à l’image officielle doit être vérifié avant de présenter une procédure de récupération.

Voir `docs/OSSC18_FW122_QUALIFICATION.md`. Les travaux de migration antérieurs sont archivés sous le tag `neoossc-archive-stock112`.

## Périmètre fonctionnel

Neo Geo RGBS → traitement RGB → HDMI sur OSSC 1.8 : scanlines, masques CRT, cadrage 320/304, couleur/gamma par petites tables et faisceau horizontal léger. Courbure, halo étendu, rémanence et rendu 4K60 sont hors du premier lot. Distinguer les effets originaux NeoOSSC des algorithmes effectivement reconstitués du RetroTINK.

## Gestion des commits

Nicolas effectue lui-même les commits. Préparer les modifications et les tests localement ; ne créer aucun commit ni effectuer de push sans nouvelle instruction explicite de sa part.
