# VIDEOREF CE HDR10: analyse de portage vers NeoOSSC

## Ce que contient le matériel disponible

L'archive CE 1.9.6 fournie par Nicolas contient `ce.bt`, une représentation
C++ de la configuration FPGA, un export RTL partiel et un traceur de netlist.
Le [banc CE](VIDEOREF_CE_REA_WORKSPACE.md) recompile le RBF 1.9.6 à l'octet près.
Ce résultat valide les données de configuration, pas la reconstruction du
code C ni le comportement vidéo. L'export RTL omet notamment des modèles de
M10K et de DSP. Il n'y a dans l'archive aucun source du contrôleur VIDEOREF CE,
aucune table nommée HDR/PQ, ni correspondance établie entre les broches CE et
la chaîne HDMI. Le `videorefup.bin` livré dans les paquets de mise à jour est un
programme opaque ; l'[audit existant](VIDEOREF_199300_ANALYSIS.md) n'en a pas
extrait de routine HDR10 attribuable au CE. Une chaîne HDR10 du CE, un
algorithme de conversion et leurs constantes ne sont donc pas récupérés.

## État vérifié de NeoOSSC

`rtl/ossc.v` expose trois bus HDMI de huit bits (`HDMI_TX_RD/GD/BD[7:0]`).
`rtl/scanconverter.v` traite ces canaux sur huit bits. L'IT6613 est piloté
par `software/sys_controller/av_controller.c`. Son option expérimentale
`hdr10_flag`, désactivée par défaut et non persistante, appelle
`HDMITX_SetHDRInfoFrame(2)` : le pilote programme un paquet HDMI Dynamic Range and
Mastering InfoFrame de type `0x87`, version 1, longueur 26, EOTF 2 (PQ).
Le reste du descripteur est nul. Aucun transfert SDR vers PQ n'est appliqué
aux pixels, aucun gamut BT.2020 n'est encodé, aucun chemin 10 bits ni contrôle
EDID HDR n'est présent. L'étiquette du menu a donc été renommée **PQ signal
test** : ce n'est pas un mode HDR10 utilisable pour jouer.

Le choix de `0x87` n'est pas une anomalie : `typedef.h` déclare le type CTA
`0x07` et `it6613_drv.c` ajoute `0x80` avant écriture du paquet. Le contrôle
actuel est limité aux métadonnées et reste désactivé pour DVI, absence de
synchro et générateur interne.
Avec les 25 autres octets nuls, la somme de `0x87 + 0x01 + 0x1a + 0x02`
donne `0xa4` et le checksum calculé par le pilote vaut `0x5c`, comme le
requiert le packer HDMI du noyau Linux. Cela valide le calcul logiciel du
paquet, pas son observation sur le câble HDMI.

## Sources GitHub comparées

- [Linux HDMI](https://github.com/torvalds/linux/blob/a79543c10b2022bbe6bc557a4c2f945f3b959e9e/drivers/video/hdmi.c)
  initialise un paquet DRM type `0x87`, version 1, longueur 26, puis calcule
  le checksum sur en-tête et charge utile. Le
  [pilote DRM](https://github.com/torvalds/linux/blob/a79543c10b2022bbe6bc557a4c2f945f3b959e9e/drivers/gpu/drm/display/drm_hdmi_helper.c)
  reprend EOTF, chromaticités et luminances des métadonnées de sortie. Il
  compare aussi l'EOTF aux capacités EDID annoncées.
- [RetroArch DRM HDR](https://github.com/libretro/RetroArch/blob/38436c2344dd532a5d9f72f36a0e114a0179ce5b/gfx/common/drm_hdr.c)
  décode le bloc EDID CTA HDR Static Metadata et construit un descripteur PQ
  avec primaires et luminances. Sa
  [configuration de sortie](https://github.com/libretro/RetroArch/blob/38436c2344dd532a5d9f72f36a0e114a0179ce5b/gfx/drivers_context/drm_ctx.c)
  exige le support du téléviseur, le mode BT.2020 RGB et la propriété HDMI
  HDR, puis demande au moins dix bits lorsque le connecteur le permet.
- [libre213x HDMI TX](https://github.com/libre213x/libre213x/blob/628ed720a30a8d63df0d22a1d0df0e040f91400b/firmware/src/hdmi_tx.c)
  retransmet un InfoFrame HDR reçu et validé, et efface le slot quand le
  signal HDR disparaît. Il n'effectue pas de conversion SDR vers HDR.
- Le [pilote IT6613 MiST](https://github.com/mist-devel/mist-firmware/blob/8eac477d54b22e7cb138eb19ab00555c8b54cf0a/it6613/HDMI_TX.c)
  et l'[OSSC officiel](https://github.com/marqs85/ossc/blob/8dc29d36bab4878a721fb505837e81309a40a1d1/software/sys_controller/ic_drivers/it6613/HDMI_TX.c)
  disposent déjà d'une fonction de préparation du paquet HDR. Le
  [pilote MiST](https://github.com/mist-devel/mist-firmware/blob/8eac477d54b22e7cb138eb19ab00555c8b54cf0a/it6613/it6613_drv.c)
  écrit le même en-tête, les 26 octets, le checksum et active le même slot
  générique `NULL_PKT` que le pilote NeoOSSC. Leur présence
  ne prouve ni un rendu HDR10 correct ni l'émission physique du paquet par
  l'IT6613 de la carte de Nicolas.

Ces exemples confirment la structure du paquet et l'importance de la
négociation EDID. Aucun ne fournit le code HDR10 propre au VIDEOREF CE ou un
portage direct sur le bus RGB 8 bits de l'OSSC.

## Diagnostic HDMI / EDID ajouté

**Infos → HDMI output / EDID** affiche la configuration de sortie courante
(mode, raster, fréquence calculée à partir de l'horloge de sortie, audio
configuré, requête PQ) et, séparément, ce que le téléviseur annonce à
l'OSSC. L'EDID est lu à l'ouverture et avec OK. Le parseur contrôle l'en-tête
et le checksum de base, ainsi que les bornes et le checksum du bloc CTA ; il
extrait le nom, le premier timing détaillé, les descripteurs LPCM et les
indicateurs PQ/HLG/BT.2020 RGB dans les quatre premières extensions. Les
valeurs d'EDID sont des capacités du
récepteur, pas une mesure de la vidéo reçue. Les valeurs de sortie sont la
configuration logicielle, pas une capture sur l'HDMI. En cas d'échec DDC,
la page affiche explicitement « Read failed ».

`tests/hdmi_edid/run_tests.py` passe en mode optimisé et sous ASan/UBSan,
avec des blocs valides, corrompus et 1 000 CTA générés avec checksum correct.
Le menu et le parseur compilent pour RV32EMC. Il reste à qualifier la lecture
DDC, l'affichage et la sortie physique sur OSSC 1.8.
Le banc global `tools/run_bug_bench.py`, avec Verilator dans le PATH, passe
ses sept étapes (préréglages, colonnes, cadrage/masques, effets pixels,
vidéo, synchro AES, image de mise à jour). Aucun nouveau RTL n'a été ajouté.

## Décision de portage

Un portage fidèle du HDR10 CE n'est pas justifié sans identification de sa
chaîne pixels/contrôleur. Activer PQ sur des pixels SDR donne une luminance
erronée sur un téléviseur HDR. Le bus de sortie OSSC est RGB 8 bits par canal,
alors qu'un véritable chemin HDR10 doit traiter le signal selon ST 2084 et
signaler correctement la colorimétrie, les métadonnées et la profondeur de
sortie. Une conversion, un transport compatible et la négociation du
récepteur devraient être démontrés, puis tenir dans l'EP4CE15 presque plein.
Nous n'avons pas de preuve de ces conditions sur le PCB 1.8.

Le prochain banc utile est un appareil CE capable de fournir une capture de
ses paquets HDMI et plusieurs configurations HDR/SDR connues, avec un schéma
de la carte pour rattacher les broches. Il permettra de comparer les
InfoFrames et les pixels, puis d'identifier dans la netlist les registres et
tables qui changent. Pour NeoOSSC, il faudra ensuite valider en simulation
les valeurs de transfert et la colorimétrie, mesurer l'occupation Quartus et
tester la sortie HDMI physique. Aucune image à flasher n'est livrée pour HDR10
à ce stade.

## Fonction CRT parallèle

Le menu **Arcade beam** applique la courbe de scanlines `SL_TYPE_BEAM` déjà
présente dans le logiciel et le FPGA, sans masque RGB. La largeur apparente
reste limitée par le multiplicateur de lignes : Line2x ne fournit que deux
lignes de sortie par ligne source. Cette option ne copie pas un shader ou le
firmware VIDEOREF et ne consomme aucun nouveau élément logique FPGA. Les presets
et le menu passent le banc hôte `tests/neogeo_crt/run_tests.py` ; les trois
fichiers C modifiés compilent aussi pour RV32EMC. Le rendu HDMI physique et
la construction d'un nouveau firmware complet restent à qualifier.
