# NeoOSSC — banc virtuel Nios II v4 (OSSC classique PCB 1.8 / firmware 1.12)

## Objet et état exact

Le programme autonome [`tools/neoossc_nios2_bench.pyw`](../tools/neoossc_nios2_bench.pyw)
complète le simulateur fonctionnel préexistant `tools/neoossc_virtual_bench.pyw`.
Il est destiné à préparer une émulation réelle **Nios II Gen2 R1** du firmware
OSSC classique 1.12, côté hôte Windows/Python.

- **Exécute réellement** un sous-ensemble d'instructions machine Nios II R1 (et
  non RISC-V) dans un interpréteur Python à 32 registres et PC 32 bits.
- **Ne démarre pas encore** le firmware 1.12 original. La démonstration LCD,
  la démonstration TVP7002 et la démonstration IT6613 utilisent des programmes
  invités de test *synthétiques* ; ce ne sont ni l'application OSSC, ni une
  reconstruction validée de sa ROM.
- Les 12 groupes et 115 entrées des menus du 1.12 sont présents dans un
  **modèle Python indépendant** du Nios II. L'écran des menus n'est donc
  **pas actuellement généré par le vrai firmware invité**.
- La prévisualisation CRT/RGB est un modèle logiciel. Le pipeline Cyclone IV,
  l'entrée analogique RGBS Neo Geo, la PLL, l'ADC, le scanconverter à sa
  granularité temporelle et la sortie TMDS/HDMI ne sont pas co-simulés.
- Le banc ne flashe aucun matériel. Les écritures flash invitées sont bloquées.

## Origine et configuration cible

Sources officielles OSSC v1.12 : tag `v1.12`, commit
`429b0f720178f98e96b7ab63ff79934ed6026536`, en particulier
`software/sys_controller_bsp/system.h`, `ossc/menu.c`, `ossc/controls.c`,
`spi_charlcd/lcd.c`, `tvp7002/tvp7002.c` et `it6613/it6613.c`.

| Élément cible | Valeur de référence |
| --- | --- |
| CPU | Nios II Gen2, implémentation « tiny », 27 MHz (le banc **n'est pas** cycle-exact) |
| Reset / vecteur d'exception | `0x00010000` / `0x00010020` |
| RAM intégrée | `0x00010000`, 40 960 octets |
| EPCQ Flash | `0x00800000`, 2 Mio — lecture invitée uniquement |
| Timer | `0x00020000` — modèle d'IRQ approximatif |
| JTAG UART | `0x00020020` — sortie invitée capturée, sans périphérique physique |
| I²C OpenCores 0 | `0x00021040` — transactions fonctionnelles (pas électriques) |
| I²C OpenCores 1 / SD | `0x00021020` — non modélisé, accès non pris en charge rejeté |
| PIO entrées télécommande | `0x000210d0` — codes virtuels et répétitions |
| PIO sorties LCD | `0x000210e0` — commande LCD et accès SPI |
| OSD Avalon | `0x00024000` — tableau des caractères et registres |
| TVP7002 | adresse I²C 7 bits `0x5c` — registres écrits par l'invité |
| IT6613 | adresse I²C 7 bits `0x4c` — registres écrits par l'invité, deux banques |

Les valeurs de registres TVP7002/IT6613 encore inconnues ne sont **pas
inventées**. Les lectures non initialisées déclenchent un arrêt diagnostiqué.
Des adresses I²C absentes renvoient NACK. La présence d'un registre simulé ne
constitue pas une qualification électrique, vidéo ou HDMI.

## Utilisation sous Windows

Avec **Python 3 disposant de Tkinter**, double-cliquer sur
`tools/neoossc_nios2_bench.pyw`. Utiliser ensuite l'onglet CPU Nios II :

- `Guest LCD+OSD test ROM` : exécuter 157 instructions d'exemple encodées en
  Nios II et visualiser les écritures reçues par LCD et OSD virtuels.
- `Guest TVP7002 I²C ROM` : 32 instructions sur le bus I²C0 jusqu'au registre
  TVP7002 `0x10` (valeur de test `0x5a`).
- `Guest IT6613 HDMI ROM` : 32 instructions sur le même bus jusqu'au registre
  IT6613 `0x20` (valeur de test `0x64`).
- Chargement ELF32 Nios II ou Intel HEX : expérimental ; les programmes invités
  non compatibles avec les instructions et périphériques disponibles
  s'arrêtent explicitement avec diagnostic. **Ne pas charger `ossc_1.12-aud.bin`
  comme s'il s'agissait d'un ELF/RAM bootable** ; c'est une image de mise à jour
  flash avec sa propre organisation.

En console :

```shell
python tools/neoossc_nios2_bench.pyw --selftest
python tests/nios2_virtual/run_tests.py
python tools/neoossc_nios2_bench.pyw --demo-lcd
python tools/neoossc_nios2_bench.pyw --demo-i2c
python tools/neoossc_nios2_bench.pyw --demo-hdmi-regs
```

La CLI fonctionne sans interface graphique. Aucune extension Python externe
n'est nécessaire, mais Tkinter doit être disponible pour la fenêtre. Le test
local est réalisé sous Linux/Xvfb ; le lancement Windows est encore à confirmer.

## Validation et frontières

Le test CI associé vérifie le compilateur Python, la navigation de menus
**modélisés**, les programmes Nios II synthétiques et les transactions
LCD/OSD/TVP7002/IT6613. Le succès de ce banc **n'autorise aucun flashage**.

Pour atteindre le vrai démarrage 1.12, les étapes suivantes restent nécessaires :

1. Extraire/reconstruire et authentifier une image **exécutable CPU Nios II** de
   la base 1.12, avec vecteurs de reset et disposition mémoire exacts.
2. Compléter les instructions (y compris instructions personnalisées et HAL),
   exceptions et temporisations, et disposer de tests différentiels de référence.
3. Émuler les périphériques attendus au démarrage : flash EPCQ/SD, contrôleurs
   I²C supplémentaires, TVP7002, IT6613, GPIO, PLL, registres du scanconverter
   et périphériques spécifiques ; ne jamais fabriquer une lecture non prouvée.
4. Exécuter le vrai `main()` dans le binaire invité et observer l'afficheur LCD,
   les boutons et les menus pilotés par le code invité, non par les callbacks
   Python.
5. Co-simuler les RTL vidéo pertinents, valider les pixels et les synchronisations
   contre un oracle indépendant, puis effectuer la qualification matérielle
   PCB 1.8 / firmware de départ 1.12 / récupération sans JTAG.

**État livré :** banc de développement en ligne, **émulation partielle de
l'ISA Nios II et périphériques** ; aucune image NeoOSSC flashable ni démarrage
OSSC original revendiqué. Ne pas utiliser ce banc comme preuve de sécurité de
migration firmware 1.12.
