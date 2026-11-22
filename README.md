# NeoOSSC

NeoOSSC développe un firmware pour l’OSSC Classic PCB 1.8 et les Neo Geo AES/MVS en RGBS. Le projet réunit un émulateur graphique, un banc de test et un port firmware basé sur OSSC Classic v1.22.

## Démarrer l’émulateur

1. Téléchargez [NeoOSSC_Windows11.pyw](NeoOSSC_Windows11.pyw) avec **Download raw file**, puis ouvrez-le avec Python 3.11 ou plus récent, avec Tk.
2. Cliquez sur **OFF** pour allumer la carte simulée. Au premier démarrage, le script prépare le moteur natif et télécharge le firmware officiel 1.22-aud. **Choisir la ROM** permet de charger un fichier officiel `.bin` ou `.jic` déjà téléchargé.
3. Appuyez sur **M** pour ouvrir le menu invité. Utilisez les flèches, **Entrée** et **Échap**. La fenêtre affiche la mire RGBS, le menu OSD et le LCD.

Cliquez sur **Banc de test** avec l’émulateur arrêté pour rejouer la recette et ouvrir le rapport. En ligne de commande, utilisez `python NeoOSSC_Windows11.pyw --test`.

La recette a été exécutée sous Linux avec Verilator. La cadence mesurée avec l’interface était d’environ 3,4 % du temps réel. Le premier démarrage sous Windows 11 natif et la cadence à 1× restent à valider.

## Firmware et menu Neo Geo

| Version | Accès | État |
| --- | --- | --- |
| OSSC Classic **1.22-aud officiel** | [Téléchargements BIN et JIC](firmware/README.md) | Image officielle utilisée par l’émulateur |
| **NeoOSSC 1.22n1** | [Patch source et mini banc](firmware/neoossc-v1.22/README.md) | Démarrage et menu validés en co-simulation. Flash sur Bitfunx 1.8 encore à qualifier. |

Le nouveau menu regroupe l’entrée RGBS, le cadrage 320/304 px, les scanlines et masques CRT, la couleur, la synchro et les profils. Le mini banc a contrôlé l’OSD et le LCD, la sélection d’AV1 Péritel et l’activation du préréglage « RGB grille » jusque dans les registres et la RAM du FPGA simulé. [Résultat du mini banc](validation/v122/neoossc_menu.json).

![Accueil Neo Geo du firmware simulé sur la mire RGBS](docs/NeoOSSC_Menu_NeoGeo.png)

**Bitfunx PCB 1.8 livré en 1.12** — statut NeoOSSC `NOT_QUALIFIED`, `flash_permission=false`. La procédure de mise à jour par dossier `fw` concerne les appareils déjà en version 1.20 ou plus récente. [Compatibilité depuis 1.12](docs/OSSC18_FW112_COMPATIBILITY.md).

## Documentation

- [Banc 1.22 et comparaison sur carte](docs/OSSC122_COSIM_BOARD.md)
- [Feuille de route 1.22](docs/ROADMAP_BANC_OSSC_18_FW122.md) et [validation du Bitfunx 1.8](docs/BITFUNX_18_FW112_VALIDATION.md)
- [Analyse et portage des effets CRT](PORTAGE_VIDEOREF.md)
- [Historique des travaux avant cette réorganisation](https://github.com/nic034/neoossc/blob/cc7aca1470d5696139fe10b9bdd9c2eb1f9af18e/README.md)
- [Licence](LICENSE) et [crédits](CREDITS)

Le lanceur contient ses sources et licences. Pour les extraire, utilisez `python NeoOSSC_Windows11.pyw --extract-sources neoossc-sources`.
