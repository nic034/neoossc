# NeoOSSC — banc Nios II v8 et passerelle RTL FPGA, cible OSSC PCB 1.8 / firmware officiel 1.12

**État de livraison : banc fonctionnel avec éditeur/visionneuse graphique ; simulation réelle du RTL officiel non exécutée dans cet environnement de construction faute d'Icarus Verilog.** Le firmware OSSC 1.12 complet, l'ADC analogique et le HDMI TMDS ne sont **pas** émulés. Aucun firmware n'est flashable sur la base de cette livraison.

## Démarrage sans ligne de commande

Sous Windows, double-cliquer `NeoOSSC_NiosII_Banc_v8.pyw` avec une installation de Python disposant de Tkinter. Pas de paquet Python externe. L'application contient toujours les onglets de la v7 : écran vidéo (modèle), LCD/menus hôte, CPU Nios II de test, diagnostics et comparaison A/B. Elle ajoute **RTL FPGA / TVP7002**.

Dans ce nouvel onglet, cliquer sur **Télécharger le RTL officiel**. Le programme récupère `rtl/tvp7002_frontend.v` directement dans la révision officielle OSSC `429b0f720178f98e96b7ab63ff79934ed6026536`. Il compare le **Git blob SHA1** attendu `6e99bdb2fb0286a9f591ff9f19a3cc5d7e5a097e` aux octets téléchargés. Le fichier n'est enregistré qu'après vérification. Une connexion internet est nécessaire pour cette action ; le banc graphique fonctionne hors ligne autrement.

Pour **exécuter le Verilog officiel** (au lieu de simplement modéliser l'image) il faut installer le simulateur tiers **Icarus Verilog**, comprenant `iverilog` (compilation) et `vvp` (exécution). Les champs GUI permettent de les trouver automatiquement si présents dans le PATH ou de sélectionner les deux exécutables ; aucune commande à saisir. Installer Icarus reste un prérequis non automatisé à cette étape.

Choisir **AES NTSC RGBS**, **AES PAL RGBS** ou **MVS NTSC RGBS**, sélectionner 1–3 trames puis cliquer **Exécuter RTL TVP7002**. L'application génère une stimulation RV/HS/VS/DE numérique, instancie le module Verilog original, utilise une horloge de mesure de 27 MHz et affiche la capture des signaux en provenance du **RTL exécuté**, et non de l'ancien pipeline Python. Les pixels non observés restent noirs. Il s'agit d'une simulation **isolée du frontend FPGA numérique**, sans TVP7002 analogique et sans timing physique garanti, sans `scanconverter` ni HDMI TMDS. L'état de synchronisation et la couverture de pixels viennent de la trace Verilog, **sans oracle matériel**.

**Interaction Nios II → Avalon → RTL.** Cliquer **ROM test ADC** : le Nios II invité exécute 13 instructions synthétiques, dont des écritures `stwio` des registres `hv_in_config`, `hv_in_config2`, `hv_in_config3` à l'adresse Avalon `0x22000`. Cocher **Depuis CPU Nios II** : le laboratoire exige ces trois valeurs réellement écrites par l'invité et les insère dans le banc Verilog. Une contradiction avec la source RGBS choisie bloque la simulation. Cela ne remplace pas l'exécution du firmware OSSC d'origine.

## Traçabilité

La version officielle des sources v1.12 est **pinnée** à l'identifiant de commit ci-dessus (et non à la branche de développement 1.22). L'onglet contient aussi les empreintes exactes des fichiers pouvant ultérieurement alimenter la co-simulation du `scanconverter`, de la mémoire de ligne et du top-level. Le bouton télécharge uniquement le `tvp7002_frontend.v` nécessaire au banc v8 ; aucune simulation du top FPGA ne peut être déduite de ces seuls fichiers.

État des composants :

| Élément | État v8 |
|---|---|
| Nios II Gen2, sous-ensemble d'instructions | Exécution effective de ROM synthétiques et de programmes Nios II chargeables ; ISA/IRQ/MMIO non complets |
| Contrôleur vidéo `SC_CONFIG` | Lecture des registres que le programme invité a effectivement écrits, provenance suivie |
| Source RGBS | Scénarios numériques pilotés par une horloge conforme au taux nominal sélectionné ; **pas** d'analogique AES |
| `tvp7002_frontend.v` OSSC 1.12 | Téléchargement épinglé, intégrité vérifiée, banc RTL Icarus généré et exécutable **si Icarus présent** ; non exécuté ici |
| Cyclone IV complet, PLL, linebuf et `scanconverter.v` | **Non** co-simulés en v8 |
| ADC analogique TVP7002 | **Non** modélisé électriquement ; ombre des transactions I²C seulement |
| IT6613 / HDMI TMDS | Registres I²C de test, aperçu RGB numérique ; **aucun** encodage TMDS ni HDMI physique |
| Firmware OSSC 1.12 authentique | Conteneur `.bin` identifiable/contrôlable ; **non démarré** sur CPU virtuel |
| Test de flashage/rollback matériel | **Absent et interdit** dans ce banc |

Le résultat `RTL_EXECUTED_UNQUALIFIED` ne peut être émis que si Icarus compile le Verilog original et que `vvp` termine l'expérience avec un handshake et une trace valide. En l'absence d'Icarus ou si le code/verdict/trace ne correspond pas, résultat bloqué. Un résultat réussi ne prouve toujours ni le frontend sur PCB réel, ni la sortie HDMI réelle, ni l'aptitude à flasher.

## Validation réellement effectuée le 15 novembre 2026

- Suite des tests CPU v7 : **PASS** (157 instructions LCD, 32 I²C TVP, 32 I²C HDMI).
- Tests du laboratoire A/B : **PASS** (CRC v1.12, différence A/B, sept images corrompues rejetées).
- Sécurité du débogueur/instantanés/critères de qualification : **PASS**.
- Générateur de pixels et SC_CONFIG du banc v7 : **PASS** (10 cas).
- Nouveau test v8 : **PASS** (sha Git de source, corruption rejetée, invariants de testbench, ROM 13 instructions, écriture MMIO, incohérence de timings rejetée, CSV malformé rejeté, statut non qualifié).
- Fenêtre Tk, onglets, échec contrôlé sans Icarus et ROM Nios II v8 : **PASS sous Linux/Xvfb**. Windows natif non testé ici.
- **Compilation/exécution véritable du RTL avec Icarus : NON TESTÉE (outil non disponible).** La génération du banc et sa structure ont été vérifiées, pas ses sorties Verilog.
- **Comparaison cycle par cycle avec vraie acquisition AES/mesures FPGA : NON.**

Le mode strict reste `NOT_QUALIFIED` / `flash_permission=false` en toutes circonstances. Une qualification fiable nécessite notamment l'exécution RTL effective, une validation différentielle sur FPGA et des mesures sur un OSSC 1.8 physique.

## Prochaine extension

Le développement du banc continue sur l'assemblage frontend + `scanconverter` sous simulateur, les primitives RAM/multiplication Quartus, l'horloge dual-clock et les signaux RGB/HS/VS/DE de la sortie HDMI numérique. La reconstruction Nios II officielle du FPGA doit être isolée de la simple inspection du conteneur de mise à jour `.bin`. Le portage VIDEOREF reste en pause.
