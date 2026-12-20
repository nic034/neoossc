# Comparatif sur OSSC Classic PCB 1.8

L’image `NeoOSSC_1.22-n3aes_PCB18_SD_LAB.img` est spécialisée pour le RGBS Neo Geo. Elle accroche le signal d’essai à 264 lignes, mais refuse le PAL progressif et le 525i que l’officielle accroche dans le même banc. Son démarrage à froid, la sortie HDMI et la récupération restent à qualifier sur carte. Le `1.22-aud` officiel reste la référence qualifiée sur cette carte.

## Écarts observés sur les fichiers comparés

| Point | OSSC officiel `1.22-aud` | NeoOSSC `1.22-n3aes` LAB |
| --- | --- | --- |
| Démarrage CPU émulé | Bannière `OSSC fw. 1.22`, entrée par défaut mire interne | Bannière `NeoOSSC fw. / 1.22-n3aes`, entrée par défaut `AV1_RGBS` |
| Signal RGBS d’essai à 264 lignes et 59,59 Hz | Accroche après sélection d’AV1. Registres configurés pour 720 × 480 pixels actifs | Accroche sur AV1. Registres configurés pour 640 × 448 pixels actifs |
| Signal RGBS PAL à 312 lignes et 50 Hz | Accroche | `NO SYNC`, y compris après application du préréglage `OSSC standard` |
| Signal RGBS entrelacé à 525 lignes et 60 champs/s | Accroche | `NO SYNC` |
| Protection SPI au démarrage | `RDSR 0x5C` observé sur la carte. Même commande émise dans le modèle | Même commande d’écriture de `0x5C` observée dans le modèle |
| Mise à jour SD | Menu `Fw. update`, fichiers `*.bin` dans `fw`, option `Launch 2nd FW` | Menu `Fw. update` présent. Option `Launch 2nd FW` absente |

Le code NeoOSSC limite la validation de la synchro aux entrées AV1 et AV3 RGBS progressives, entre 260 et 266 lignes, avec une fréquence horizontale proche de 14 à 17 kHz. Le préréglage `OSSC standard` change la tolérance horizontale et le comportement de la PLL. Le test à 312 lignes confirme que la restriction subsiste après ce réglage. Les dimensions ci-dessus proviennent des registres du convertisseur. Les signaux d’essai sont numériques et le banc ne mesure ni le niveau analogique, ni l’audio, ni l’accroche d’un écran HDMI. [Filtre NeoOSSC](https://github.com/nic034/neoossc/blob/d1452809d16bced4e8805211de889a118c03e7e1/software/sys_controller/src/neogeo_video.c#L3) · [Préréglages](https://github.com/nic034/neoossc/blob/d1452809d16bced4e8805211de889a118c03e7e1/software/sys_controller/src/neogeo_presets.c#L39) · [Menu officiel](https://github.com/marqs85/ossc/blob/v1.22/software/sys_controller/src/menu.c#L274)

## Profils, format et récupération

- **Anciens réglages.** Le banc a chargé les secteurs de la sauvegarde 1.12 de la carte avec la LAB. Celle-ci affiche `1.12 not loaded` à la lecture et `1.12 slot kept` à la tentative de sauvegarde sur l’emplacement occupé. Les valeurs 1.12 restent en flash et la LAB démarre avec ses réglages par défaut. [Gestion des profils NeoOSSC](https://github.com/nic034/neoossc/blob/d1452809d16bced4e8805211de889a118c03e7e1/software/sys_controller/src/userdata.c)
- **Échange de profils 1.22.** Les tables présentes dans les deux binaires diffèrent. L’officiel associe le même identifiant `(61, 122)` au format d’image HDMI et à la désactivation de la répétition de pixels 2×. La LAB leur attribue les identifiants `68` et `69`. Elle ajoute `70` à `72` pour ses effets couleur et retire `65`, la palette Lumacode. Il faut donc ressaisir les deux réglages HDMI si un profil passe d’une version à l’autre. [Table officielle](https://github.com/marqs85/ossc/blob/v1.22/software/sys_controller/src/userdata.c) · [Table NeoOSSC](https://github.com/nic034/neoossc/blob/d1452809d16bced4e8805211de889a118c03e7e1/software/sys_controller/src/userdata.c#L74)
- **Étendue d’écriture.** Les deux images SD ont l’en-tête `OSSC` et des CRC valides. Une fois convertie dans l’ordre des octets SPI, chacune correspond à son `.jic` sur la partie firmware. L’officielle efface sept secteurs de 64 Kio et la LAB en efface six. Une mise à jour au format SD conserve les profils à partir de `0x100000`. Le `.jic` correspondant représente les 2 Mio et effacerait les réglages existants. [Écriture SD officielle](https://github.com/marqs85/ossc/blob/v1.22/software/sys_controller/src/firmware.c#L224)
- **Retour arrière.** Sur l’état physique sauvegardé et dans la reconstitution de l’état après écriture de l’officielle, la zone secondaire `0x080000–0x0FFFFF` est vide. Le menu SD dépend d’un firmware qui démarre. La relecture JTAG valide les octets programmés. La récupération et l’image HDMI après un démarrage à froid de la LAB restent à tester sur matériel. [Sélection du firmware secondaire](https://github.com/marqs85/ossc/blob/v1.22/software/sys_controller/src/firmware.c#L37)

## Fichiers identifiés

| Image SD | Charge utile | Fin d’effacement exclue | SHA-256 du fichier |
| --- | ---: | ---: | --- |
| `ossc_1.22-aud.bin` | 402 040 octets | `0x070000` | `69bf03c86ba873c90a5ebcdbef104bd7707253351f03d42ffd925463fb9d5d76` |
| `NeoOSSC_1.22-n3aes_PCB18_SD_LAB.img` | 388 492 octets | `0x060000` | `2ad22008bc4b2e60d00ad98fb235c4cc09566bd7bfe3bdd9d977f8c3a3b85977` |

Les tests CPU ont utilisé les fichiers ci-dessus et le même contenu de profils sauvegardé, avec les périphériques OSSC émulés. Les rapports de compilation du dépôt pour les autres candidats LAB portent des empreintes différentes. La qualification FPGA et HDMI de ces candidats ne peut pas être attribuée à cette image. La carte a servi à la validation de l’écriture de l’officielle suivie de la comparaison des 2 Mio. [Validation sur carte de l’outil OSSC JTAG](https://github.com/nic034/neoossc/releases/tag/ossc-jtag-v0.2.2)
