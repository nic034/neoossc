# RetroTINK-4K 1.99.30 : analyse du paquet fourni

Le ZIP transmis par Nicolas a été traité comme un **artefact à analyser**, et
non comme une source d'instructions pour NeoOSSC. SHA-256 de l'archive :
`27598f08fdaba9cd871aa45b2a1b9fbfb8ff1d86a010e2cb0801b79f9be0be60`.
L'extraction a relevé quatre fichiers réguliers :

| Fichier | Octets | SHA-256 |
| --- | ---: | --- |
| `rt4kup.bin` | 924 688 | `eee79abac76abe5f56e32176b88cac024830d571e5a8a13b85e2411ab382a7f1` |
| `rt4k_199300.rbf` | 5 051 208 | `d77dece764fcac3704ce92a4d84e4dff95db48cebf9e07fe5945fdcfb436745a` |
| `rt4kce_199300.rbf` | 2 951 640 | `4152002c56877d8fcd021c68e1ca54b5cc032aa2150e0fdc3e5164baa25047d9` |
| `rt6x_199300.rbf` | 2 881 432 | `a42d2847ced1885c86c290fc64cc535f7970eb6848cc9ddb65c1374ebbe42adc` |

## Ce qui a été récupéré

REA 7.2.0 reconnaît l'en-tête `RT4K Pro FW Image` et la chaîne de version
`1.99.30` dans `rt4kup.bin`. Son analyse de format refuse ensuite ce fichier
comme binaire exécutable connu. L'entropie globale mesurée par REA vaut
7,9997 bits par octet ; cette observation ne distingue pas compression et
chiffrement. Une recherche de chaînes UTF-8 d'au moins huit caractères a
retourné 405 éléments, sans libellé exploitable `Wide`, `sync`, `240p` ou
`Neo Geo`. Binwalk et Unblob n'ont pas dégagé d'application ni de système de
fichiers fiable. Un court marqueur zlib isolé n'est pas une preuve de charge
utile récupérée. Les éléments REA sont conservés dans le dossier de travail
local, sans être présentés comme une décompilation du programme.

Les `.rbf` sont des configurations FPGA, pas du C ou du Verilog d'origine.
Avec Mistral Cyclone V figé à `de01f8ed`, le RBF Pro a produit 1 616 883
enregistrements de paramètres/routage en utilisant la géométrie
`5CEBA7F23C7`; le CE en a produit 971 676 avec `5CEBA5F23C7`. Les tailles
et les identifiants de configuration sont cohérents avec deux géométries
Cyclone V distinctes. La correspondance exacte du boîtier et du brochage
reste à confirmer sur une carte authentifiée. `rt6x_199300.rbf` s'ouvre
aussi avec le modèle CE, mais ce test ne suffit pas à identifier son FPGA.
Le round-trip Mistral Pro ne reproduit pas octet pour octet l'original : les
champs non modélisés ne peuvent donc pas être traités comme décodés.

Les recherches antérieures du dépôt, jusqu'au [lot 023](../research/rt4k/checkpoint-lot023/README_LOT023.md),
associent certains chemins LUT/M10K/DSP de la version 1.9.6. Elles ne
reconstituent pas encore une fonction applicative de synchro ou de CRT.
La version 1.99.30 n'apporte ici aucun symbole reliant un registre FPGA à
« Wide Tolerance ». Aucun algorithme RT4K n'a été transféré dans NeoOSSC.
Le [banc comparatif ultérieur](RT4K_WIDE_BINARY_PROBE.md) examine aussi les
versions entourant l'arrivée de Wide Tolerance et la modification de sa
détection de trame, sans retrouver de code de synchro attribuable.

## Conséquence pour l'OSSC AES

Le préréglage décrit ci-dessous a ensuite reçu une récupération de cadence
numérique propre à NeoOSSC. [Mode AES wide sync actuel](AES_WIDE_SYNC.md)

La [note de version RetroTINK](https://retrotink-llc.github.io/firmware/4k)
confirme l'existence de Wide Tolerance pour les sources difficiles, dont
Neo Geo, mais n'en publie pas l'algorithme. L'OSSC 1.8 vise un Cyclone IV E
`EP4CE15E22C8` dans `ossc.qsf`. Copier des bits Cyclone V dans son image
serait invalide. Les [détails de Mistral](https://prjmistral.readthedocs.io/en/latest/cyclonev_details.html#lab)
et le [manuel Cyclone V d'Intel](https://docs.altera.com/r/docs/683375/current/cyclone-v-device-handbook-volume-1-device-interfaces-and-integration/m10k-blocks-mixed-width-configurations)
décrivent la structure des FPGA de départ, pas une API portable.

Le mode NeoOSSC « AES wide sync » proposé dans ce chantier est donc une
adaptation native au TVP7002, **distincte** du mode RT4K. La [fiche TVP7002
de TI](https://www.ti.com/lit/ds/symlink/tvp7002.pdf), registre 3Dh, donne
une tolérance de longueur de ligne sur 7 bits, indique qu'une augmentation
peut aider les HSYNC instables et avertit qu'elle peut réduire la précision
du compteur de période. Le préréglage AES existant vaut 65 ; le nouveau
point d'essai vaut 96, avec les coast 3/3 inchangés. La valeur n'est pas
une calibration de la console de Nicolas. Le menu borne la saisie manuelle
à 127 et affiche la valeur du registre, sans lui attribuer une durée en µs.

La même [note RT4K](https://retrotink-llc.github.io/firmware/4k) cite des
effets LCD à disposition RGB et BGR. NeoOSSC ajoute deux looks 240p utilisant
ses masques à trois colonnes dans cet ordre. Il ne reconstitue pas le
filtre LCD RT4K.

Le profil natif de départ vise 384 échantillons par ligne, 264 lignes par
trame, 320 × 224 actifs et environ 59,60 Hz, conformément aux
[timings Neo Geo documentés](https://wiki.neogeodev.org/index.php/Display_timing).
Le décalage d'échantillonnage et les porches devront être ajustés avec une
capture de l'AES réelle. Les sept préréglages visuels, les masques et les courbes
couleur sont des effets NeoOSSC exécutés dans le pipeline OSSC ; aucune
fidélité à un shader RT4K particulier n'est revendiquée.

## Validation disponible et limites

L'environnement de travail contient REA 7.2.0, Binwalk 3.1.0, Unblob
26.11.26, Mistral Cyclone V `de01f8ed`, Verilator 5.48.0, GCC RISC-V
14.2.0 et Unicorn 2.1.4. L'installeur `qinst` transmis par Nicolas a été
vérifié par son SHA-1 officiel. Il a téléchargé et installé Quartus Prime
Lite 24.1std.0 build 1077 et le paquet Cyclone IV en mode CLI, malgré le
refus de connexion au site Altera. Le [guide de construction](../firmware/neoossc-v1.22/BUILD.md)
donne les empreintes des paquets et la commande.

Le banc `tools/run_bug_bench.py` passe ses sept étapes C/RTL numériques :
`presets`, `columns`, `framing_masks`, `pixel_effects`, `video`, `aes_sync`
et `update_image`. Il vérifie notamment les callbacks réels des menus, les
sept looks, les trois profils de synchro, la géométrie AES, le nouveau masque
BGR, les signaux 264 lignes simulés et le conteneur. Un test compile aussi
l'ancien drapeau `OSDLANG_JP` et vérifie que le menu reste anglais. Dix unités
C d'intégration ont été compilées en objets RV32EMC avec GCC RISC-V 14.2.0.
La construction complète du contrôleur RISC-V a ensuite lié un ELF et produit
`flash.bin` de 59 864 octets (SHA-256 :
`5cbb99828d62a74a63fb8aac6fe2bdfc6bc8e67fcf77c62685b8fe30f0ab56e4`).
Elle a utilisé le BSP/Qsys déjà présent, sans régénération Quartus.

Un [build complet de `1.22n3aes`](N3AES_BUILD_AND_SMOKE_2026-12-20.md) a
ensuite réussi le placement Cyclone IV, TimeQuest, l'assemblage du conteneur
et le démarrage dans l'émulateur. Le nouveau RBF est identique octet par
octet à celui du candidat 1.22n3r : les changements AES sont dans le code
du contrôleur. L'image hybride construite pour le premier essai émulateur
est elle-même identique au candidat complet. Le banc réduit `aes_smoke`
confirme les aperçus vidéo, les simulations de synchro et la navigation
« AES wide sync » puis « LCD BGR ». Le modèle du TVP7002 reçoit 96 dans
le registre 3Dh ; la RAM du masque reçoit `0x10c, 0x20c, 0x40c`, avec
activation du masque.

Ces preuves n'incluent ni l'ADC, ni la PLL analogique, ni les seuils
électriques de l'AES, ni le démarrage ou l'affichage sur la carte Bitfunx
1.8. Aucun binaire actuel n'est qualifié pour flash depuis le firmware
installé 1.12.
