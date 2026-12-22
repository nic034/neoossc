NeoOSSC LCD Studio  •  Nic034 / Delta Island

Sous Windows, extraire le ZIP puis ouvrir NeoOSSC_LCD.pyw avec Python 3.10 ou
plus récent, avec Tcl/Tk (inclus par défaut dans l'installation de python.org).
Au besoin, dans le dossier du fichier, saisir dans un terminal

    py -3 NeoOSSC_LCD.pyw

Aucun module à télécharger avec pip. Pas de pilote, de câble ni de droit
administrateur. Cette application locale ne modifie pas le firmware.

Modifier les deux lignes ou cliquer dans les cases. Garder les espaces pour
placer les caractères. Pour déplacer un texte, utiliser -1, +1 ou les trois
alignements. Ces commandes s'appliquent aux textes tenant sur une ligne.
Les caractères spéciaux dont la forme dépend de la ROM LCD sont limités.
La géométrie est 16 x 2, la police et la couleur sont approximatives.

En jeu reproduit le LCD de l’OSSC en AV1 RGBS 264p. Sans signal montre le
même écran avec NO SYNC en haut. Simuler le démarrage affiche la version
pendant les 500 ms prévues par le firmware puis le statut pendant 5 s.
Ouvrir le menu suspend la signature. Fermer le menu rappelle l’état de
l’entrée pendant 5 s puis reprend le défilement au début. Le démarrage et le
menu sont des aperçus temporaires, ils ne changent pas le code à envoyer.

La signature Nic034 / Delta Island défile sur la ligne 2 toutes les 180 ms,
avec trois espaces entre les passages. La boucle dure environ 4,32 s.
Dans le simulateur, les deux lignes sont éditables. Activez le défilement
pour saisir jusqu’à 32 caractères par ligne. Seules les lignes dépassant
16 caractères bougent. Le firmware conserve sa première ligne d’état.

Cliquer sur Copier le code et me renvoyer le code complet LCD1- ou LCD2-.
Importer relit le code. L'alignement, la casse et les espaces sont conservés.
La couleur de prévisualisation est locale. Le code est du texte encodé en
Base32 avec CRC-16, sans données personnelles autres que le texte saisi.
LCD1 contient deux champs de 16 octets complétés à droite par des espaces.
LCD2 contient deux chaînes séparées par un octet nul. Le CRC est calculé sur
les données avec binascii.crc_hqx(data, 0xffff), puis ajouté en big-endian.
